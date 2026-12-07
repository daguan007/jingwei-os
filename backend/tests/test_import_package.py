"""方案 A 内容包 dry-run 测试。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from app.config import Settings
from app.services.import_package import ImportPackageError, dry_run


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_zip(tmp_path: Path, name: str, files: dict[str, str | bytes], manifest: dict) -> Path:
    entries = []
    for path, content in files.items():
        if path.startswith("parts/"):
            raw = content if isinstance(content, bytes) else content.encode("utf-8")
            entries.append({
                "path": path,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "size": len(raw),
                "action": "replace",
            })
    manifest["entries"] = entries
    payload = dict(files)
    payload["manifest.json"] = json.dumps(manifest, ensure_ascii=False)
    checksum_lines = [f"{item['sha256']}  {item['path']}" for item in entries]
    payload["checksums.sha256"] = "\n".join(checksum_lines) + "\n"
    package = tmp_path / name
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in payload.items():
            archive.writestr(path, content)
    return package


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        archive_root=tmp_path,
        knowledge_db=str(tmp_path / "data" / "knowledge" / "events.sqlite3"),
        research_dirs="时代背景研究",
        jwt_secret="x" * 32,
        initial_admin_password="Test@1234",
    )


def _init_events(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE source_state (
          theme TEXT, doc_key TEXT, content_sha256 TEXT, crawled_at TEXT,
          last_run_id TEXT, status TEXT, PRIMARY KEY(theme, doc_key)
        );
        CREATE TABLE source_themes (theme TEXT, enabled INTEGER);
        CREATE TABLE research_reports (slug TEXT, visibility TEXT, official_version_id INTEGER);
        CREATE TABLE research_report_versions (
          id INTEGER PRIMARY KEY, report_slug TEXT, version_label TEXT,
          status TEXT, source_count INTEGER
        );
        CREATE TABLE report_citations (report_slug TEXT, version_id INTEGER, ref_key TEXT);
        CREATE TABLE feature_flags (module_key TEXT, visible INTEGER, public INTEGER);
        CREATE TABLE theme_visibility (theme TEXT, visible INTEGER);
        CREATE TABLE material_visibility (theme TEXT, article_id INTEGER, visibility TEXT);
        """
    )
    conn.execute("INSERT INTO source_themes (theme, enabled) VALUES ('测试主题', 1)")
    conn.execute("INSERT INTO feature_flags VALUES ('reports', 1, 0)")
    conn.commit()
    conn.close()


