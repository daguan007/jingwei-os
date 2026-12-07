"""研究报告与分类查询、可见性管理端点。"""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...config import get_settings, relativize_archive_path
from ...database import get_knowledge_session
from ...deps import CurrentUser, get_optional_user, require_admin
from ...ratelimit import limiter
from ...repositories.knowledge import KnowledgeRepository
from ...services import artifact_preview
from ...services.reports import VISIBILITY_RANK, ResearchReportService

router = APIRouter()

VALID_VISIBILITY = set(VISIBILITY_RANK)


class ReportRegisterRequest(BaseModel):
    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    md_path: str
    category: str = ""
    enabled: bool = True
    sort_order: int = 100


class VisibilityRequest(BaseModel):
    visibility: str
    slugs: list[str] = Field(default_factory=list, max_length=200)


class ArtifactRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=200)
    path: str = ""
    url: str = ""
    description: str = ""
    version_id: int | None = None
    visibility: str = "authenticated"
    sort_order: int = 0
    artifact_id: int | None = None


def _check_visibility(value: str) -> None:
    if value not in VALID_VISIBILITY:
        raise HTTPException(status_code=400, detail="可见性必须是 hidden/authenticated/public")


@router.get("/research/categories")
@limiter.limit("120/minute")
async def list_categories(
    request: Request,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    items = await ResearchReportService().visible_categories(
        KnowledgeRepository(session), user.role
    )
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/research/categories/{slug}/reports")
@limiter.limit("120/minute")
async def list_category_reports(
    request: Request,
    slug: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    service = ResearchReportService()
    repo = KnowledgeRepository(session)
    category = await repo.get_category(slug)
    if not category:
        raise HTTPException(status_code=404, detail="研究分类不存在")
    from ...services.reports import can_see
    if not can_see(category["visibility"], user.role):
        raise HTTPException(status_code=404, detail="研究分类不存在")
    items = await service.visible_reports(repo, user.role, category_slug=slug)
    return {"code": 0, "message": "ok", "data": {"items": items, "category": category}}


@router.get("/reports")
@limiter.limit("120/minute")
async def list_reports(
    request: Request,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    items = await ResearchReportService().visible_reports(
        KnowledgeRepository(session), user.role
    )
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.get("/reports/{slug}")
@limiter.limit("120/minute")
async def get_report(
    request: Request,
    slug: str,
    version_id: int | None = None,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    detail = await ResearchReportService().get_detail(
        KnowledgeRepository(session), slug, user.role, user=user,
        version_id=version_id,
    )
    if not detail:
        raise HTTPException(status_code=404, detail="研究报告不存在")
    return {"code": 0, "message": "ok", "data": detail}


@router.get("/reports/{slug}/artifacts/{artifact_id}/view")
@limiter.limit("60/minute")
async def view_report_artifact(
    request: Request,
    slug: str,
    artifact_id: int,
    download: bool = False,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
):
    """按可见性提供相关件本地副本的安全浏览/下载。

    只接受报告内的 artifact_id，经路径边界与扩展名白名单校验后返回文件内容；
    响应中不出现任何本地绝对路径。PDF 与图片以内联方式返回（真正可浏览）；
    其余格式一律以附件方式下载，前端据此标注「下载」而非错误的「浏览」。
    """
    repo = KnowledgeRepository(session)
    service = ResearchReportService()
    artifact = await repo.get_artifact(slug, artifact_id)
    if not artifact or not await service.can_view_artifact(repo, slug, artifact, user.role):
        raise HTTPException(status_code=404, detail="相关件不存在")
    path = service.artifact_file(artifact)
    if path is None:
        raise HTTPException(status_code=404, detail="相关件文件不存在或格式不受支持")
    await write_audit(
        session, user_id=user.user_id, action="research", target="report_artifact_view",
        detail={"slug": slug, "artifact_id": artifact_id},
    )
    await session.commit()
    headers = {"X-Content-Type-Options": "nosniff"}
    if not download and artifact_preview.is_inline(path.suffix):
        headers["Content-Disposition"] = "inline"
    else:
        headers["Content-Disposition"] = (
            f"attachment; filename*=UTF-8''{quote(path.name, safe='')}"
        )
    return FileResponse(path, headers=headers)


@router.get("/reports/{slug}/artifacts/{artifact_id}/inline-image")
@limiter.limit("60/minute")
async def inline_report_artifact_image(
    request: Request,
    slug: str,
    artifact_id: int,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
):
    """相关件图片内联浏览（供报告正文 <img> 直接引用）。

    仅允许 SVG/位图；SVG 经服务端清洗后返回（移除 script / 事件属性 / 外链，
    避免 <img> 场景下的脚本与外带风险）。与 view 端点共用可见性闸门。
    """
    import re as _re

    from fastapi.responses import Response

    repo = KnowledgeRepository(session)
    service = ResearchReportService()
    artifact = await repo.get_artifact(slug, artifact_id)
    if not artifact or not await service.can_view_artifact(repo, slug, artifact, user.role):
        raise HTTPException(status_code=404, detail="相关件不存在")
    path = service.artifact_file(artifact)
    if path is None:
        raise HTTPException(status_code=404, detail="相关件文件不存在或格式不受支持")
    suffix = path.suffix.lower()
    if suffix != ".svg" and suffix not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}:
        raise HTTPException(status_code=400, detail="该相关件不是可内联的图片")
    if suffix == ".svg":
        text = path.read_text(encoding="utf-8", errors="replace")
        text = _re.sub(r"<!DOCTYPE[^>]*>", "", text, flags=_re.I)
        text = _re.sub(r"<\?xml[^>]*\?>", "", text)
        text = _re.sub(r"<script\b[^>]*>.*?</script\s*>", "", text, flags=_re.I | _re.S)
        text = _re.sub(r"\son[a-z]+\s*=\s*(['\"]).*?\1", "", text, flags=_re.I | _re.S)
        text = _re.sub(r"\b(?:href|xlink:href)\s*=\s*(['\"])\s*(?:javascript:|data:)[^'\"]*\1", "", text, flags=_re.I)
        if "<svg" not in text.lower():
            raise HTTPException(status_code=422, detail="SVG 内容无效")
        return Response(content=text, media_type="image/svg+xml",
                        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"})
    return FileResponse(path, media_type=f"image/{suffix.lstrip('.')}".replace("image/jpg", "image/jpeg"),
                        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"})


@router.get("/reports/{slug}/artifacts/{artifact_id}/preview")
@limiter.limit("60/minute")
async def preview_report_artifact(
    request: Request,
    slug: str,
    artifact_id: int,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(get_optional_user),
) -> dict:
    """返回相关件结构化内容预览（文本 / HTML 原文 / DOCX / XLSX）。

    与浏览端点共用同一套可见性闸门。HTML 只返回原文，服务端不解析、不执行其中脚本；
    脚本由客户端沙箱 iframe 运行。不可预览的格式返回 400，让前端明确标为下载。
    """
    repo = KnowledgeRepository(session)
    service = ResearchReportService()
    artifact = await repo.get_artifact(slug, artifact_id)
    if not artifact or not await service.can_view_artifact(repo, slug, artifact, user.role):
        raise HTTPException(status_code=404, detail="相关件不存在")
    path = service.artifact_file(artifact)
    if path is None:
        raise HTTPException(status_code=404, detail="相关件文件不存在或格式不受支持")
    capability = artifact_preview.capability(path.suffix)
    if capability not in ("text", "html", "table"):
        raise HTTPException(status_code=400, detail="该格式不支持在线预览，请下载查看")
    try:
        data = artifact_preview.preview(path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="相关件内容解析失败") from exc
    await write_audit(
        session, user_id=user.user_id, action="research", target="report_artifact_preview",
        detail={"slug": slug, "artifact_id": artifact_id},
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"file_name": path.name, **data},
    }


@router.get("/admin/research/categories")
async def admin_categories(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    items = await KnowledgeRepository(session).list_categories()
    return {"code": 0, "message": "ok", "data": {"items": items}}


@router.post("/admin/research/categories/visibility")
@limiter.limit("20/minute")
async def set_category_visibility(
    request: Request,
    payload: VisibilityRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    _check_visibility(payload.visibility)
    repo = KnowledgeRepository(session)
    changed = 0
    for slug in payload.slugs:
        if await repo.set_category_visibility(slug, payload.visibility):
            changed += 1
    await write_audit(
        session, user_id=user.user_id, action="research", target="category_visibility",
        detail={"visibility": payload.visibility, "changed": changed},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": changed}}


@router.get("/admin/research/reports")
async def admin_reports(
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repo = KnowledgeRepository(session)
    categories = await repo.list_categories()
    reports = await repo.list_reports(enabled_only=False)
    return {
        "code": 0, "message": "ok",
        "data": {"items": reports, "categories": categories},
    }


@router.post("/admin/research/reports/visibility")
@limiter.limit("20/minute")
async def set_report_visibility(
    request: Request,
    payload: VisibilityRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    _check_visibility(payload.visibility)
    repo = KnowledgeRepository(session)
    changed = 0
    for slug in payload.slugs:
        if await repo.set_report_visibility(slug, payload.visibility):
            changed += 1
    await write_audit(
        session, user_id=user.user_id, action="research", target="report_visibility",
        detail={"visibility": payload.visibility, "changed": changed},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": changed}}


@router.post("/admin/reports/refresh")
@limiter.limit("6/minute")
async def refresh_reports(
    request: Request,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    repo = KnowledgeRepository(session)
    result = await ResearchReportService().refresh(repo)
    await write_audit(
        session, user_id=user.user_id, action="reports", target="refresh",
        detail=result,
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": result}


@router.post("/admin/reports/register")
@limiter.limit("20/minute")
async def register_report(
    request: Request,
    payload: ReportRegisterRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    from pathlib import Path

    from ...config import get_settings, relativize_archive_path

    settings = get_settings()
    md_path = Path(payload.md_path)
    if not md_path.is_absolute():
        md_path = settings.research_root / md_path
    if not md_path.resolve().is_relative_to(settings.archive_root.resolve()):
        raise HTTPException(status_code=400, detail="报告路径越界")
    if not md_path.is_file():
        raise HTTPException(status_code=400, detail="报告文件不存在")

    repo = KnowledgeRepository(session)
    service = ResearchReportService(settings)
    category_slug = payload.category or md_path.parent.name
    await repo.upsert_category(
        slug=category_slug, name=category_slug, description="", sort_order=100
    )
    text = md_path.read_text(encoding="utf-8", errors="replace")
    title, summary = service._parse_markdown(text)
    md_value = relativize_archive_path(md_path, settings)
    html_value = (
        relativize_archive_path(md_path.with_suffix(".html"), settings)
        if md_path.with_suffix(".html").is_file() else ""
    )
    await repo.upsert_report(
        slug=payload.slug, title=payload.title or title,
        summary=summary, category=payload.category or category_slug,
        md_path=md_value,
        html_path=html_value,
        source_dir=md_path.parent.name, enabled=payload.enabled,
        sort_order=payload.sort_order, category_slug=category_slug,
    )
    meta = service._read_meta(md_path)
    extras = meta.get("citations") if isinstance(meta.get("citations"), dict) else {}
    citations = service.parse_citations(text, extras)
    version_id = await repo.upsert_version(
        report_slug=payload.slug,
        version_label=str(meta.get("version") or "v1.0"),
        status=str(meta.get("status") or "official"),
        md_path=md_value, html_path=html_value,
        summary=summary, changelog=str(meta.get("changelog") or ""),
        source_count=len(citations), created_by=user.user_id,
    )
    await repo.replace_citations(payload.slug, citations, version_id=version_id)
    await write_audit(
        session, user_id=user.user_id, action="reports", target="register",
        detail={"slug": payload.slug, "citations": len(citations), "version_id": version_id},
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"slug": payload.slug, "citations": len(citations)},
    }


@router.get("/admin/research/reports/{slug}/versions")
async def admin_report_versions(
    slug: str,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    return {
        "code": 0, "message": "ok",
        "data": {"items": await KnowledgeRepository(session).list_versions(slug)},
    }


@router.post("/admin/research/reports/{slug}/versions/{version_id}/official")
@limiter.limit("20/minute")
async def set_official_report_version(
    request: Request,
    slug: str,
    version_id: int,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    repo = KnowledgeRepository(session)
    changed = await repo.set_official_version(slug, version_id)
    if not changed:
        raise HTTPException(status_code=404, detail="版本不存在")
    await write_audit(
        session, user_id=user.user_id, action="research", target="report_official_version",
        detail={"slug": slug, "version_id": version_id},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"slug": slug, "version_id": version_id}}


@router.post("/admin/research/reports/{slug}/artifacts")
@limiter.limit("20/minute")
async def upsert_report_artifact(
    request: Request,
    slug: str,
    payload: ArtifactRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    _check_visibility(payload.visibility)
    repo = KnowledgeRepository(session)
    # 本地绝对路径相对化存储（迁移只需改锚点）；URL 与非归档路径原样保留，
    # 浏览时仍由 ResearchReportService.artifact_file 做根目录边界 + 扩展名校验。
    stored_path = payload.path
    if payload.path and not payload.path.lower().startswith(
        ("http://", "https://", "ftp://")
    ):
        settings = get_settings()
        normalized = relativize_archive_path(payload.path, settings)
        if normalized != payload.path:
            stored_path = normalized
    artifact_id = await repo.upsert_artifact(
        report_slug=slug, kind=payload.kind, title=payload.title,
        path=stored_path, url=payload.url, description=payload.description,
        version_id=payload.version_id, visibility=payload.visibility,
        sort_order=payload.sort_order, artifact_id=payload.artifact_id,
    )
    await write_audit(
        session, user_id=user.user_id, action="research", target="report_artifact",
        detail={"slug": slug, "artifact_id": artifact_id},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"artifact_id": artifact_id}}
