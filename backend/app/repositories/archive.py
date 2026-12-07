"""归档库只读访问层。

五个主题库保持原目录结构，一律以 file:...?mode=ro 打开。
检索/改写逻辑与 browser/serve.py 对齐，保证兼容端点契约一致。
"""

from __future__ import annotations

import csv
import html
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse, urlunsplit

from ..config import get_settings

OLD_HOSTS = {"192.168.110.2", "www.dzsw.edu", "dzsw.edu"}
DEAD_HOSTS = {
    "192.168.110.26", "192.168.110.30", "192.168.110.62",
    "192.168.110.63", "192.168.110.64",
}
ATTR_RE = re.compile(r'(\b(?:src|href)\s*=\s*)(["\'])(.*?)\2', re.I)
SAFE_NAME_RE = re.compile(r'^(?!.*\.\.)[^/\\:*?"<>|\x00-\x1f]+$')  # 允许中文名，禁分隔符与 ..
SKIP_DIRS = {"browser", ".workbuddy", "__pycache__", "system", "技术栈", "事件关联研究"}

LIST_COLUMNS = (
    "a.id, a.title, a.publisher, a.publish_time, a.source_url, a.error, a.view_count, "
    "substr(replace(coalesce(a.content_text, ''), char(10), ' '), 1, 180) AS excerpt"
)
SORT_SQL = {
    "new": "a.publish_time DESC",
    "old": "a.publish_time ASC",
    "views": "a.view_count DESC",
}


@dataclass
class Theme:
    slug: str
    name: str
    root: Path
    db_path: Path
    attachments_csv: Path | None
    manifest: dict

    @property
    def files_dir(self) -> Path:
        return self.root / "files"