def _theme_db(path: Path, docs: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE announcements (
          source_url TEXT, title TEXT, publisher TEXT, publish_time TEXT,
          content_sha256 TEXT, attachments TEXT, source_path TEXT, raw_file TEXT
        )
        """
    )
    conn.execute("CREATE TABLE announcements_fts (source_url TEXT, content_text TEXT)")
    for url, sha in docs:
        conn.execute(
            "INSERT INTO announcements VALUES (?,?,?,?,?,?,?,?)",
            (url, url, "", "", sha, "[]", "", ""),
        )
    conn.commit()
    conn.close()


def test_theme_dry_run_reports_diff(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    _theme_db(
        settings.archives_root / "测试主题" / "db" / "test.sqlite3",
        [("gdjys://a", _sha("old")), ("gdjys://gone", _sha("gone"))],
    )
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-theme-001",
        "kind": "theme",
        "mode": "overlay",
        "source_environment": "local",
        "target_environment": "production",
        "created_at": "2026-12-05T00:00:00",
        "target_scope": {"theme": "测试主题"},
        "apply_options": {"dry_run_default": True},
    }
    files = {
        "parts/theme/测试主题/db/test.sqlite3": "",
        "parts/theme/测试主题/files/a.html": "<p>a</p>",
        "parts/theme/测试主题/manifest.json": json.dumps(
            {"stats": {"total": 2}}, ensure_ascii=False
        ),
    }
    package = _make_zip(tmp_path, "theme.zip", files, manifest)
    # 用真实 DB 内容替换占位，并重新生成 checksums
    db = tmp_path / "pkg-theme-db.sqlite3"
    _theme_db(db, [("gdjys://a", _sha("new")), ("gdjys://b", _sha("b"))])
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE announcements SET attachments=? WHERE source_url='gdjys://b'",
        (json.dumps([{
            "name": "a.html",
            "path": "校史档案/测试主题/files/a.html",
            "url": "",
            "sha256": _sha("<p>a</p>"),
        }], ensure_ascii=False),),
    )
    conn.commit()
    conn.close()
    file_map = dict(files)
    file_map["parts/theme/测试主题/db/test.sqlite3"] = db.read_bytes()
    package = _make_zip(tmp_path, "theme.zip", file_map, manifest)

    report = dry_run(package, settings)
    assert report["status"] in {"passed", "passed_with_warnings"}
    assert report["diffs"]["theme"]["added"] == 1
    assert report["diffs"]["theme"]["changed"] == 1
    assert report["diffs"]["theme"]["orphaned_candidates"] == 1
    assert report["confirm_token"] is None
    assert Path(str(report["report_path"]).replace("<SYSTEM_ROOT>/", "")) == Path(
        "data/import/reports/pkg-theme-001.json"
    ) or report["report_path"].endswith("pkg-theme-001.json")


def test_forbidden_path_is_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-forbidden-001",
        "kind": "theme",
        "mode": "overlay",
        "target_scope": {"theme": "测试主题"},
    }
    package = _make_zip(
        tmp_path,
        "forbidden.zip",
        {"parts/runtime/users/secret.txt": "x"},
        manifest,
    )
    report = dry_run(package, settings)
    assert report["status"] == "blocked"
    assert any("非法或禁止" in item or "禁止文件" in item for item in report["blockers"])


def test_checksum_mismatch_is_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-checksum-001",
        "kind": "report",
        "mode": "overlay",
        "target_scope": {"category": "时代背景研究"},
    }
    package = _make_zip(
        tmp_path,
        "checksum.zip",
        {"parts/report/时代背景研究/a.md": "# A\n"},
        manifest,
    )
    with zipfile.ZipFile(package) as archive:
        payload = {name: archive.read(name) for name in archive.namelist()}
    text = payload["checksums.sha256"].decode("utf-8")
    payload["checksums.sha256"] = text.replace(text.split()[0], "0" * 64, 1).encode("utf-8")
    with zipfile.ZipFile(package, "w") as archive:
        for name, content in payload.items():
            archive.writestr(name, content)
    report = dry_run(package, settings)
    assert report["status"] == "blocked"
    assert any("校验和" in item for item in report["blockers"])


def test_report_dry_run_counts_new_report(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-report-001",
        "kind": "report",
        "mode": "overlay",
        "target_scope": {"category": "时代背景研究"},
        "apply_options": {"allow_official_switch": False},
    }
    md = "# 测试报告\n\n- [A1] [档案原文](https://example.com/a)\n"
    meta = json.dumps({"version": "v1.0", "status": "draft", "changelog": "初稿"}, ensure_ascii=False)
    package = _make_zip(
        tmp_path,
        "report.zip",
        {
            "parts/report/时代背景研究/测试报告.md": md,
            "parts/report/时代背景研究/测试报告.meta.json": meta,
        },
        manifest,
    )
    report = dry_run(package, settings)
    assert report["status"] in {"passed", "passed_with_warnings"}
    assert report["diffs"]["report"]["new_reports"] == 1
    assert report["diffs"]["report"]["new_versions"] == 1
    assert report["diffs"]["report"]["items"][0]["citation_count"] == 1


def test_policy_dry_run_flags_hidden_to_public(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-policy-001",
        "kind": "policy",
        "mode": "merge",
        "target_scope": {},
    }
    policy = {
        "feature_flags_visibility": [
            {"module_key": "reports", "visible": True, "public": True}
        ]
    }
    package = _make_zip(
        tmp_path,
        "policy.zip",
        {"parts/policy/policy.json": json.dumps(policy, ensure_ascii=False)},
        manifest,
    )
    report = dry_run(package, settings)
    assert report["status"] == "passed_with_warnings"
    assert report["diffs"]["policy"]["hidden_to_public"] == 1
    assert any("public" in item for item in report["warnings"])


def test_cli_dry_run_returns_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.import_package as cli

    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    manifest = {
        "schema_version": 1,
        "package_id": "pkg-cli-001",
        "kind": "policy",
        "mode": "merge",
        "target_scope": {},
    }
    package = _make_zip(
        tmp_path,
        "cli.zip",
        {"parts/policy/policy.json": json.dumps({}, ensure_ascii=False)},
        manifest,
    )
    code = cli.main(["--dry-run", str(package)])
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert code == 0
    assert payload["package_id"] == "pkg-cli-001"
    assert payload["status"] == "passed"


def test_invalid_package_path_raises(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _init_events(settings.knowledge_db_path)
    with pytest.raises(ImportPackageError):
        dry_run(tmp_path / "missing.zip", settings)
