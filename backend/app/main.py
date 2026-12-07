"""校史经纬（Jingwei）FastAPI 应用入口。"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.responses import (
    FileResponse, JSONResponse, PlainTextResponse, RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .api.compat import router as compat_router
from .api.v1.router import router as v1_router
from .config import SYSTEM_ROOT, get_settings
from .middleware import (
    FeatureGateMiddleware, RateLimitMiddleware, SecurityMiddleware,
)
from .ratelimit import limiter
from .services.features import FeatureService
from .services.security_config import SecurityConfigService
from .services.jobs import job_manager
from .services.llm import idle_unload_loop
from .services.maintenance import prune_auxiliary_tables


async def _scheduled_sync() -> None:
    """APScheduler 定时增量同步；提交后台任务，不阻塞调度循环。"""
    job_manager.submit_sync(themes=None, dry_run=False)


async def _has_active_admin() -> bool:
    """事件库中是否已有可用管理员。库未初始化或不可读时返回 False。"""
    from sqlalchemy import text

    from .database import get_knowledge_sessionmaker

    try:
        async with get_knowledge_sessionmaker()() as session:
            row = (
                await session.execute(
                    text("SELECT 1 FROM users WHERE role='admin' AND disabled=0 LIMIT 1")
                )
            ).first()
            return row is not None
    except Exception:
        # 表不存在（全新库）或库暂不可读：保守地视为无管理员
        return False


async def _validate_startup_security(settings) -> None:
    """启动时校验安全配置。

    INITIAL_ADMIN_PASSWORD 仅用于首次建库；已初始化并存在管理员的实例
    运维可从 .env 移除该变量，不应因此拒绝启动。
    """
    if not settings.jwt_secret or len(settings.jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET 必须显式配置且长度不少于 32 个字符")
    if not settings.initial_admin_password and not await _has_active_admin():
        raise RuntimeError(
            "INITIAL_ADMIN_PASSWORD 未配置，且事件库中无可用管理员"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await _validate_startup_security(settings)

    # 控制面自举：补齐默认模块配置 + 按保留天数清理历史访问日志
    control = FeatureService.instance()
    control.ensure_defaults()
    control.prune(settings.access_log_retention_days)
    SecurityConfigService.instance().ensure_defaults()
    job_manager.interrupt_pending()
    prune_auxiliary_tables(settings.access_log_retention_days)

    scheduler = None
    if settings.scheduler_enabled:
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            _scheduled_sync, CronTrigger.from_crontab(settings.sync_cron),
            id="jingwei_incremental_sync", replace_existing=True,
        )
        scheduler.add_job(
            prune_auxiliary_tables, CronTrigger.from_crontab("0 4 * * *"),
            args=[settings.access_log_retention_days],
            id="jingwei_daily_cleanup", replace_existing=True,
        )
        scheduler.start()
    app.state.scheduler = scheduler

    # 本地模型空闲自动卸载守护任务；阈值由配置控制，0 表示禁用
    stop_llm_reaper = asyncio.Event()
    llm_reaper = None
    if settings.llm_idle_unload_seconds > 0:
        llm_reaper = asyncio.create_task(
            idle_unload_loop(
                stop_llm_reaper,
                check_interval=settings.llm_idle_check_seconds,
                idle_seconds=settings.llm_idle_unload_seconds,
            ),
            name="jingwei-llm-idle-reaper",
        )
    app.state.llm_idle_reaper = llm_reaper
    yield
    if llm_reaper is not None:
        stop_llm_reaper.set()
        llm_reaper.cancel()
        try:
            await llm_reaper
        except asyncio.CancelledError:
            pass
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="校史经纬 Jingwei",
    version="1.1.0",
    description="校史资料与事件关联知识平台 —— 归档只读、证据优先、增量可逆。",
    lifespan=lifespan,
)

# 限流
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# 限流（v1 读端点分桶）→ 功能开关网关 + 资料访问日志
app.add_middleware(RateLimitMiddleware)
app.add_middleware(FeatureGateMiddleware)
app.add_middleware(SecurityMiddleware)

app.include_router(v1_router)
app.include_router(compat_router)

# 前端静态托管（vite build 产物）；未构建时 / 跳转 OpenAPI 文档
_frontend_dist = SYSTEM_ROOT / "frontend" / "dist"
if (_frontend_dist / "assets").is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=_frontend_dist / "assets"),
        name="assets",
    )


@app.get("/", include_in_schema=False)
async def frontend_index():
    index_file = _frontend_dist / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return RedirectResponse("/docs")


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt() -> PlainTextResponse:
    return PlainTextResponse(
        "User-agent: *\n"
        "Disallow: /\n"
        "Disallow: /api/\n"
        "Disallow: /file/\n"
        "Noindex: /api/\n"
        "Noindex: /file/\n"
    )


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    """SPA 深链回退：/login、/search、/admin/features 等直接访问或刷新时返回 index.html。

    后端 API / 附件 / 静态资源仍保持原有 404 语义，避免把接口错误伪装成页面。
    """
    if full_path.startswith(
        ("api/", "file/", "assets/", "docs", "openapi.json", "redoc", "favicon")
    ):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    index_file = _frontend_dist / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return RedirectResponse("/docs")
