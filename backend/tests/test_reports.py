"""研究报告注册、导航分组与引用回链测试。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.services.features import MODULE_DEFS


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_module_groups_match_navigation() -> None:
    groups = {item["module_key"]: item["module_group"] for item in MODULE_DEFS}
    for key in ("search", "events", "persons", "graph"):
        assert groups[key] == "archive"
    assert groups["reports"] == "research"
    assert groups["review"] == "admin"
    assert groups["appearance"] == "admin"


def test_report_list_and_detail(client: TestClient) -> None:
    headers = _headers(client)
    listing = client.get("/api/v1/reports", headers=headers)
    assert listing.status_code == 200
    items = listing.json()["data"]["items"]
    assert len(items) >= 2
    assert any(item["category"] == "建设与管理研究" for item in items)

    slug = next(
        item["slug"] for item in items if item["category"] == "建设与管理研究"
    )
    detail = client.get(f"/api/v1/reports/{slug}", headers=headers)
    assert detail.status_code == 200
    data = detail.json()["data"]
    assert "# " in data["content"]
    assert data["citation_count"] >= 40
    assert data["resolved_count"] == data["citation_count"]

    first_ref = next(iter(data["citations"].values()))[0]
    assert first_ref["archive_theme"]
    article = client.get(
        f"/api/article/{first_ref['archive_theme']}/{first_ref['archive_id']}",
        headers=headers,
    )
    assert article.status_code == 200
    assert article.json()["article"]["id"] == first_ref["archive_id"]


def test_report_not_found(client: TestClient) -> None:
    headers = _headers(client)
    assert client.get("/api/v1/reports/not-exist", headers=headers).status_code == 404


def test_visibility_rules() -> None:
    from app.services.reports import can_see

    assert can_see("public", "anonymous")
    assert can_see("authenticated", "viewer")
    assert not can_see("authenticated", "anonymous")
    assert not can_see("hidden", "viewer")
    assert can_see("hidden", "admin")


def test_hidden_category_disappears_for_viewer() -> None:
    import asyncio

    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository
    from app.services.reports import ResearchReportService

    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            service = ResearchReportService()
            before = await service.visible_categories(repo, "viewer")
            assert len(before) >= 1
            slug = before[0]["slug"]
            try:
                await repo.set_category_visibility(slug, "hidden")
                await session.commit()
                after = await service.visible_categories(repo, "viewer")
                assert all(item["slug"] != slug for item in after)
                detail = await service.get_detail(
                    repo, (await repo.list_reports_by_category(slug))[0]["slug"],
                    "viewer",
                )
                assert detail is None
            finally:
                await repo.set_category_visibility(slug, "authenticated")
                await session.commit()

    asyncio.run(run())


def test_citations_are_isolated_by_version() -> None:
    """P0-1：同一报告跨版本同引用必须各自保存，不得被主键静默吞掉。"""
    import asyncio

    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            slug = "校史素材归类与重要性分析"
            versions = await repo.list_versions(slug)
            assert len(versions) >= 1
            vid = int(versions[0]["id"])
            row = {
                "ref_key": "ZZ1", "title": "跨版本测试", "source_url": "https://example.org/cross-version",
                "note": "", "quote": "引文", "location": "", "source_type": "",
            }
            await repo.replace_citations(slug, [row], version_id=vid)
            # 同一 ref_key/url 写到另一个版本（复用 official 版本 id 或新建）
            other = next((v for v in versions if int(v["id"]) != vid), None)
            if other:
                await repo.replace_citations(slug, [row], version_id=int(other["id"]))
                items = await repo.list_citations(slug, version_id=int(other["id"]))
                assert any(i["ref_key"] == "ZZ1" for i in items), "新版引用被旧版主键吞掉"
            # 清理测试数据
            await session.execute(
                __import__("sqlalchemy").text(
                    "DELETE FROM report_citations WHERE report_slug=:s AND source_url=:u"
                ), {"s": slug, "u": row["source_url"]},
            )
            await session.commit()

    asyncio.run(run())


def test_official_pointer_never_points_to_archived() -> None:
    """P0-2：正式版指针不得指向 archived/draft 版本。"""
    import asyncio

    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            reports = await repo.list_reports(enabled_only=False)
            for report in reports:
                official = await repo.get_official_version(report["slug"])
                if official:
                    assert official["status"] == "official", (
                        f"{report['slug']} 正式指针指向非 official 版本"
                    )

    asyncio.run(run())


def test_refresh_preserves_artifact_id() -> None:
    """P1-3：refresh 重写引用时不得清空已回写的相关件关联。"""
    import asyncio

    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            slug = "校史素材归类与重要性分析"
            versions = await repo.list_versions(slug)
            official = await repo.get_official_version(slug)
            if not official:
                return
            before = {
                i["ref_key"]: i["artifact_id"]
                for i in await repo.list_citations(slug, int(official["id"]))
            }
            if not any(before.values()):
                return  # 当前库由种子脚本回写，测试库可能无此数据
            from app.services.reports import ResearchReportService
            await ResearchReportService().refresh(repo)
            after = {
                i["ref_key"]: i["artifact_id"]
                for i in await repo.list_citations(slug, int(official["id"]))
            }
            for key, aid in before.items():
                if aid:
                    assert after.get(key) == aid, f"{key} 的 artifact_id 被 refresh 清空"

    asyncio.run(run())


def test_hidden_material_citation_is_masked() -> None:
    """P1-1：隐藏材料的引用必须脱敏，匿名不得强制可见。"""
    import asyncio

    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository
    from app.services.reports import ResearchReportService

    async def run() -> None:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            detail = await ResearchReportService().get_detail(
                repo, "学校建设与管理重要事件研究", "anonymous", user=None,
            )
            assert detail is None or all(
                item.get("material_visible") is not False
                or (not item.get("quote") and not item.get("source_url"))
                for items in detail["citations"].values() for item in items
            ), "不可见材料的引用未脱敏"

    asyncio.run(run())


def test_artifact_file_path_boundaries() -> None:
    """相关件本地副本仅接受归档根内的白名单真实文件。"""
    from app.config import get_settings
    from app.services.reports import ResearchReportService

    root = get_settings().archive_root
    service = ResearchReportService()
    assert service.artifact_file(
        {"path": ".workbuddy/web_sources/hrss_intro.html"}
    ) is not None
    assert service.artifact_file({"path": str(root / ".workbuddy/web_sources/hrss_intro.html")}) is not None
    assert service.artifact_file({"path": "C:/Windows/win.ini"}) is None
    assert service.artifact_file(
        {"path": "system/backend/app/config.py"}
    ) is None  # 扩展名不在白名单
    assert service.artifact_file({"path": ""}) is None
    assert service.safe_external("javascript:alert(1)") == ""
    assert service.safe_external("https://example.org") == "https://example.org"


def test_report_detail_masks_local_artifact_path(client: TestClient) -> None:
    """相关件本地路径不得随详情出库；浏览端点须按可见性鉴权。"""
    import asyncio
    from urllib.parse import quote

    from sqlalchemy import text

    from app.config import get_settings
    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    root = get_settings().archive_root

    async def seed() -> int:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            aid = await repo.upsert_artifact(
                report_slug="校史素材归类与重要性分析",
                kind="source", title="__pytest__ 本地副本边界",
                path=".workbuddy/web_sources/hrss_intro.html",
                url="https://example.org/pytest-artifact", visibility="authenticated",
                version_id=None, sort_order=9999,
            )
            await session.commit()
            return aid

    async def cleanup(aid: int) -> None:
        async with get_knowledge_sessionmaker()() as session:
            await session.execute(
                text("DELETE FROM research_artifacts WHERE id = :id"), {"id": aid}
            )
            await session.commit()

    aid = asyncio.run(seed())
    try:
        headers = _headers(client)
        detail = client.get("/api/v1/reports/校史素材归类与重要性分析", headers=headers)
        assert detail.status_code == 200
        assert str(root) not in detail.text, "详情响应泄露本地绝对路径"
        item = next(
            (a for a in detail.json()["data"]["artifacts"] if a["id"] == aid), None
        )
        assert item is not None, "新插入的相关件未出现在详情中"
        assert "path" not in item
        assert item["browse_url"] == (
            f"/api/v1/reports/{quote('校史素材归类与重要性分析', safe='')}"
            f"/artifacts/{aid}/view"
        )
        assert item["external_url"] == "https://example.org/pytest-artifact"
        assert item["force_download"] is True  # HTML 强制下载

        client.cookies.clear()
        assert client.get(item["browse_url"]).status_code == 404, "匿名不应浏览受限相关件"

        resp = client.get(item["browse_url"], headers=headers)
        assert resp.status_code == 200
        assert "attachment" in resp.headers.get("content-disposition", "")
        assert str(root) not in resp.text
    finally:
        asyncio.run(cleanup(aid))


def test_reports_module_has_top_level_nav_path() -> None:
    from app.services.features import FeatureService

    items = FeatureService.instance().get_all(force=True)
    reports = next(item for item in items if item["module_key"] == "reports")
    assert reports["path"] == "/reports"
    assert reports["public"] == 1
    assert reports["label"] == "全部报告"
