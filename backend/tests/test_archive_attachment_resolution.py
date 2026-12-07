"""人工建档主题附件 path 字段的本地副本解析测试。"""
from __future__ import annotations

from urllib.parse import unquote

from app.repositories.archive import ArchiveRepository


def test_gdjys_budget_attachment_resolves_local_copy() -> None:
    repository = ArchiveRepository()
    theme = repository.find_theme("广东省职业技术教研室")
    assert theme is not None
    document = repository.get_article(theme, 86)
    assert document is not None
    attachment = document["attachments"][0]

    assert attachment["name"].endswith(".pdf")
    assert attachment["name"] == "2025年度广东省职业技术教研室部门决算.pdf"
    assert attachment["local_url"]
    assert "BUD_2025" in unquote(attachment["local_url"])
    assert repository.article_id_for_file(
        theme.slug, "BUD_2025_2025年度广东省职业技术教研室部门决算.pdf"
    ) == 86


def test_pdf_preview_endpoint(client) -> None:
    from app.config import get_settings

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    article = client.get(
        "/api/article/%E5%B9%BF%E4%B8%9C%E7%9C%81%E8%81%8C%E4%B8%9A%E6%8A%80%E6%9C%AF%E6%95%99%E7%A0%94%E5%AE%A4/86"
    ).json()["article"]
    attachment = next(
        item for item in article["attachments"] if item["name"].endswith(".pdf")
    )
    assert attachment["preview_url"]
    response = client.get(attachment["preview_url"])
    assert response.status_code == 200
    assert "pdf" in response.headers["content-type"]


def test_docx_to_html(tmp_path) -> None:
    import zipfile

    from app.api.compat import _docx_to_html

    doc_path = tmp_path / "sample.docx"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>测试段落</w:t></w:r></w:p></w:body></w:document>'
    )
    with zipfile.ZipFile(doc_path, "w") as archive:
        archive.writestr("word/document.xml", xml)
    rendered = _docx_to_html(doc_path)
    assert "测试段落" in rendered


def test_gdjys_budget_body_was_extracted() -> None:
    repository = ArchiveRepository()
    theme = repository.find_theme("广东省职业技术教研室")
    assert theme is not None
    document = repository.get_article(theme, 86)
    assert document is not None
    text = document.get("content_text") or ""
    assert "原站自动化访问受限" not in text
    assert len(text) > 1000


def test_gdjys_has_no_placeholder_bodies() -> None:
    repository = ArchiveRepository()
    theme = repository.find_theme("广东省职业技术教研室")
    assert theme is not None
    markers = (
        "原站自动化访问受限", "访问受限", "正文见素材库",
        "网络不给力", "百度安全验证", "请稍后重试",
    )
    for document in repository.iter_documents(theme):
        text = document.get("content_text") or ""
        assert not any(marker in text for marker in markers), document.get("title")


def test_gdjys_has_no_mojibake_bodies() -> None:
    repository = ArchiveRepository()
    theme = repository.find_theme("广东省职业技术教研室")
    assert theme is not None
    marks = ("æ", "å", "ç", "Ã", "â€", "Â")
    for document in repository.iter_documents(theme):
        text = document.get("content_text") or ""
        assert sum(text.count(mark) for mark in marks) < 8, document.get("title")


def test_gd_tech_catalog_has_web_fulltext() -> None:
    repository = ArchiveRepository()
    theme = repository.find_theme("广东技工教育文献")
    assert theme is not None
    document = repository.get_article(theme, 886)
    assert document is not None
    assert "【网页正文】" in document["content_text"]
    assert len(document["content_text"]) > 5000
    assert document["attachments"]

    for article_id, year in ((883, "2014"), (889, "2023")):
        item = repository.get_article(theme, article_id)
        assert item is not None
        assert "【网页正文】" in item["content_text"]
        assert year in item["content_text"]
