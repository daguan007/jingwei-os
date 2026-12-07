"""研究报告注册与引用解析服务。

研究报告以 Markdown 文件为源，放在 `archive_root` 下的研究目录中；
每个文件注册为一条报告，正文中的 `[A1]` 等引用号与文末来源索引自动解析，
并尽量回链到归档原文（`/article/<主题>/<id>`）。新增研究目录或文件后，
调用一次 refresh 即可出现在导航中，无需改代码。
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

logger = logging.getLogger(__name__)

from ..config import (
    Settings, get_settings, relativize_archive_path, resolve_archive_path,
)
from ..repositories.archive import ArchiveRepository
from . import artifact_preview
from .visibility import VisibilityStore, can_see_record
from ..repositories.knowledge import KnowledgeRepository

REF_LINE = re.compile(r"^\s*[-*]\s*\[([A-Za-z]+\d+)\]\s*(.*)$")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

# 可见性等级：hidden < authenticated < public
VISIBILITY_RANK = {"hidden": 0, "authenticated": 1, "public": 2}

# P2：版本状态取值约定（draft/review/official/archived），非法值回退 draft
VERSION_STATUSES = {"draft", "review", "official", "archived"}

# 分类与报告的默认排序统一从此映射取，避免 refresh 时两处映射不一致，
# 也避免把管理员手工调整过的排序覆盖为 100。
CATEGORY_SORT_ORDER = {
    "时代背景研究": 10,
    "建设与管理研究": 20,
    "组织沿革": 30,
    "专业建设与人才培养模式演进": 40,
    "学生技能竞赛与文体活动谱系": 50,
    "党建引领与校园文化建设": 60,
}

# 相关件本地副本允许浏览/下载的扩展名白名单：只覆盖展陈材料常见格式，
# 避免把数据库、脚本、密钥类文件意外暴露为可下载内容。
ARTIFACT_VIEW_EXTS = frozenset(
    {".csv", ".json", ".txt", ".md", ".pdf", ".html", ".htm",
     ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg",
     ".docx", ".xlsx", ".doc", ".xls"}
)

# 非浏览器原生内联格式一律以附件方式提供；HTML/SVG 还有同源脚本风险。
ARTIFACT_FORCE_DOWNLOAD_EXTS = frozenset(
    {".html", ".htm", ".svg", ".csv", ".json", ".txt", ".md",
     ".docx", ".xlsx", ".doc", ".xls"}
)


def can_see(visibility: str, role: str) -> bool:
    """hidden 仅管理员可见；authenticated 需登录；public 所有人可见。"""
    if visibility == "hidden":
        return role == "admin"
    if visibility == "authenticated":
        return role != "anonymous"
    return True


class ResearchReportService:
    def __init__(
        self, settings: Settings | None = None,
        archive: ArchiveRepository | None = None,
    ):
        self.settings = settings or get_settings()
        self.archive = archive or ArchiveRepository()

    def _research_dirs(self) -> list[Path]:
        result = []
        for name in self.settings.research_dirs.split(","):
            name = name.strip()
            if not name:
                continue
            path = self.settings.research_root / name
            if path.is_dir():
                result.append(path)
        return result

    @staticmethod
    def _safe_path(path: Path, root: Path) -> bool:
        try:
            return path.resolve().is_relative_to(root.resolve())
        except (OSError, ValueError):
            return False

    def artifact_file(self, artifact: dict[str, Any]) -> Path | None:
        """返回经安全校验的相关件本地路径；不满足条件时返回 None。

        三重边界：路径必须在归档根目录内、扩展名在白名单内、且是真实文件。
        这样即便管理员填写了越界路径，浏览端点也不会打开它。
        """
        raw = str(artifact.get("path") or "").strip()
        if not raw:
            return None
        path = resolve_archive_path(raw, self.settings)
        if not self._safe_path(path, self.settings.archive_root):
            return None
        if path.suffix.lower() not in ARTIFACT_VIEW_EXTS:
            return None
        try:
            return path if path.is_file() else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def safe_external(url: str) -> str:
        """仅保留 http(s) 外链，避免 javascript: 等危险协议进入前端 href。"""
        raw = str(url or "").strip()
        if not raw:
            return ""
        try:
            parsed = urlparse(raw)
        except ValueError:
            return ""
        return raw if parsed.scheme.lower() in ("http", "https") else ""

    @staticmethod
    def artifact_browse_url(slug: str, artifact_id: int) -> str:
        """生成相关件安全浏览入口，URL 中不携带任何本地路径信息。"""
        return f"/api/v1/reports/{quote(slug, safe='')}/artifacts/{int(artifact_id)}/view"

    @staticmethod
    def artifact_preview_url(slug: str, artifact_id: int) -> str:
        """生成结构化内容预览入口（文本 / DOCX / XLSX）。"""
        return f"/api/v1/reports/{quote(slug, safe='')}/artifacts/{int(artifact_id)}/preview"

    @staticmethod
    def artifact_inline_image_url(slug: str, artifact_id: int) -> str:
        """生成正文内联图片入口（SVG 经清洗后内联，保持鉴权闸门）。"""
        return f"/api/v1/reports/{quote(slug, safe='')}/artifacts/{int(artifact_id)}/inline-image"

    @staticmethod
    def _inline_images(content: str, slug: str, artifacts: list[dict[str, Any]]) -> str:
        """把正文中的本地图片相对路径替换为相关件内联 URL。

        图片走与相关件相同的可见性闸门，避免直接暴露归档根路径；
        未登记为相关件的图片保持原样（前端不会加载失败为空）。
        """
        by_name = {
            str(a.get("file_name") or ""): a for a in artifacts if a.get("has_file")
        }
        if not by_name:
            return content
        pattern = re.compile(r"!\[([^\]]*)\]\((export/[^)\s]+|[^)\s]+\.(?:svg|png|jpe?g|gif|webp))\)", re.I)

        def repl(match: re.Match) -> str:
            alt, src = match.group(1), match.group(2)
            name = src.rsplit("/", 1)[-1]
            artifact = by_name.get(name)
            if not artifact:
                return match.group(0)
            url = ResearchReportService.artifact_inline_image_url(slug, int(artifact["id"]))
            return f"![{alt}]({url})"

        return pattern.sub(repl, content)

    @staticmethod
    def _parse_markdown(text: str) -> tuple[str, str]:
        lines = text.splitlines()
        title = ""
        for line in lines:
            if line.startswith("# "):
                title = line[2:].strip()
                break
        summary = ""
        started = False
        for line in lines:
            if line.startswith("# "):
                started = True
                continue
            if not started:
                continue
            stripped = line.strip()
            if stripped and not stripped.startswith(("#", ">", "|", "-")):
                summary = stripped[:300]
                break
        return title, summary

    @staticmethod
    def _read_meta(md_path: Path) -> dict[str, Any]:
        """读取与报告同名的 .meta.json，声明版本、状态与变更说明。"""
        meta_path = md_path.with_suffix(".meta.json")
        if not meta_path.is_file():
            return {}
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError) as exc:
            logger.warning("研究报告 meta 读取失败 %s：%s", meta_path.name, exc)
            return {}

    def parse_citations(
        self, text: str, extras: dict[str, dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        citations: list[dict[str, Any]] = []
        extras = extras or {}
        for line in text.splitlines():
            match = REF_LINE.match(line)
            if not match:
                continue
            ref_key = match.group(1)
            extra = extras.get(ref_key, {})
            remainder = match.group(2)
            links = LINK.findall(remainder)
            plain = LINK.sub("", remainder).strip(" （）():;；")
            if not links:
                continue
            for link_title, url in links:
                resolved = self.archive.find_article_by_url(url)
                citations.append(
                    {
                        "ref_key": ref_key,
                        "title": link_title.strip(),
                        "source_url": url,
                        "note": plain[:200],
                        "archive_theme": resolved["theme"] if resolved else None,
                        "archive_id": resolved["id"] if resolved else None,
                        "archive_title": resolved["title"] if resolved else None,
                        "quote": str(extra.get("quote", ""))[:1200],
                        "location": str(extra.get("location", ""))[:120],
                        "source_type": str(extra.get("source_type", ""))[:20],
                        "artifact_id": extra.get("artifact_id"),
                    }
                )
        return citations

    async def refresh(self, repo: KnowledgeRepository) -> dict[str, Any]:
        root = self.settings.archive_root
        result = {"reports": 0, "citations": 0, "resolved": 0, "dirs": []}

        # 先按配置目录建立分类；已存在的分类保留管理员设置的可见性
        for directory in self._research_dirs():
            await repo.upsert_category(
                slug=directory.name, name=directory.name,
                description="",
                sort_order=CATEGORY_SORT_ORDER.get(directory.name, 100),
            )
        existing_rows = await repo.list_reports(enabled_only=False)
        existing = {row["slug"] for row in existing_rows}
        # P2：refresh 不重新启用管理员已禁用的报告
        enabled_by_slug = {
            row["slug"]: bool(row["enabled"]) for row in existing_rows
        }
        # 保留管理员手工调整过的排序；仅新报告使用分类默认顺序
        sort_by_slug = {
            row["slug"]: row.get("sort_order", 100) for row in existing_rows
        }
        used_slugs: set[str] = set()

        for directory in self._research_dirs():
            result["dirs"].append(directory.name)
            for md_path in sorted(directory.glob("*.md")):
                if not self._safe_path(md_path, root):
                    continue
                text = md_path.read_text(encoding="utf-8", errors="replace")
                title, summary = self._parse_markdown(text)
                base_slug = re.sub(
                    r"[^A-Za-z0-9\u4e00-\u9fa5_-]+", "_", md_path.stem
                ).strip("_") or "report"
                slug = base_slug
                if slug in used_slugs or (
                    slug in existing and slug not in {md_path.stem}
                ):
                    slug = f"{directory.name}__{base_slug}"
                used_slugs.add(slug)
                if not title:
                    title = md_path.stem

                html_path = md_path.with_suffix(".html")
                html_value = (
                    relativize_archive_path(html_path, self.settings)
                    if html_path.is_file() else ""
                )
                md_value = relativize_archive_path(md_path, self.settings)
                sort_order = sort_by_slug.get(
                    slug, CATEGORY_SORT_ORDER.get(directory.name, 100)
                )
                await repo.upsert_report(
                    slug=slug, title=title, summary=summary,
                    category=directory.name, md_path=md_value,
                    html_path=html_value,
                    source_dir=directory.name,
                    enabled=enabled_by_slug.get(slug, True),
                    sort_order=sort_order, category_slug=directory.name,
                )
                meta = self._read_meta(md_path)
                extras = meta.get("citations") if isinstance(meta.get("citations"), dict) else {}
                citations = self.parse_citations(text, extras)
                raw_status = str(meta.get("status") or "official")
                status = raw_status if raw_status in VERSION_STATUSES else "draft"
                if status != raw_status:
                    logger.warning("报告 %s 的 status=%r 非法，已回退为 draft", slug, raw_status)
                version_id = await repo.upsert_version(
                    report_slug=slug,
                    version_label=str(meta.get("version") or "v1.0")[:32],
                    status=status,
                    md_path=md_value, html_path=html_value,
                    summary=summary, changelog=str(meta.get("changelog") or "")[:4000],
                    source_count=len(citations),
                )
                result["versions"] = result.get("versions", 0) + 1
                await repo.replace_citations(slug, citations, version_id=version_id)
                result["reports"] += 1
                result["citations"] += len(citations)
                result["resolved"] += sum(
                    1 for item in citations if item["archive_theme"]
                )
        return result

    async def can_view_artifact(
        self, repo: KnowledgeRepository, slug: str,
        artifact: dict[str, Any], role: str,
    ) -> bool:
        """相关件可见性闸门：分类可见 && 报告可见 && 相关件自身可见。

        相关件依附于报告，报告整体不可见时其下任何相关件都不得浏览；
        避免通过直接猜 artifact_id 绕过报告/分类的可见性控制。
        """
        report = await repo.get_report(slug)
        if not report or not report["enabled"]:
            return False
        category = await repo.get_category(report.get("category_slug") or "")
        if not category or not can_see(category["visibility"], role):
            return False
        if not can_see(report.get("visibility") or "authenticated", role):
            return False
        return can_see(artifact.get("visibility") or "authenticated", role)

    async def get_detail(
        self, repo: KnowledgeRepository, slug: str, role: str = "viewer",
        user: object | None = None, version_id: int | None = None,
    ) -> dict | None:
        report = await repo.get_report(slug)
        if not report or not report["enabled"]:
            return None
        category = await repo.get_category(report.get("category_slug") or "")
        if not category or not can_see(category["visibility"], role):
            return None
        if not can_see(report.get("visibility") or "authenticated", role):
            return None

        versions = await repo.list_versions(slug)
        official = await repo.get_official_version(slug)
        official_id = official["id"] if official else None
        if version_id is not None:
            version = await repo.get_version(slug, version_id)
            if not version or (version_id != official_id and role != "admin"):
                return None
        else:
            version = official
        path = resolve_archive_path((version or report)["md_path"], self.settings)
        if not self._safe_path(path, self.settings.archive_root) or not path.is_file():
            return None
        content = path.read_text(encoding="utf-8", errors="replace")
        active_version_id = version["id"] if version else None
        citations = await repo.list_citations(slug, version_id=active_version_id)
        visibility_store = VisibilityStore()
        for item in citations:
            if item.get("archive_theme") and item.get("archive_id"):
                record = visibility_store.effective_record(
                    item["archive_theme"], int(item["archive_id"]), user
                )
                theme_visible = bool(visibility_store.get_theme(
                    item["archive_theme"]
                ).get("visible", 1))
                # P1-1：user=None 按 anonymous 判定（can_see_record 内部取 getattr
                # role='anonymous'），不再强制可见；主题隐藏时材料一律不可见。
                # 例外：显式 role='admin' 且无 user 对象（内部服务调用）时按管理员放行，
                # 避免角色与用户对象不一致导致管理员看到脱敏数据。
                visible_user = user if (user is not None or role != "admin") else type(
                    "AdminUser", (), {"role": "admin", "user_id": ""}
                )()
                # admin 始终可见（含主题硬闸门），沿用系统既有约定
                is_admin = getattr(visible_user, "role", "") == "admin"
                material_visible = (
                    True if is_admin else theme_visible and can_see_record(record, visible_user)
                )
                item["theme_visible"] = theme_visible
                item["material_visibility"] = record["visibility"]
                item["material_visible"] = material_visible
                if not material_visible:
                    # 脱敏：不泄露受限/隐藏材料的引文、出处、回链与目标
                    item["quote"] = ""
                    item["location"] = ""
                    item["source_url"] = ""
                    item["archive_id"] = None
                    item["archive_theme"] = None
                    item["artifact_id"] = None
                    item["title"] = "（材料当前不可见）"
        grouped: dict[str, list[dict]] = {}
        for item in citations:
            grouped.setdefault(item["ref_key"], []).append(item)
        artifacts = await repo.list_artifacts(slug, version_id=active_version_id)
        # 安全契约：本地路径绝不随详情出洞，改为受可见性保护的浏览入口。
        safe_artifacts: list[dict[str, Any]] = []
        for a in artifacts:
            if not can_see(a.get("visibility") or "authenticated", role):
                continue
            file_path = self.artifact_file(a)
            capability = (
                artifact_preview.capability(file_path.suffix)
                if file_path else "download"
            )
            safe_artifacts.append(
                {
                    "id": a["id"],
                    "kind": a["kind"],
                    "title": a["title"],
                    "description": a.get("description") or "",
                    "version_id": a.get("version_id"),
                    "visibility": a.get("visibility") or "authenticated",
                    "sort_order": a.get("sort_order") or 0,
                    "has_file": file_path is not None,
                    # 仅文件名，不含任何上级目录信息
                    "file_name": file_path.name if file_path else "",
                    "capability": capability,
                    "force_download": bool(
                        file_path
                        and file_path.suffix.lower() in ARTIFACT_FORCE_DOWNLOAD_EXTS
                    ),
                    "browse_url": (
                        self.artifact_browse_url(slug, int(a["id"])) if file_path else ""
                    ),
                    "preview_url": (
                        self.artifact_preview_url(slug, int(a["id"]))
                        if file_path and capability in ("text", "html", "table") else ""
                    ),
                    "external_url": self.safe_external(a.get("url") or ""),
                }
            )
        artifacts = safe_artifacts
        # 公开详情不输出任何本地文件路径（含报告正文与版本记录自身的 md/html 路径）；
        # 管理端维护所需的原始路径由 /admin/research/reports/{slug}/versions 单独提供。
        def _public(item: dict[str, Any] | None) -> dict[str, Any] | None:
            if item is None:
                return None
            return {
                k: v for k, v in item.items() if k not in ("md_path", "html_path")
            }

        visible_versions = [
            _public(v) for v in versions if v["id"] == official_id or role == "admin"
        ]
        return {
            **_public(report),
            "category_name": category["name"],
            "content": self._inline_images(content, str(report["slug"]), artifacts),
            "citations": grouped,
            "citation_count": len(citations),
            "resolved_count": sum(
                1 for item in citations if item.get("archive_theme")
            ),
            "versions": visible_versions,
            "artifacts": artifacts,
            "current_version": _public(version),
        }

    async def visible_categories(
        self, repo: KnowledgeRepository, role: str
    ) -> list[dict[str, Any]]:
        """返回当前角色可见的分类，并附带可见报告数。"""
        categories = await repo.list_categories()
        reports = await repo.list_reports()
        result = []
        for category in categories:
            if not can_see(category["visibility"], role):
                continue
            count = sum(
                1 for item in reports
                if item.get("category_slug") == category["slug"]
                and item["enabled"]
                and can_see(item.get("visibility") or "authenticated", role)
            )
            if count == 0:
                continue
            result.append({**category, "report_count": count})
        return result

    async def visible_reports(
        self, repo: KnowledgeRepository, role: str,
        category_slug: str = "",
    ) -> list[dict[str, Any]]:
        categories = {item["slug"]: item for item in await repo.list_categories()}
        items = (
            await repo.list_reports_by_category(category_slug)
            if category_slug else await repo.list_reports()
        )
        result = []
        for item in items:
            if not item["enabled"]:
                continue
            category = categories.get(item.get("category_slug") or "")
            if not category or not can_see(category["visibility"], role):
                continue
            if not can_see(item.get("visibility") or "authenticated", role):
                continue
            result.append(item)
        return result
