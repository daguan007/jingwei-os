"""方案 A：内容包 dry-run。

v0.1 仅做包校验与现网只读差异报告；不写归档库、不写事件库、不提供 apply。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import stat
import uuid
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from ..config import Settings

SCHEMA_VERSION = 1
MAX_ENTRIES = 5000
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
PACKAGE_ID_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5.-]{3,120}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
REF_LINE = re.compile(r"^\s*[-*]\s*\[([A-Za-z]+\d+)\]\s*(.*)$")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_DRIVE_ABS = (
    "^" + chr(91) + "A-Za-z" + chr(93) + ":"
    + chr(91) + chr(92) + "/" + chr(93)
)
ABSOLUTE_RE = re.compile(
    "(?:" + _DRIVE_ABS + ")|(?:^\\\\\\\\[^\\\\\\\\]+)|(?:^/)"
)
FORBIDDEN_NAMES = {
    ".env",
    "events.sqlite3",
    "users",
    "audit_logs",
    "resource_access_logs",
    "feedback_submissions",
    "feedback_attachments",
    "security_settings",
    "llm_settings",
    "prompt_profiles",
    "prompt_profile_rules",
}
REPORT_VISIBILITIES = {"hidden", "authenticated", "public"}
MATERIAL_VISIBILITIES = {"public", "authenticated", "restricted", "hidden"}
VERSION_STATUSES = {"draft", "review", "official", "archived"}


class ImportPackageError(Exception):
    pass


def _safe_path(value: str) -> bool:
    if not value or "\\" in value or "\x00" in value:
        return False
    if ABSOLUTE_RE.search(value):
        return False
    parts = PurePosixPath(value).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        return False
    return True


def _is_forbidden_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    for part in parts:
        if part in FORBIDDEN_NAMES or part.startswith("feedback_"):
            return True
    return False


def _slugify(value: str) -> str:
    return (
        re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_-]+", "_", value).strip("_") or "report"
    )


def _document_fingerprint(doc: dict[str, Any]) -> str:
    parts = (
        str(doc.get("title") or ""),
        str(doc.get("publisher") or ""),
        str(doc.get("publish_time") or ""),
        str(doc.get("content_sha256") or ""),
    )
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ro_uri(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def _connect_ro(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    conn = sqlite3.connect(_ro_uri(path), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _resolve_settings(settings: Settings | None) -> Settings:
    return settings or Settings()


def _report_root(settings: Settings) -> Path:
    return settings.knowledge_db_path.parent.parent / "import"


def _safe_rmtree(target: Path, parent: Path) -> None:
    if not target.resolve().is_relative_to(parent.resolve()):
        raise ImportPackageError("暂存目录越界")
    if target.exists():
        shutil.rmtree(target)


def _load_zip_manifest(package_path: Path) -> tuple[dict[str, Any], str]:
    try:
        archive = zipfile.ZipFile(package_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ImportPackageError(f"无法打开 zip 包：{exc}") from exc
    with archive:
        try:
            raw = archive.read("manifest.json")
        except KeyError as exc:
            raise ImportPackageError("缺少 manifest.json") from exc
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ImportPackageError("manifest.json 不是合法 UTF-8 JSON") from exc
    if not isinstance(manifest, dict):
        raise ImportPackageError("manifest.json 顶层必须是对象")
    package_id = str(manifest.get("package_id") or "")
    if not PACKAGE_ID_RE.fullmatch(package_id):
        raise ImportPackageError("package_id 非法")
    return manifest, package_id


def _validate_zip_entries(archive: zipfile.ZipFile) -> tuple[list[str], int]:
    names: list[str] = []
    total = 0
    for info in archive.infolist():
        name = info.filename
        if not _safe_path(name) or _is_forbidden_path(name):
            raise ImportPackageError(f"非法或禁止的包内路径：{name!r}")
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        if file_type not in (0, stat.S_IFREG, stat.S_IFDIR) or stat.S_ISLNK(mode):
            raise ImportPackageError(f"不支持的文件类型：{name!r}")
        if info.flag_bits & 0x1:
            raise ImportPackageError(f"不支持加密文件：{name!r}")
        if info.is_dir():
            continue
        names.append(name)
        total += int(info.file_size)
    if len(names) > MAX_ENTRIES or total > MAX_TOTAL_BYTES:
        raise ImportPackageError("包内文件或总大小超限")
    return names, total


def _extract_package(package_path: Path, staging: Path) -> tuple[list[str], int]:
    with zipfile.ZipFile(package_path) as archive:
        names, total = _validate_zip_entries(archive)
        archive.extractall(staging)
    for name in names:
        target = (staging / name).resolve()
        if not target.is_relative_to(staging.resolve()):
            raise ImportPackageError(f"解包路径越界：{name!r}")
    return names, total


def _parse_manifest(manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if int(manifest.get("schema_version") or 0) != SCHEMA_VERSION:
        raise ImportPackageError(f"schema_version 必须为 {SCHEMA_VERSION}")
    kind = str(manifest.get("kind") or "")
    if kind not in {"theme", "report", "policy"}:
        raise ImportPackageError(f"不支持的包类型：{kind}")
    mode = str(manifest.get("mode") or "overlay")
    if kind == "policy":
        if mode != "merge":
            raise ImportPackageError("policy 包 mode 必须为 merge")
    elif mode != "overlay":
        raise ImportPackageError("v0.1 仅支持 overlay 模式")
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        raise ImportPackageError("entries 必须是数组")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ImportPackageError("entries 元素必须是对象")
        path = str(entry.get("path") or "")
        sha = str(entry.get("sha256") or "")
        size = entry.get("size")
        action = str(entry.get("action") or "")
        if not _safe_path(path) or path in seen:
            raise ImportPackageError(f"entry 路径非法或重复：{path!r}")
        if not SHA256_RE.fullmatch(sha):
            raise ImportPackageError(f"entry sha256 非法：{path!r}")
        if not isinstance(size, int) or size < 0:
            raise ImportPackageError(f"entry size 非法：{path!r}")
        if action not in {"add", "replace"}:
            raise ImportPackageError(f"v0.1 不支持的 action：{action!r}")
        seen.add(path)
        normalized.append({"path": path, "sha256": sha.lower(), "size": size, "action": action})
    return normalized, manifest


def _verify_checksums(staging: Path, entries: list[dict[str, Any]]) -> None:
    path = staging / "checksums.sha256"
    if not path.is_file():
        raise ImportPackageError("缺少 checksums.sha256")
    expected: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not SHA256_RE.fullmatch(parts[0]):
            raise ImportPackageError("checksums.sha256 格式非法")
        name = parts[1].lstrip("*").strip()
        if not _safe_path(name) or name in expected:
            raise ImportPackageError(f"checksums 路径非法或重复：{name!r}")
        expected[name] = parts[0].lower()
    entry_map = {item["path"]: item for item in entries}
    if set(expected) != set(entry_map):
        raise ImportPackageError("checksums 与 manifest entries 不一致")
    for name, sha in expected.items():
        file_path = staging / name
        if not file_path.is_file():
            raise ImportPackageError(f"包内缺少文件：{name!r}")
        if sha != entry_map[name]["sha256"] or _sha256_file(file_path) != sha:
            raise ImportPackageError(f"校验和不一致：{name!r}")
        if file_path.stat().st_size != entry_map[name]["size"]:
            raise ImportPackageError(f"文件大小不一致：{name!r}")


def _add_check(checks: list[dict[str, str]], name: str, status: str, detail: str) -> None:
    checks.append({"name": name, "status": status, "detail": detail})


def _validate_entries_scope(
    kind: str, entries: list[dict[str, Any]], manifest: dict[str, Any]
) -> tuple[str, list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    scope = manifest.get("target_scope") or {}
    if not isinstance(scope, dict):
        blockers.append("target_scope 必须是对象")
        return "", blockers, warnings
    entry_paths = [item["path"] for item in entries]
    if kind == "theme":
        theme = str(scope.get("theme") or "")
        if not PACKAGE_ID_RE.fullmatch(theme):
            blockers.append("theme target_scope.theme 非法")
            return "", blockers, warnings
        prefix = f"parts/theme/{theme}/"
        if not all(path.startswith(prefix) for path in entry_paths):
            blockers.append("theme 包存在越界路径")
        dbs = [path for path in entry_paths if path.endswith(".sqlite3")]
        if len(dbs) != 1 or not dbs[0].startswith(prefix + "db/"):
            blockers.append("theme 包必须且只能在 db/ 下包含一个 sqlite3")
        other_sqlite = [path for path in entry_paths if path.endswith(".sqlite3") and path not in dbs]
        if other_sqlite:
            blockers.append("theme 包存在非 db/ 下的 sqlite3")
        return theme, blockers, warnings
    if kind == "report":
        category = str(scope.get("category") or "")
        if not PACKAGE_ID_RE.fullmatch(category):
            blockers.append("report target_scope.category 非法")
            return "", blockers, warnings
        prefix = f"parts/report/{category}/"
        if not all(path.startswith(prefix) for path in entry_paths):
            blockers.append("report 包存在越界路径")
        if any(path.endswith(".sqlite3") for path in entry_paths):
            blockers.append("report 包禁止 sqlite3")
        return category, blockers, warnings
    if any(path != "parts/policy/policy.json" for path in entry_paths):
        blockers.append("policy 包只能包含 parts/policy/policy.json")
    return "", blockers, warnings


def _read_theme_db(path: Path, theme: str, entry_paths: set[str]) -> tuple[dict[str, dict], list[str], list[str]]:
    docs: dict[str, dict] = {}
    blockers: list[str] = []
    warnings: list[str] = []
    conn = _connect_ro(path)
    if conn is None:
        return docs, blockers, warnings
    try:
        cols = _columns(conn, "announcements")
        required = {"source_url", "title", "publisher", "publish_time", "content_sha256"}
        if not cols:
            blockers.append("主题库缺少 announcements 表")
            return docs, blockers, warnings
        missing = required - cols
        if missing:
            blockers.append(f"announcements 缺少字段：{', '.join(sorted(missing))}")
            return docs, blockers, warnings
        if not _table_exists(conn, "announcements_fts"):
            blockers.append("主题库缺少 announcements_fts 表")
        rows = conn.execute(
            "SELECT source_url,title,publisher,publish_time,content_sha256,"
            "attachments,source_path,raw_file FROM announcements"
        ).fetchall()
        seen: set[str] = set()
        for row in rows:
            doc = dict(row)
            key = str(doc.get("source_url") or "").strip()
            if not key:
                blockers.append("存在 source_url 为空的公告")
                continue
            if key in seen:
                blockers.append(f"source_url 重复：{key[:80]}")
                continue
            seen.add(key)
            sha = str(doc.get("content_sha256") or "")
            if not SHA256_RE.fullmatch(sha):
                blockers.append(f"content_sha256 非法：{key[:80]}")
            doc["fingerprint"] = _document_fingerprint(doc)
            docs[key] = doc
            for field in ("source_path", "raw_file"):
                value = str(doc.get(field) or "")
                if value and not _safe_path(value):
                    blockers.append(f"{field} 使用非相对路径：{value[:80]}")
            raw_attachments = str(doc.get("attachments") or "[]")
            try:
                attachments = json.loads(raw_attachments)
            except ValueError:
                blockers.append(f"attachments 不是合法 JSON：{key[:80]}")
                continue
            if not isinstance(attachments, list):
                blockers.append(f"attachments 必须是数组：{key[:80]}")
                continue
            for item in attachments:
                if not isinstance(item, dict):
                    blockers.append(f"attachments 元素非法：{key[:80]}")
                    continue
                file_path = str(item.get("path") or "")
                if not file_path:
                    continue
                if not _safe_path(file_path):
                    blockers.append(f"附件路径使用非相对路径：{file_path[:80]}")
                    continue
                expected_prefix = f"校史档案/{theme}/files/"
                if file_path.startswith(expected_prefix):
                    rel = file_path[len(expected_prefix):]
                    package_path = f"parts/theme/{theme}/files/{rel}"
                    if package_path not in entry_paths:
                        blockers.append(f"包内缺少附件文件：{package_path}")
                elif file_path.startswith("files/"):
                    package_path = f"parts/theme/{theme}/{file_path}"
                    if package_path not in entry_paths:
                        blockers.append(f"包内缺少附件文件：{package_path}")
                else:
                    warnings.append(f"附件路径不在预期 files/ 目录：{file_path[:80]}")
    finally:
        conn.close()
    return docs, blockers, warnings


def _compare_theme(
    settings: Settings,
    theme: str,
    package_docs: dict[str, dict],
    entry_paths: set[str],
) -> tuple[dict[str, Any], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    live_db = None
    for candidate in sorted((settings.archives_root / theme / "db").glob("*.sqlite3")):
        live_db = candidate
        break
    live_docs: dict[str, dict] = {}
    if live_db is None:
        warnings.append("生产环境未找到同名主题库，将按新增主题处理")
    else:
        live_docs, live_blockers, live_warnings = _read_theme_db(live_db, theme, entry_paths)
        blockers.extend(live_blockers)
        warnings.extend(live_warnings)

    package_keys = set(package_docs)
    live_keys = set(live_docs)
    added = sorted(package_keys - live_keys)
    orphaned = sorted(live_keys - package_keys)
    changed = sorted(
        key for key in package_keys & live_keys
        if package_docs[key]["fingerprint"] != live_docs[key]["fingerprint"]
    )
    unchanged = len(package_keys & live_keys) - len(changed)

    state_added = state_changed = state_orphaned = 0
    conn = _connect_ro(settings.knowledge_db_path)
    if conn is None:
        warnings.append("事件库不存在，跳过 source_state 比对")
    else:
        try:
            if not _table_exists(conn, "source_state"):
                warnings.append("事件库缺少 source_state 表，跳过同步水位比对")
            else:
                rows = conn.execute(
                    "SELECT doc_key,content_sha256 FROM source_state WHERE theme=?",
                    (theme,),
                ).fetchall()
                state = {str(row["doc_key"]): str(row["content_sha256"]) for row in rows}
                state_added = len(package_keys - set(state))
                state_orphaned = len(set(state) - package_keys)
                state_changed = sum(
                    1 for key in package_keys & set(state)
                    if package_docs[key]["fingerprint"] != state[key]
                )
            if not _table_exists(conn, "source_themes"):
                warnings.append("事件库缺少 source_themes 表，跳过注册状态比对")
            else:
                row = conn.execute(
                    "SELECT enabled FROM source_themes WHERE theme=?", (theme,)
                ).fetchone()
                if row is None:
                    warnings.append("主题尚未注册；apply 后需先注册并启用")
                elif not int(row["enabled"] or 0):
                    warnings.append("主题已注册但 enabled=0，不会参与正式同步")
        finally:
            conn.close()
    return {
        "added": len(added),
        "changed": len(changed),
        "orphaned_candidates": len(orphaned),
        "unchanged": unchanged,
        "sync_state": {
            "added": state_added,
            "changed": state_changed,
            "orphaned_candidates": state_orphaned,
        },
        "samples": {
            "added": added[:20],
            "changed": changed[:20],
            "orphaned_candidates": orphaned[:20],
        },
    }, blockers, warnings


def _validate_theme(
    staging: Path,
    settings: Settings,
    theme: str,
    entry_paths: set[str],
) -> tuple[dict[str, Any], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    db_paths = sorted((staging / "parts" / "theme" / theme / "db").glob("*.sqlite3"))
    if len(db_paths) != 1:
        blockers.append("theme 包必须包含一个 db/*.sqlite3")
        return {}, blockers, warnings
    docs, db_blockers, db_warnings = _read_theme_db(db_paths[0], theme, entry_paths)
    blockers.extend(db_blockers)
    warnings.extend(db_warnings)
    manifest_path = staging / "parts" / "theme" / theme / "manifest.json"
    if manifest_path.is_file():
        try:
            theme_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError):
            blockers.append("主题 manifest.json 不是合法 JSON")
        else:
            total = (theme_manifest.get("stats") or {}).get("total")
            if isinstance(total, int) and total != len(docs):
                blockers.append(f"主题 manifest stats.total={total} 与 DB 条数 {len(docs)} 不一致")
    else:
        warnings.append("主题包缺少自身 manifest.json")
    diff, diff_blockers, diff_warnings = _compare_theme(settings, theme, docs, entry_paths)
    blockers.extend(diff_blockers)
    warnings.extend(diff_warnings)
    return {
        **diff,
        "theme": theme,
        "document_count": len(docs),
        "file_changes": len(entry_paths),
    }, blockers, warnings


def _validate_report(
    staging: Path,
    settings: Settings,
    category: str,
    entry_paths: set[str],
    apply_options: dict[str, Any],
) -> tuple[dict[str, Any], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    configured = {item.strip() for item in str(settings.research_dirs).split(",") if item.strip()}
    if category not in configured:
        blockers.append(f"分类 {category!r} 不在 RESEARCH_DIRS 中")
    prefix = f"parts/report/{category}/"
    md_entries = sorted(path for path in entry_paths if path.startswith(prefix) and path.endswith(".md"))
    if not md_entries:
        blockers.append("report 包至少需要一个 .md 文件")
        return {}, blockers, warnings
    conn = _connect_ro(settings.knowledge_db_path)
    report_rows: dict[str, sqlite3.Row] = {}
    version_rows: dict[tuple[str, str], sqlite3.Row] = {}
    if conn is None:
        warnings.append("事件库不存在，跳过报告注册比对")
    else:
        try:
            if _table_exists(conn, "research_reports"):
                for row in conn.execute("SELECT * FROM research_reports"):
                    report_rows[str(row["slug"])] = row
            else:
                warnings.append("事件库缺少 research_reports 表")
            if _table_exists(conn, "research_report_versions"):
                for row in conn.execute("SELECT * FROM research_report_versions"):
                    version_rows[(str(row["report_slug"]), str(row["version_label"]))] = row
            else:
                warnings.append("事件库缺少 research_report_versions 表")
        finally:
            conn.close()
    new_reports = new_versions = citation_changes = 0
    official_switch = False
    processed: list[dict[str, Any]] = []
    for entry in md_entries:
        rel = entry[len(prefix):]
        stem = Path(rel).stem
        slug = _slugify(stem)
        text = (staging / entry).read_text(encoding="utf-8", errors="replace")
        meta_path = staging / prefix / f"{stem}.meta.json"
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
                else:
                    blockers.append(f"{stem}.meta.json 顶层必须是对象")
            except (UnicodeDecodeError, ValueError):
                blockers.append(f"{stem}.meta.json 不是合法 JSON")
        else:
            warnings.append(f"{stem}.meta.json 缺失，按默认版本信息处理")
        version_label = str(meta.get("version") or "v1.0")
        status = str(meta.get("status") or "draft")
        if status not in VERSION_STATUSES:
            blockers.append(f"{stem} status 非法：{status}")
        citation_count = 0
        for line in text.splitlines():
            match = REF_LINE.match(line)
            if match:
                citation_count += len(LINK.findall(match.group(2)))
        if slug not in report_rows:
            new_reports += 1
        version_key = (slug, version_label)
        current_version = version_rows.get(version_key)
        if current_version is None:
            new_versions += 1
        else:
            current_count = int(current_version["source_count"] or 0)
            if current_count != citation_count:
                citation_changes += 1
        current_report = report_rows.get(slug)
        if status == "official" and current_report is not None:
            current_official = current_report["official_version_id"]
            if current_official and current_version is not None and int(current_official) != int(current_version["id"]):
                official_switch = True
                if not bool(apply_options.get("allow_official_switch", False)):
                    blockers.append(f"{stem} 请求切换 official，但 allow_official_switch=false")
            elif current_official is None:
                warnings.append(f"{stem} 新版本标记 official，apply 时需显式设置 official 指针")
        if status == "official" and current_report is None:
            warnings.append(f"{stem} 为新报告且 status=official，apply 时需显式设置 official 指针")
        for line_no, line in enumerate(text.splitlines(), 1):
            if ABSOLUTE_RE.search(line):
                warnings.append(f"{stem}.md 第 {line_no} 行疑似绝对路径")
                break
        processed.append({
            "slug": slug,
            "version": version_label,
            "status": status,
            "citation_count": citation_count,
        })
    return {
        "category": category,
        "reports": len(processed),
        "new_reports": new_reports,
        "new_versions": new_versions,
        "citation_changes": citation_changes,
        "official_switch": official_switch,
        "items": processed[:100],
    }, blockers, warnings


def _validate_policy(
    staging: Path, settings: Settings
) -> tuple[dict[str, Any], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    path = staging / "parts" / "policy" / "policy.json"
    if not path.is_file():
        return {}, ["缺少 parts/policy/policy.json"], warnings
    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}, ["policy.json 不是合法 JSON"], warnings
    if not isinstance(policy, dict):
        return {}, ["policy.json 顶层必须是对象"], warnings
    allowed = {
        "theme_visibility",
        "material_visibility",
        "research_category_visibility",
        "research_report_visibility",
        "feature_flags_visibility",
        "category_sort_order",
    }
    unknown = set(policy) - allowed
    if unknown:
        blockers.append(f"policy.json 含禁止字段：{', '.join(sorted(unknown))}")
    for key, items in policy.items():
        if key not in allowed or not isinstance(items, list):
            if key in allowed:
                blockers.append(f"policy.{key} 必须是数组")
            continue
        for item in items:
            if not isinstance(item, dict):
                blockers.append(f"policy.{key} 元素必须是对象")
                continue
            if key in {"theme_visibility", "feature_flags_visibility"}:
                if "visible" in item and not isinstance(item["visible"], bool):
                    blockers.append(f"policy.{key}.visible 必须是布尔值")
                if "public" in item and not isinstance(item["public"], bool):
                    blockers.append(f"policy.{key}.public 必须是布尔值")
            elif key == "category_sort_order":
                if not isinstance(item.get("sort_order"), int):
                    blockers.append("policy.category_sort_order.sort_order 必须是整数")
            else:
                value = str(item.get("visibility") or "")
                valid = MATERIAL_VISIBILITIES if key == "material_visibility" else REPORT_VISIBILITIES
                if value not in valid:
                    blockers.append(f"policy.{key}.visibility 非法：{value}")

    conn = _connect_ro(settings.knowledge_db_path)
    changed_items = 0
    hidden_to_public = 0
    if conn is None:
        warnings.append("事件库不存在，跳过策略现值比对")
    else:
        try:
            for item in policy.get("theme_visibility", []) or []:
                if not isinstance(item, dict) or not _table_exists(conn, "theme_visibility"):
                    continue
                row = conn.execute(
                    "SELECT visible FROM theme_visibility WHERE theme=?", (str(item.get("theme") or ""),)
                ).fetchone()
                before = bool(int(row["visible"] or 0)) if row else False
                after = bool(item.get("visible", before))
                if before != after:
                    changed_items += 1
                if not before and after:
                    hidden_to_public += 1
            for item in policy.get("material_visibility", []) or []:
                if not isinstance(item, dict) or not _table_exists(conn, "material_visibility"):
                    continue
                row = conn.execute(
                    "SELECT visibility FROM material_visibility WHERE theme=? AND article_id=?",
                    (str(item.get("theme") or ""), int(item.get("article_id") or 0)),
                ).fetchone()
                before = str(row["visibility"] or "") if row else ""
                after = str(item.get("visibility") or before)
                if before != after:
                    changed_items += 1
                if after == "public" and before != "public":
                    hidden_to_public += 1
            for key, table, column in (
                ("research_category_visibility", "research_categories", "slug"),
                ("research_report_visibility", "research_reports", "slug"),
            ):
                for item in policy.get(key, []) or []:
                    if not isinstance(item, dict) or not _table_exists(conn, table):
                        continue
                    row = conn.execute(
                        f"SELECT visibility FROM {table} WHERE {column}=?", (str(item.get("slug") or ""),)
                    ).fetchone()
                    before = str(row["visibility"] or "") if row else ""
                    after = str(item.get("visibility") or before)
                    if before != after:
                        changed_items += 1
                    if after == "public" and before != "public":
                        hidden_to_public += 1
            for item in policy.get("feature_flags_visibility", []) or []:
                if not isinstance(item, dict) or not _table_exists(conn, "feature_flags"):
                    continue
                row = conn.execute(
                    "SELECT visible,public FROM feature_flags WHERE module_key=?",
                    (str(item.get("module_key") or ""),)
                ).fetchone()
                before_v = bool(int(row["visible"] or 0)) if row else False
                before_p = bool(int(row["public"] or 0)) if row else False
                after_v = bool(item.get("visible", before_v))
                after_p = bool(item.get("public", before_p))
                if before_v != after_v or before_p != after_p:
                    changed_items += 1
                if not before_p and after_p:
                    hidden_to_public += 1
            for item in policy.get("category_sort_order", []) or []:
                if not isinstance(item, dict) or not _table_exists(conn, "research_categories"):
                    continue
                row = conn.execute(
                    "SELECT sort_order FROM research_categories WHERE slug=?", (str(item.get("slug") or ""),)
                ).fetchone()
                before = int(row["sort_order"] or 0) if row else 0
                after = int(item.get("sort_order", before))
                if before != after:
                    changed_items += 1
        finally:
            conn.close()
    if hidden_to_public:
        warnings.append(f"策略包包含 {hidden_to_public} 项 hidden/private → public 变更，需人工确认")
    return {
        "changed_items": changed_items,
        "hidden_to_public": hidden_to_public,
        "keys": sorted(k for k, v in policy.items() if isinstance(v, list) and v),
    }, blockers, warnings


def dry_run(package_path: str | Path, settings: Settings | None = None) -> dict[str, Any]:
    """校验内容包并生成只读差异报告。"""
    settings = _resolve_settings(settings)
    package = Path(package_path).resolve()
    if not package.is_file() or package.suffix.lower() != ".zip":
        raise ImportPackageError("package_path 必须是存在的 zip 文件")
    manifest, package_id = _load_zip_manifest(package)
    root = _report_root(settings)
    staging_root = root / "staging"
    reports_root = root / "reports"
    staging_root.mkdir(parents=True, exist_ok=True)
    reports_root.mkdir(parents=True, exist_ok=True)
    staging = staging_root / package_id
    _safe_rmtree(staging, staging_root)

    checks: list[dict[str, str]] = []
    blockers: list[str] = []
    warnings: list[str] = []
    diff: dict[str, Any] = {}
    try:
        extracted, total = _extract_package(package, staging)
        _add_check(checks, "zip_structure", "passed", f"解包 {len(extracted)} 个文件，共 {total} 字节")
        entries, parsed_manifest = _parse_manifest(manifest)
        _add_check(checks, "manifest", "passed", "schema 与 entries 合法")
        expected_paths = {"manifest.json", "checksums.sha256"} | {item["path"] for item in entries}
        extra = set(extracted) - expected_paths
        if extra:
            blockers.append(f"存在未声明文件：{', '.join(sorted(extra)[:10])}")
        entry_paths = {item["path"] for item in entries}
        for path in entry_paths:
            if _is_forbidden_path(path):
                blockers.append(f"禁止文件路径：{path}")
        try:
            _verify_checksums(staging, entries)
            _add_check(checks, "checksums", "passed", "所有 entry 校验和一致")
        except ImportPackageError as exc:
            blockers.append(str(exc))
            _add_check(checks, "checksums", "failed", str(exc))
        kind = str(parsed_manifest.get("kind") or "")
        apply_options = parsed_manifest.get("apply_options") or {}
        if not isinstance(apply_options, dict):
            blockers.append("apply_options 必须是对象")
            apply_options = {}
        scope_value, scope_blockers, scope_warnings = _validate_entries_scope(kind, entries, parsed_manifest)
        blockers.extend(scope_blockers)
        warnings.extend(scope_warnings)
        _add_check(checks, "entries_scope", "failed" if scope_blockers else "passed", f"kind={kind}")
        if kind == "theme" and scope_value and not blockers:
            diff, d_blockers, d_warnings = _validate_theme(staging, settings, scope_value, entry_paths)
            blockers.extend(d_blockers)
            warnings.extend(d_warnings)
        elif kind == "report" and scope_value and not blockers:
            diff, d_blockers, d_warnings = _validate_report(
                staging, settings, scope_value, entry_paths, apply_options
            )
            blockers.extend(d_blockers)
            warnings.extend(d_warnings)
        elif kind == "policy" and not blockers:
            diff, d_blockers, d_warnings = _validate_policy(staging, settings)
            blockers.extend(d_blockers)
            warnings.extend(d_warnings)
    except (ImportPackageError, OSError, sqlite3.DatabaseError, zipfile.BadZipFile) as exc:
        blockers.append(str(exc))
        _add_check(checks, "package", "failed", str(exc))

    status = "blocked"
    if not blockers:
        status = "passed_with_warnings" if warnings else "passed"
    nested_diff = {kind: diff} if diff else {}
    report = {
        "package_id": package_id,
        "kind": str(manifest.get("kind") or ""),
        "status": status,
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "staging_path": f"<SYSTEM_ROOT>/data/import/staging/{package_id}",
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
        "diffs": nested_diff,
        "apply_plan": [
            "v0.1 仅执行 dry-run；apply 将在 v0.2 启用",
            "apply 前必须重新校验 checksum 与确认令牌",
            "apply 顺序：备份 → 文件落地 → sync/refresh → policy apply → smoke test",
        ],
        "rollback_plan": [
            "备份 events.sqlite3",
            "备份受影响主题或报告目录",
            "失败时恢复备份并重新执行 health 检查",
        ],
        "confirm_token": None,
        "expires_at": None,
    }
    report["report_path"] = f"<SYSTEM_ROOT>/data/import/reports/{package_id}.json"
    report_path = reports_root / f"{package_id}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