class ArchiveRepository:
    """唯一允许读取主题库的入口；不提供任何写方法。"""

    def __init__(self, root: Path | None = None):
        self.root = (root or get_settings().archives_root).resolve()
        self._themes: list[Theme] | None = None
        self._theme_signature: tuple[tuple[str, int], ...] = ()
        self._attachment_cache: dict[str, tuple[float, dict[str, str]]] = {}

    # ---------- 主题发现 ----------
    def _signature(self) -> tuple[tuple[str, int], ...]:
        """主题目录签名：新增主题或重建 DB 后自动失效缓存，无需重启服务。"""
        parts: list[tuple[str, int]] = []
        if self.root.is_dir():
            for directory in sorted(self.root.iterdir(), key=lambda p: p.name):
                if (
                    not directory.is_dir()
                    or directory.name.startswith(".")
                    or directory.name in SKIP_DIRS
                ):
                    continue
                db_files = sorted((directory / "db").glob("*.sqlite3"))
                if not db_files:
                    continue
                try:
                    stamp = db_files[0].stat().st_mtime_ns
                except OSError:
                    stamp = 0
                parts.append((directory.name, stamp))
        return tuple(parts)

    def list_themes(self) -> list[Theme]:
        signature = self._signature()
        if self._themes is not None and self._theme_signature == signature:
            return self._themes
        themes: list[Theme] = []
        if self.root.is_dir():
            for directory in sorted(self.root.iterdir(), key=lambda p: p.name):
                if (
                    not directory.is_dir()
                    or directory.name.startswith(".")
                    or directory.name in SKIP_DIRS
                ):
                    continue
                db_files = sorted((directory / "db").glob("*.sqlite3"))
                if not db_files:
                    continue
                db_path = db_files[0]
                if not self._has_announcements_table(db_path):
                    continue
                manifest = self._read_json(directory / "manifest.json")
                name = (manifest.get("source") or {}).get("name") or directory.name
                csv_path = directory / "export" / "attachments.csv"
                themes.append(
                    Theme(
                        slug=directory.name,
                        name=name,
                        root=directory,
                        db_path=db_path,
                        attachments_csv=csv_path if csv_path.is_file() else None,
                        manifest=manifest,
                    )
                )
        self._themes = themes
        self._theme_signature = signature
        return themes

    def find_theme(self, slug: str) -> Theme | None:
        return next((t for t in self.list_themes() if t.slug == slug), None)

    # ---------- 只读连接 ----------
    @staticmethod
    def _connect(db_path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _has_announcements_table(db_path: Path) -> bool:
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            try:
                return conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='announcements'"
                ).fetchone() is not None
            finally:
                conn.close()
        except sqlite3.Error:
            return False

    @staticmethod
    def _read_json(path: Path) -> dict:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # ---------- 统计与发布者 ----------
    def theme_stats(self, theme: Theme) -> dict:
        conn = self._connect(theme.db_path)
        try:
            total, first, last, errors = conn.execute(
                "SELECT COUNT(*), MIN(publish_time), MAX(publish_time), "
                "SUM(CASE WHEN error IS NULL THEN 0 ELSE 1 END) FROM announcements"
            ).fetchone()
        except sqlite3.Error:
            total, first, last, errors = 0, None, None, 0
        finally:
            conn.close()
        statuses: dict[str, int] = {}
        if theme.attachments_csv:
            try:
                with theme.attachments_csv.open(encoding="utf-8-sig", newline="") as fh:
                    for row in csv.DictReader(fh):
                        status = row.get("status") or "unknown"
                        statuses[status] = statuses.get(status, 0) + 1
            except (OSError, csv.Error):
                pass
        crawl = theme.manifest.get("crawl") or {}
        return {
            "total": total or 0,
            "first": first,
            "last": last,
            "errors": errors or 0,
            "attachments": statuses,
            "crawl_finished": crawl.get("finished_at"),
            "manifest_failures": len(theme.manifest.get("failures") or []),
        }

    def publishers(self, themes: list[Theme]) -> list[str]:
        values: set[str] = set()
        for theme in themes:
            conn = self._connect(theme.db_path)
            try:
                rows = conn.execute(
                    "SELECT DISTINCT publisher FROM announcements "
                    "WHERE publisher IS NOT NULL AND publisher <> '' ORDER BY publisher"
                ).fetchall()
                values.update(row[0] for row in rows)
            except sqlite3.Error:
                pass
            finally:
                conn.close()
        return sorted(values)

    # ---------- 检索 ----------
    def search_rows(
        self,
        theme: Theme,
        q: str,
        publisher: str,
        year_from: str,
        year_to: str,
        has_attach: bool,
        only_error: bool,
        sort: str,
        limit: int = 10000,
        offset: int = 0,
        excluded_ids: set[int] | None = None,
    ) -> list[dict]:
        order = SORT_SQL.get(sort, SORT_SQL["new"])
        conn = self._connect(theme.db_path)
        rows: list[sqlite3.Row] = []

        def extra_filters(with_q: bool) -> tuple[list[str], list]:
            conditions: list[str] = []
            params: list = []
            if with_q:
                conditions.append("(a.title LIKE ? OR a.content_text LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%"])
            if publisher:
                conditions.append("a.publisher = ?")
                params.append(publisher)
            if year_from:
                conditions.append("substr(a.publish_time, 1, 4) >= ?")
                params.append(year_from)
            if year_to:
                conditions.append("substr(a.publish_time, 1, 4) <= ?")
                params.append(year_to)
            if has_attach:
                conditions.append("a.attachments <> '[]'")
            if only_error:
                conditions.append("a.error IS NOT NULL")
            if excluded_ids:
                placeholders = ",".join("?" for _ in excluded_ids)
                conditions.append(f"a.id NOT IN ({placeholders})")
                params.extend(excluded_ids)
            return conditions, params

        try:
            if q:
                phrase = '"' + q.replace('"', '""') + '"'
                conditions, params = extra_filters(False)
                fts_sql = (
                    f"SELECT {LIST_COLUMNS} FROM announcements_fts f "
                    "JOIN announcements a ON a.id = f.rowid WHERE announcements_fts MATCH ?"
                )
                if conditions:
                    fts_sql += " AND " + " AND ".join(conditions)
                params.insert(0, phrase)
                fts_sql += f" ORDER BY {order} LIMIT ? OFFSET ?"
                params.extend([limit, offset])
                try:
                    rows = conn.execute(fts_sql, params).fetchall()
                except sqlite3.Error:
                    rows = []
            if (q and not rows) or not q:
                conditions, params = extra_filters(bool(q))
                sql = (
                    f"SELECT {LIST_COLUMNS} FROM announcements a WHERE "
                    + (" AND ".join(conditions) if conditions else "1=1")
                    + f" ORDER BY {order} LIMIT ? OFFSET ?"
                )
                params.extend([limit, offset])
                rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()

        result = []
        for row in rows:
            item = dict(row)
            item["theme"] = theme.slug
            item["theme_name"] = theme.name
            result.append(item)
        return result

    def search_count(
        self,
        theme: Theme,
        q: str,
        publisher: str,
        year_from: str,
        year_to: str,
        has_attach: bool,
        only_error: bool,
        excluded_ids: set[int] | None = None,
    ) -> int:
        """与 search_rows 同口径的计数，用于跨主题分页下推。"""
        conn = self._connect(theme.db_path)
        try:
            conditions: list[str] = []
            params: list = []
            if publisher:
                conditions.append("a.publisher = ?")
                params.append(publisher)
            if year_from:
                conditions.append("substr(a.publish_time, 1, 4) >= ?")
                params.append(year_from)
            if year_to:
                conditions.append("substr(a.publish_time, 1, 4) <= ?")
                params.append(year_to)
            if has_attach:
                conditions.append("a.attachments <> '[]'")
            if only_error:
                conditions.append("a.error IS NOT NULL")
            if excluded_ids:
                placeholders = ",".join("?" for _ in excluded_ids)
                conditions.append(f"a.id NOT IN ({placeholders})")
                params.extend(excluded_ids)
            extra = (" AND " + " AND ".join(conditions)) if conditions else ""

            if q:
                phrase = '"' + q.replace('"', '""') + '"'
                try:
                    return int(
                        conn.execute(
                            "SELECT COUNT(*) FROM announcements_fts f "
                            "JOIN announcements a ON a.id = f.rowid "
                            "WHERE announcements_fts MATCH ?" + extra,
                            [phrase, *params],
                        ).fetchone()[0]
                    )
                except sqlite3.Error:
                    pass
                like = ["(a.title LIKE ? OR a.content_text LIKE ?)", *params]
                return int(
                    conn.execute(
                        "SELECT COUNT(*) FROM announcements a WHERE "
                        + " AND ".join(like),
                        [f"%{q}%", f"%{q}%", *params],
                    ).fetchone()[0]
                )
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM announcements a WHERE "
                    + (" AND ".join(conditions) if conditions else "1=1"),
                    params,
                ).fetchone()[0]
            )
        finally:
            conn.close()

    def iter_documents(
        self, theme: Theme, limit: int | None = None, offset: int = 0
    ) -> list[dict]:
        """抽取流水线用：返回完整正文文档（区别于检索的截断摘要）。"""
        sql = (
            "SELECT id, title, content_text, publish_time, publisher, source_url, "
            "crawled_at, content_sha256 FROM announcements ORDER BY id"
        )
        params: list = []
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params = [limit, offset]
        conn = self._connect(theme.db_path)
        try:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()

    # ---------- 附件 ----------
    def attachment_map(self, theme: Theme) -> dict[str, str]:
        key = theme.slug
        mtime = theme.attachments_csv.stat().st_mtime if theme.attachments_csv else 0.0
        cached = self._attachment_cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        mapping: dict[str, str] = {}
        if theme.attachments_csv:
            try:
                with theme.attachments_csv.open(encoding="utf-8-sig", newline="") as fh:
                    for row in csv.DictReader(fh):
                        local_path = row.get("local_path") or ""
                        status = row.get("status") or ""
                        if not local_path or not status.startswith("ok"):
                            continue
                        name = Path(local_path).name
                        for url_key in (row.get("source_url"), row.get("resolved_url")):
                            if url_key:
                                mapping[url_key] = name
            except (OSError, csv.Error):
                pass
        self._attachment_cache[key] = (mtime, mapping)
        return mapping

    @staticmethod
    def with_new_host(url: str) -> str:
        parts = urlparse(url)
        if (parts.hostname or "").lower() in OLD_HOSTS:
            return urlunsplit(("http", "10.0.0.1", parts.path, parts.query, parts.fragment))
        return url

    def rewrite_body(
        self, body_html: str, article_url: str, mapping: dict[str, str], slug: str,
        *, signed: bool = True,
    ) -> str:
        from ..security import sign_resource
        from time import time

        settings = get_settings()
        ttl = settings.file_signature_ttl

        def repl(match: re.Match[str]) -> str:
            raw = html.unescape(match.group(3).strip())
            if not raw or raw.startswith(("javascript:", "data:", "#")):
                return match.group(0)
            absolute = urljoin(article_url, raw)
            name = mapping.get(absolute) or mapping.get(self.with_new_host(absolute))
            if name and SAFE_NAME_RE.match(name):
                url = f"/file/{quote(slug)}/{quote(name)}"
                if signed:
                    expires = int(time()) + ttl
                    signature = sign_resource(
                        theme=slug, name=name, expires_at=expires,
                        secret=settings.jwt_secret,
                    )
                    url += f"?exp={expires}&sig={signature}"
                return f"{match.group(1)}{match.group(2)}{url}{match.group(2)}"
            if absolute.startswith("file:///"):
                return f"{match.group(1)}{match.group(2)}#author_local_path_unavailable{match.group(2)}"
            host = (urlparse(absolute).hostname or "").lower()
            if host in DEAD_HOSTS:
                return f"{match.group(1)}{match.group(2)}#unavailable_old_host{match.group(2)}"
            return match.group(0)

        return ATTR_RE.sub(repl, body_html or "")

    def get_article(self, theme: Theme, article_id: int) -> dict | None:
        conn = self._connect(theme.db_path)
        try:
            row = conn.execute(
                "SELECT * FROM announcements WHERE id = ?", (article_id,)
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        item = dict(row)
        mapping = self.attachment_map(theme)
        from ..security import sign_resource
        from time import time

        settings = get_settings()

        def signed_file_url(name: str, preview: bool = False) -> str:
            expires = int(time()) + settings.file_signature_ttl
            signature = sign_resource(
                theme=theme.slug, name=name, expires_at=expires,
                secret=settings.jwt_secret,
            )
            suffix = "/preview" if preview else ""
            return (
                f"/file/{quote(theme.slug)}/{quote(name)}{suffix}"
                f"?exp={expires}&sig={signature}"
            )

        attachments = []
        # attachments 存在两种历史格式：既有主题为 URL 字符串列表；人工建档主题
        # （如「广东省职业技术教研室」）为 {name, path, url, sha256} 字典列表。
        # 字典直接当键查询会抛 unhashable type，须先归一化。
        try:
            entries = json.loads(item.get("attachments") or "[]")
        except (json.JSONDecodeError, TypeError):
            entries = []
        for entry in entries:
            url, name_hint, local_hint = "", "", ""
            if isinstance(entry, str):
                url = entry
            elif isinstance(entry, dict):
                url = str(entry.get("url") or "")
                name_hint = str(entry.get("name") or "")
                if entry.get("path"):
                    local_hint = Path(str(entry["path"])).name
            else:
                continue
            name = (mapping.get(url) or mapping.get(self.with_new_host(url))) if url else None
            if not name:
                # 字典条目自带 path/name：仅当文件确实落在本主题 files/ 内才提供本地链接
                for hint in (local_hint, name_hint):
                    if hint and self.resolve_file(theme, hint):
                        name = hint
                        break
            display_name = (
                name_hint or local_hint or Path(urlparse(url).path).name or url
            )
            attachments.append(
                {
                    "url": url,
                    "local_url": signed_file_url(name) if name else None,
                    "preview_url": signed_file_url(name, preview=True) if name else None,
                    "name": display_name,
                }
            )
        item["attachments"] = attachments
        item["body_html"] = self.rewrite_body(
            item.get("content_html") or "", item.get("source_url") or "", mapping, theme.slug
        )
        return item

    def resolve_file(self, theme: Theme, name: str) -> Path | None:
        """路径白名单：文件名先过 SAFE_NAME_RE，再确认 resolve() 落在 files/ 内。"""
        if not SAFE_NAME_RE.match(name):
            return None
        candidate = (theme.files_dir / name).resolve()
        base = theme.files_dir.resolve()
        if base not in candidate.parents or not candidate.is_file():
            return None
        return candidate

    def article_id_for_file(self, theme_slug: str, name: str) -> int | None:
        """由本地附件名反查所属文档 id（供附件可见性校验）。"""
        theme = self.find_theme(theme_slug)
        if theme is None or not SAFE_NAME_RE.match(name):
            return None
        mapping = self.attachment_map(theme)
        candidates = {url for url, local in mapping.items() if local == name}
        conn = self._connect(theme.db_path)
        try:
            for url in candidates:
                for lookup in (url, self.with_new_host(url)):
                    row = conn.execute(
                        "SELECT id FROM announcements WHERE source_url=? LIMIT 1", (lookup,)
                    ).fetchone()
                    if row:
                        return int(row[0])
            rows = conn.execute(
                "SELECT id, attachments FROM announcements "
                "WHERE attachments LIKE :pattern",
                {"pattern": f"%{name}%"},
            ).fetchall()
            for row in rows:
                try:
                    entries = json.loads(row[1] or "[]")
                except (json.JSONDecodeError, TypeError):
                    continue
                for entry in entries:
                    if isinstance(entry, dict) and Path(str(entry.get("path") or "")).name == name:
                        return int(row[0])
        finally:
            conn.close()
        return None

    def article_ids(self, theme_slug: str) -> list[int]:
        """列出主题下全部文档 id（供主题级统一应用）。"""
        theme = self.find_theme(theme_slug)
        if theme is None:
            return []
        conn = self._connect(theme.db_path)
        try:
            return [int(row[0]) for row in conn.execute("SELECT id FROM announcements")]
        finally:
            conn.close()

    def get_document(self, theme_slug: str, article_id: int) -> dict | None:
        """按主题与文档 id 取原始标题与正文（供 LLM 预览使用）。"""
        theme = self.find_theme(theme_slug)
        if theme is None:
            return None
        conn = self._connect(theme.db_path)
        try:
            row = conn.execute(
                "SELECT id, title, publish_time, content_text, source_url "
                "FROM announcements WHERE id = ?", (article_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def find_article_by_url(self, url: str) -> dict | None:
        """跨主题按 source_url 定位归档文档，供研究报告引用回链使用。"""
        for theme in self.list_themes():
            conn = self._connect(theme.db_path)
            try:
                row = conn.execute(
                    "SELECT id, title FROM announcements WHERE source_url = ?", (url,)
                ).fetchone()
                if row:
                    return {
                        "theme": theme.slug,
                        "theme_name": theme.name,
                        "id": row[0],
                        "title": row[1],
                        "source_url": url,
                    }
            finally:
                conn.close()
        return None
