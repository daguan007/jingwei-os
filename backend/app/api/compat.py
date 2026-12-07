"""browser 兼容端点（无版本前缀，viewer 可读）。

响应结构与 browser/serve.py 完全一致：成功时不套 {code,message,data}。
browser 原生前端无登录界面，不能直连；契约测试由脚本注入 viewer token 完成。
每个端点均执行 viewer 鉴权、审计记录与 120 次/分钟限流。
"""

from __future__ import annotations

import html
import zipfile
from urllib.parse import quote
from xml.etree import ElementTree as ET

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse

from ..config import get_settings
from ..deps import CurrentUser, audit_action, get_optional_user
from ..ratelimit import limiter
from ..security import verify_resource
from ..services.retrieval import RetrievalService
from ..services.visibility import VisibilityStore

_visibility = VisibilityStore()

router = APIRouter()
_service = RetrievalService()


def _error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _file_authorized(
    user: CurrentUser, exp: int, sig: str, theme: str, name: str
) -> bool:
    settings = get_settings()
    return bool(
        user.role != "anonymous"
        or settings.file_public_fallback
        or (
            exp and sig and verify_resource(
                theme=theme, name=name, expires_at=exp,
                signature=sig, secret=settings.jwt_secret,
            )
        )
    )


def _html_page(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC',sans-serif;"
        "max-width:880px;margin:32px auto;padding:0 24px;line-height:1.75;color:#e7e9f0;background:#0b0c10}"
        "h1{font-size:22px;font-weight:500;margin-bottom:16px}p{margin:8px 0}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #333;padding:6px 10px}"
        ".note{color:#9aa4b2;font-size:13px;margin-bottom:20px}"
        "</style></head><body>" + body + "</body></html>"
    )


def _docx_to_html(path) -> str:
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    lines: list[str] = []
    for paragraph in root.iter(f"{ns}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{ns}t")).strip()
        if text:
            lines.append(f"<p>{html.escape(text)}</p>")
    body = '<h1>DOCX 在线预览</h1><div class="note">自动抽取正文，复杂版式可能简化。</div>' 
    body += "".join(lines) if lines else "<p>未抽取到正文。</p>"
    return _html_page("DOCX 在线预览", body)


@router.get("/api/themes")
@limiter.limit("120/minute")
def api_themes(
    request: Request, _user: CurrentUser = Depends(audit_action("themes"))
) -> dict:
    return {"themes": _service.themes()}


@router.get("/api/publishers")
@limiter.limit("120/minute")
def api_publishers(
    request: Request,
    theme: str = "",
    _user: CurrentUser = Depends(audit_action("publishers")),
) -> dict:
    return {"publishers": _service.publishers(theme)}


@router.get("/api/search")
@limiter.limit("120/minute")
def api_search(
    request: Request, user: CurrentUser = Depends(audit_action("search"))
):
    query = request.query_params
    q = (query.get("q") or "").strip()
    publisher = (query.get("publisher") or "").strip()
    slug = (query.get("theme") or "").strip()
    year_from = (query.get("year_from") or "").strip()
    year_to = (query.get("year_to") or "").strip()
    for value in (year_from, year_to):
        if value and (not value.isdigit() or len(value) != 4):
            return _error("年份格式错误", 400)

    scope = query.get("scope", "all" if not slug else "theme")
    has_attach = query.get("attach", "") in ("1", "true", "yes")
    only_error = query.get("error", "") in ("1", "true", "yes")
    sort = query.get("sort", "new")
    try:
        page = max(1, int(query.get("page", "1")))
        size = min(100, max(1, int(query.get("size", "20"))))
    except ValueError:
        page, size = 1, 20

    try:
        return _service.search(
            q=q, publisher=publisher,
            theme=slug if scope == "theme" else "",
            year_from=year_from, year_to=year_to,
            attach=has_attach, only_error=only_error,
            sort=sort, page=page, size=size, user=user,
            hidden_themes=_visibility.hidden_themes(user),
        )
    except LookupError:
        return _error("主题不存在", 404)


@router.get("/api/article/{theme}/{article_id}")
@limiter.limit("120/minute")
def api_article(
    request: Request,
    theme: str,
    article_id: str,
    user: CurrentUser = Depends(audit_action("detail")),
):
    if not article_id.isdigit():
        return _error("编号无效", 400)
    if _service.repo.find_theme(theme) is None:
        return _error("主题不存在", 404)
    if not _visibility.can_see(theme, int(article_id), user):
        return _error("材料不可见", 403)
    detail = _service.detail(theme, int(article_id))
    if detail is None:
        return _error("公告不存在", 404)
    return {"article": detail}


@router.get("/file/{theme}/{name}")
@limiter.limit("60/minute")
def api_file(
    request: Request,
    theme: str,
    name: str,
    exp: int = 0,
    sig: str = "",
    user: CurrentUser = Depends(get_optional_user),
):
    """本地附件：默认需登录或短时效签名 URL。

    browser 离线应急可设置 FILE_PUBLIC_FALLBACK=true 临时恢复匿名只读。
    文件名白名单与 Path.resolve() 越界校验仍保留。
    """
    if not _file_authorized(user, exp, sig, theme, name):
        raise HTTPException(status_code=401, detail="未登录或附件链接已过期")
    article_id = _service.repo.article_id_for_file(theme, name)
    if article_id is not None and _visibility.can_see(theme, article_id, user):
        authorized = True
    elif article_id is not None:
        raise HTTPException(status_code=403, detail="材料不可见")
    path = _service.file(theme, name)
    if path is None:
        return _error("文件不存在", 404)
    return FileResponse(path)


@router.get("/file/{theme}/{name}/preview")
@limiter.limit("60/minute")
def api_file_preview(
    request: Request, theme: str, name: str,
    exp: int = 0, sig: str = "",
    user: CurrentUser = Depends(get_optional_user),
):
    """附件在线预览：PDF 内嵌，DOCX/TXT/MD 转 HTML，其他类型提示下载。"""
    if not _file_authorized(user, exp, sig, theme, name):
        raise HTTPException(status_code=401, detail="未登录或附件链接已过期")
    article_id = _service.repo.article_id_for_file(theme, name)
    if article_id is not None and not _visibility.can_see(theme, article_id, user):
        raise HTTPException(status_code=403, detail="材料不可见")
    path = _service.file(theme, name)
    if path is None:
        return _error("文件不存在", 404)

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return FileResponse(
            path, media_type="application/pdf",
            headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(path.name)}"},
        )
    if suffix == ".docx":
        try:
            return HTMLResponse(_docx_to_html(path))
        except Exception as exc:
            body = (
                '<h1>DOCX 预览失败</h1><div class="note">'
                + html.escape(str(exc))
                + "</div><p>请下载后用本地文档软件打开。</p>"
            )
            return HTMLResponse(_html_page("DOCX 预览失败", body))
    if suffix in (".txt", ".md"):
        raw = path.read_bytes()
        for encoding in ("utf-8", "utf-8-sig", "gb18030"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="replace")
        body = (
            f'<h1>{html.escape(path.name)}</h1><div class="note">纯文本预览</div>'
            f'<pre style="white-space:pre-wrap">{html.escape(text)}</pre>'
        )
        return HTMLResponse(_html_page(path.name, body))
    body = (
        f"<h1>{html.escape(path.name)}</h1>"
        '<div class="note">该格式暂不支持在线排版，请下载查看。</div>'
    )
    return HTMLResponse(_html_page(path.name, body))
