"""相关件能力分类、内容预览与文档名输出测试。"""
from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import get_settings
from app.services import artifact_preview


def test_capability_mapping() -> None:
    assert artifact_preview.capability(".csv") == "table"
    assert artifact_preview.capability(".json") == "text"
    assert artifact_preview.capability(".html") == "html"
    assert artifact_preview.capability(".htm") == "html"
    assert artifact_preview.capability(".docx") == "text"
    assert artifact_preview.capability(".xlsx") == "table"
    assert artifact_preview.capability(".pdf") == "pdf"
    assert artifact_preview.capability(".jpg") == "image"
    assert artifact_preview.capability(".doc") == "download"
    assert artifact_preview.capability(".xls") == "download"
    assert artifact_preview.capability(".svg") == "download"
    assert artifact_preview.is_inline(".pdf")
    assert artifact_preview.is_inline(".png")
    assert not artifact_preview.is_inline(".html")


def test_csv_preview_handles_quotes_and_bom(tmp_path: Path) -> None:
    """CSV 解析须正确处理 BOM、字段内逗号与转义双引号。"""
    target = tmp_path / "quoted.csv"
    target.write_text(
        '姓名,备注,年份\n张三,"含,逗号",2020\n李四,"引号""转义""",2021\n',
        encoding="utf-8-sig",
    )
    data = artifact_preview.preview(target)
    assert data["capability"] == "table"
    assert data["headers"] == ["姓名", "备注", "年份"]
    assert data["rows"] == [
        ["张三", "含,逗号", "2020"],
        ["李四", '引号"转义"', "2021"],
    ]
    assert not data["truncated"]


def test_csv_preview_supports_gb18030(tmp_path: Path) -> None:
    target = tmp_path / "gbk.csv"
    target.write_bytes("标题,内容\n校史,广东省电子商务技师学院\n".encode("gb18030"))
    data = artifact_preview.preview(target)
    assert data["capability"] == "table"
    assert data["headers"] == ["标题", "内容"]
    assert "广东省电子商务技师学院" in data["rows"][0][1]


def test_csv_preview_truncates_large_file(tmp_path: Path) -> None:
    target = tmp_path / "large.csv"
    lines = ["id,value"] + [f"{i},v{i}" for i in range(250)]
    target.write_text("\n".join(lines), encoding="utf-8")
    data = artifact_preview.preview(target)
    assert data["capability"] == "table"
    assert len(data["rows"]) == 199  # 上限 200 行，表头占一行
    assert data["truncated"]


def test_csv_preview_normalizes_ragged_rows(tmp_path: Path) -> None:
    target = tmp_path / "ragged.csv"
    target.write_text("A,B\n1,2,3\n4\n\n5,6\n", encoding="utf-8")
    data = artifact_preview.preview(target)
    assert data["headers"] == ["A", "B", "列 3"]
    assert data["rows"] == [["1", "2", "3"], ["4", "", ""], ["5", "6", ""]]


def test_html_preview_returns_raw_source_for_client_sandbox(tmp_path: Path) -> None:
    """HTML 原文完整返回，脚本留给客户端沙箱；服务端不解析、不执行。"""
    source = (
        "<html><head><script>document.title='client-only'</script></head>"
        "<body><h1>学校简介</h1><p>1976 年建校</p></body></html>"
    )
    target = tmp_path / "source.html"
    target.write_text(source, encoding="utf-8")
    data = artifact_preview.preview(target)
    assert data["capability"] == "html"
    assert data["content"] == source
    assert "<script>" in data["content"]
    assert "client-only" in data["content"]


def test_docx_preview_extracts_paragraphs(tmp_path: Path) -> None:
    target = tmp_path / "sample.docx"
    xml = (
        '<?xml version="1.0"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>第一段文字</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>第二段文字</w:t></w:r></w:p></w:body></w:document>'
    )
    with zipfile.ZipFile(target, "w") as zf:
        zf.writestr("word/document.xml", xml)
    data = artifact_preview.preview(target)
    assert data["capability"] == "text"
    assert "第一段文字" in data["content"]
    assert "第二段文字" in data["content"]


def test_xlsx_preview_extracts_table(tmp_path: Path) -> None:
    target = tmp_path / "sample.xlsx"
    shared = (
        '<?xml version="1.0"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<si><t>姓名</t></si><si><t>张三</t></si></sst>'
    )
    sheet = (
        '<?xml version="1.0"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>1</v></c></row></sheetData></worksheet>'
    )
    with zipfile.ZipFile(target, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    data = artifact_preview.preview(target)
    assert data["capability"] == "table"
    assert data["headers"] == ["姓名"]
    assert data["rows"] == [["张三"]]


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_detail_exposes_file_name_and_preview_endpoint(client: TestClient) -> None:
    """详情只给文件名；文本类相关件走真实内容预览，不可预览格式明确拒绝。"""
    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    source = get_settings().research_root / "时代背景研究" / "export" / "素材岛重要性矩阵_全库.csv"
    if not source.is_file():
        return
    slug = "校史素材归类与重要性分析"

    async def seed() -> int:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            aid = await repo.upsert_artifact(
                report_slug=slug, kind="csv", title="__pytest__ 文档名",
                path=str(source), visibility="authenticated",
                version_id=None, sort_order=9998,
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
        detail = client.get(f"/api/v1/reports/{slug}", headers=headers)
        assert detail.status_code == 200
        raw = detail.text
        assert str(get_settings().archive_root) not in raw, "详情泄露本地路径"
        item = next(
            a for a in detail.json()["data"]["artifacts"] if a["id"] == aid
        )
        assert item["file_name"] == source.name
        assert item["capability"] == "table"
        assert item["preview_url"].endswith(f"/artifacts/{aid}/preview")

        preview = client.get(item["preview_url"], headers=headers)
        assert preview.status_code == 200
        data = preview.json()["data"]
        assert data["capability"] == "table"
        assert data["file_name"] == source.name
        assert data["headers"]
        assert data["rows"]

        client.cookies.clear()
        assert client.get(item["preview_url"]).status_code == 404
    finally:
        asyncio.run(cleanup(aid))


def test_html_preview_endpoint_returns_raw_source(client: TestClient) -> None:
    """HTML 相关件预览返回完整原文（含脚本），由客户端沙箱而非服务端执行。"""
    from app.database import get_knowledge_sessionmaker
    from app.repositories.knowledge import KnowledgeRepository

    source = get_settings().archive_root / ".workbuddy/web_sources/__pytest_sandbox.html"
    source.write_text(
        "<html><body><script>window.__pytest = true</script><p>沙箱测试</p></body></html>",
        encoding="utf-8",
    )
    slug = "校史素材归类与重要性分析"

    async def seed() -> int:
        async with get_knowledge_sessionmaker()() as session:
            repo = KnowledgeRepository(session)
            aid = await repo.upsert_artifact(
                report_slug=slug, kind="source", title="__pytest__ HTML 沙箱",
                path=str(source), visibility="authenticated",
                version_id=None, sort_order=9997,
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
        detail = client.get(f"/api/v1/reports/{slug}", headers=headers)
        item = next(
            a for a in detail.json()["data"]["artifacts"] if a["id"] == aid
        )
        assert item["capability"] == "html"
        assert item["preview_url"]
        response = client.get(item["preview_url"], headers=headers)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["capability"] == "html"
        assert "<script>window.__pytest = true</script>" in data["content"]
        assert "沙箱测试" in data["content"]
    finally:
        asyncio.run(cleanup(aid))
        source.unlink(missing_ok=True)
