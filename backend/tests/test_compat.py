"""browser 兼容端点契约测试：字段结构 + 与 browser 原始函数逐项对比。"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings


def _headers(client: TestClient) -> dict:
    password = get_settings().initial_admin_password
    if not password:
        pytest.skip("未配置 INITIAL_ADMIN_PASSWORD")
    response = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": password}
    )
    assert response.status_code == 200
    client.cookies.clear()  # 登录后 HttpOnly Cookie 会留在 TestClient 中，需清除以测试匿名场景
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _browser_module():
    root = Path(get_settings().archive_root)
    source = root / "browser" / "serve.py"
    spec = importlib.util.spec_from_file_location("browser_serve", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 装饰器需要模块已注册
    spec.loader.exec_module(module)
    return module, root


def test_themes_contract(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/themes", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"themes"}
    assert len(payload["themes"]) >= 5  # 新主题目录可被自动发现（默认禁用同步）
    for theme in payload["themes"]:
        assert {"slug", "name", "stats"} <= set(theme)
        assert {
            "total", "first", "last", "errors", "attachments",
            "crawl_finished", "manifest_failures",
        } <= set(theme["stats"])


def test_publishers_contract(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/publishers", headers=headers)
    assert response.status_code == 200
    assert set(response.json()) == {"publishers"}
    assert isinstance(response.json()["publishers"], list)


def test_search_contract(client: TestClient) -> None:
    headers = _headers(client)
    response = client.get("/api/search?q=校庆&size=5", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert {"items", "total", "pages", "has_more", "page", "size"} <= set(payload)
    assert payload["page"] == 1 and payload["size"] == 5
    if payload["items"]:
        item = payload["items"][0]
        assert {
            "id", "title", "publisher", "publish_time", "source_url",
            "error", "view_count", "excerpt", "theme", "theme_name",
        } <= set(item)


def test_search_validation(client: TestClient) -> None:
    headers = _headers(client)
    bad_year = client.get("/api/search?year_from=20", headers=headers)
    assert bad_year.status_code == 400
    assert bad_year.json() == {"error": "年份格式错误"}
    bad_theme = client.get("/api/search?theme=not_exist&scope=theme", headers=headers)
    assert bad_theme.status_code == 404


def test_detail_contract(client: TestClient) -> None:
    headers = _headers(client)
    search = client.get("/api/search?size=1", headers=headers).json()
    if not search["items"]:
        pytest.skip("无文档")
    item = search["items"][0]
    response = client.get(
        f"/api/article/{item['theme']}/{item['id']}", headers=headers
    )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"article"}
    assert "body_html" in payload["article"]
    assert isinstance(payload["article"]["attachments"], list)


def test_compat_public_by_default(client: TestClient) -> None:
    assert client.get("/api/themes").status_code == 200
    assert client.get("/api/search").status_code == 200


def test_file_endpoint_requires_auth_or_signature(client: TestClient) -> None:
    """默认禁止匿名抓取附件；登录用户或有效签名 URL 可访问。"""
    missing = client.get("/file/校园信息/definitely-missing-image.jpg")
    assert missing.status_code == 401, "匿名访问应被拒绝"
    headers = _headers(client)
    assert client.get(
        "/file/校园信息/definitely-missing-image.jpg", headers=headers
    ).status_code == 404


def test_rewritten_image_url_is_accessible(client: TestClient) -> None:
    headers = _headers(client)
    for theme in ("校园信息", "校务公告", "校园文化"):
        search = client.get(
            "/api/search",
            params={"q": "照片", "theme": theme, "scope": "theme", "size": 20},
            headers=headers,
        ).json()
        for item in search.get("items", []):
            detail = client.get(
                f"/api/article/{theme}/{item['id']}", headers=headers
            ).json().get("article")
            if not detail:
                continue
            for name in re.findall(
                r'(?:src|href)="(/file/[^"]+)"', detail.get("body_html") or ""
            ):
                response = client.get(name)  # 不带令牌，模拟浏览器 <img> 请求
                assert response.status_code == 200, name
                assert response.headers["content-type"].startswith("image/")
                return
    pytest.skip("未找到含本地图片的样本文档")


def test_matches_browser_outputs(client: TestClient) -> None:
    """逐个主题与 browser 原始函数比对，验证真实兼容而非仅结构相似。"""
    headers = _headers(client)
    module, root = _browser_module()
    browser_themes = module.discover_themes(root)

    api_payload = client.get("/api/themes", headers=headers).json()["themes"]
    assert [t["slug"] for t in api_payload] == [t.slug for t in browser_themes]
    for api_theme, browser_theme in zip(api_payload, browser_themes):
        assert api_theme["stats"]["total"] == module.theme_stats(browser_theme)["total"]

    selected = browser_themes[0]
    expected = module.search_rows(
        selected, "", "", "", "", False, False, "new", limit=5, offset=0
    )
    actual = client.get(
        f"/api/search?theme={selected.slug}&size=5", headers=headers
    ).json()
    assert [row["id"] for row in actual["items"]] == [row["id"] for row in expected]

    if expected:
        article_id = expected[0]["id"]
        browser_detail = module.article_detail(selected, article_id)
        api_detail = client.get(
            f"/api/article/{selected.slug}/{article_id}", headers=headers
        ).json()["article"]
        import re as _re

        normalized = _re.sub(r"\?(?:exp|sig)=[^&\"']+", "", api_detail["body_html"])
        normalized = _re.sub(r"&sig=[^\"']+", "", normalized)
        assert normalized == browser_detail["body_html"]
        assert [
            {**item, "local_url": (item["local_url"] or "").split("?")[0] or None}
            for item in api_detail["attachments"]
        ] == browser_detail["attachments"]
