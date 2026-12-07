"""校史经纬 —— 全局配置。

相对路径一律以 system/ 为基准解析，便于整体迁移到开发环境。
JWT 密钥等敏感值只从 .env / 环境变量读取，不写入代码与日志。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# system/ 根目录：本文件位于 system/backend/app/config.py
SYSTEM_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = SYSTEM_ROOT / "backend"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(SYSTEM_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # 路径
    # 锚点默认值由自身位置推导（system/ 的父目录），随项目整体搬迁自动跟随；
    # 服务器布局不同时用 .env 的 ARCHIVE_ROOT 覆盖即可，无需改代码或数据库。
    # 历史 .env 使用 ARCHIVE_MYXB，代码字段为 archive_root（对应 ARCHIVE_ROOT）。
    # 两个名字都接受，避免迁移服务器时按旧文档配置却静默失效。
    archive_root: Path = Field(
        default=SYSTEM_ROOT.parent,
        validation_alias=AliasChoices("ARCHIVE_ROOT", "ARCHIVE_MYXB"),
    )
    knowledge_db: str = Field(default="data/knowledge/events.sqlite3")

    # 认证
    jwt_secret: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256")
    jwt_ttl_minutes: int = Field(default=480)
    initial_admin_password: str = Field(default="")

    # 服务
    app_host: str = Field(default="127.0.0.1")
    app_port: int = Field(default=8766)
    browser_port: int = Field(default=8765)

    # 同步与对账
    sync_cron: str = Field(default="0 3 * * *")
    reconcile_threshold: float = Field(default=0.02)
    scheduler_enabled: bool = Field(default=False)  # 默认关闭，生产显式开启

    # 访问日志保留天数：服务启动时自动清理一次，避免日志表无限增长
    access_log_retention_days: int = Field(default=90)

    # 本地模型空闲自动卸载：超过 llm_idle_unload_seconds 秒未被调用即卸载并
    # 回收内存；0 表示禁用。llm_idle_check_seconds 为守护任务检查间隔。
    llm_idle_unload_seconds: int = Field(default=600, ge=0)
    llm_idle_check_seconds: int = Field(default=30, ge=1)

    # 研究报告目录（相对 research_root）；新增研究主题时追加目录名即可
    research_dirs: str = Field(
        default="时代背景研究,建设与管理研究,组织沿革,"
        "专业建设与人才培养模式演进,学生技能竞赛与文体活动谱系,党建引领与校园文化建设"
    )

    @property
    def archives_root(self) -> Path:
        """主题库根目录：12 个档案主题库统一收敛在 archive_root/校史档案 下。"""
        return self.archive_root / "校史档案"

    @property
    def research_root(self) -> Path:
        """研究报告根目录：各研究主题收敛在 archive_root/研究报告 下。"""
        return self.archive_root / "研究报告"

    # 安全与反爬
    # 允许的来源 IP（逗号分隔，支持 CIDR）；为空表示不按 IP 过滤。
    # 注意：服务默认只监听 127.0.0.1，公网部署需显式修改 APP_HOST。
    allowed_client_ips: str = Field(default="")
    # 仅信任来自这些代理的请求中的 X-Forwarded-For（逗号分隔 CIDR）
    trusted_proxy_ips: str = Field(default="")
    # 单 IP 每小时附件下载熔断阈值与封禁分钟数
    download_alert_threshold: int = Field(default=200, ge=10)
    download_block_minutes: int = Field(default=15, ge=1)
    # 附件签名 URL 有效期（秒）
    file_signature_ttl: int = Field(default=300, ge=30)
    # 应急：browser 离线入口需要时临时开放 /file 匿名访问；生产默认关闭
    file_public_fallback: bool = Field(default=False)

    @property
    def knowledge_db_path(self) -> Path:
        path = Path(self.knowledge_db)
        return path if path.is_absolute() else (SYSTEM_ROOT / path)

    @property
    def exports_dir(self) -> Path:
        return SYSTEM_ROOT / "data" / "exports"

    @property
    def logs_dir(self) -> Path:
        return SYSTEM_ROOT / "data" / "logs"

    @property
    def models_dir(self) -> Path:
        """本地模型根目录：每个模型一个子文件夹。"""
        return SYSTEM_ROOT / "models"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def resolve_archive_path(value: str | Path, settings: Settings | None = None) -> Path:
    """统一路径解析：绝对路径原样返回，相对路径基于 archive_root 解析。

    服务器迁移只需改 archive_root 锚点；数据库与脚本中存储的相对路径自动跟随。
    兼容历史数据：仍存在的绝对路径可继续读取，写库时再逐步相对化。
    """
    s = settings or get_settings()
    p = Path(value)
    return p if p.is_absolute() else (s.archive_root / p)


def relativize_archive_path(value: str | Path, settings: Settings | None = None) -> str:
    """把归档根内的绝对路径转为相对 archive_root 的 POSIX 字符串。

    越界路径（如外链 URL、其他磁盘位置）原样返回，交由调用方安全校验。
    """
    s = settings or get_settings()
    p = Path(value)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(s.archive_root.resolve()).as_posix()
    except (OSError, ValueError):
        return p.as_posix()
