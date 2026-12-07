"""前端静态托管验证（vite build 产物由后端直接托管）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import SYSTEM_ROOT


def test_frontend_index_served(client: TestClient) -> None:
    index_file = SYSTEM_ROOT / "frontend" / "dist" / "index.html"
    if not index_file.is_file():
        return  # 前端尚未构建时跳过，不影响后端测试
    response = client.get("/")
    assert response.status_code == 200
    assert '<div id="root"></div>' in response.text
    assert "校史经纬" in response.text


def test_frontend_assets_mounted(client: TestClient) -> None:
    assets_dir = SYSTEM_ROOT / "frontend" / "dist" / "assets"
    if not assets_dir.is_dir():
        return
    js_files = [path.name for path in assets_dir.glob("*.js")]
    if not js_files:
        return
    response = client.get(f"/assets/{js_files[0]}")
    assert response.status_code == 200


def test_spa_deep_links_fall_back_to_index(client: TestClient) -> None:
    """直接访问 / 刷新 SPA 深链时须返回 index.html，而不是 404。"""
    index_file = SYSTEM_ROOT / "frontend" / "dist" / "index.html"
    if not index_file.is_file():
        return
    for path in ("/login", "/search", "/events", "/admin/features", "/admin/access", "/appearance"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert '<div id="root"></div>' in response.text, path


def test_api_404_is_not_masked_by_spa_fallback(client: TestClient) -> None:
    """接口路径仍返回 JSON 404，不能被 SPA 回退伪装成页面。"""
    assert client.get("/api/does-not-exist").status_code == 404
    assert client.get("/file/nope/missing.jpg").status_code == 401
    assert client.get("/api/v1/does-not-exist").status_code == 404
