"""单份材料可见性：角色判定、管理 API 与结构统计。"""
from __future__ import annotations

from types import SimpleNamespace

from app.services.visibility import can_see_record

def test_visibility_role_matrix() -> None:
    admin = SimpleNamespace(role="admin", user_id="a")
    viewer = SimpleNamespace(role="viewer", user_id="v")
    allowed = SimpleNamespace(role="viewer", user_id="v")
    anon = SimpleNamespace(role="anonymous", user_id=None)
    assert can_see_record({"visibility": "hidden"}, admin)
    assert not can_see_record({"visibility": "hidden"}, viewer)
    assert can_see_record({"visibility": "public"}, anon)
    assert not can_see_record({"visibility": "authenticated"}, anon)
    assert can_see_record({"visibility": "restricted", "allowed_users": ["v"]}, allowed)
    assert not can_see_record({"visibility": "restricted", "allowed_users": ["x"]}, viewer)


def test_admin_visibility_api_and_structure(client) -> None:
    from app.config import get_settings

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    headers = {}
    response = client.post(
        "/api/v1/admin/materials/visibility",
        headers=headers,
        json={
            "theme": "djgz", "article_id": 1, "visibility": "restricted",
            "note": "测试限制", "user_ids": ["test-user"],
        },
    )
    assert response.status_code == 200
    item = client.get(
        "/api/v1/admin/materials/visibility",
        headers=headers, params={"theme": "djgz", "article_id": 1},
    ).json()["data"]["item"]
    assert item["visibility"] == "restricted"
    assert item["allowed_users"] == ["test-user"]
    structure = client.get(
        "/api/v1/admin/materials/structure", headers=headers
    ).json()["data"]
    assert structure["total"] > 0
    assert "restricted" in structure["visibility_totals"]


def test_hidden_material_blocked_for_viewer(client) -> None:
    import sqlite3
    import uuid

    from app.config import get_settings
    from app.security import create_access_token

    settings = get_settings()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": settings.initial_admin_password},
    )
    assert login.status_code == 200
    admin_headers = {}
    themes = client.get("/api/themes", headers=admin_headers).json()["themes"]
    assert themes
    theme = themes[0]["slug"]
    sample = client.get(
        f"/api/search?theme={theme}&size=1", headers=admin_headers
    ).json()
    assert sample.get("items")
    article_id = int(sample["items"][0]["id"])
    assert client.post(
        "/api/v1/admin/materials/visibility", headers=admin_headers,
        json={"theme": theme, "article_id": article_id, "visibility": "hidden"},
    ).status_code == 200

    viewer_id = uuid.uuid4().hex
    conn = sqlite3.connect(str(settings.knowledge_db_path))
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(user_id, username, password_hash, role, disabled, created_at) "
        "VALUES (?, ?, ?, 'viewer', 0, datetime('now'))",
        (viewer_id, "visibility_viewer", "x"),
    )
    conn.commit()
    conn.close()
    token = create_access_token(
        subject=viewer_id, role="viewer", username="visibility_viewer"
    )[0]
    headers = {"Authorization": f"Bearer {token}"}
    detail = client.get(f"/api/article/{theme}/{article_id}", headers=headers)
    assert detail.status_code == 403
    assert "不可见" in detail.json()["error"]
    search = client.get(
        f"/api/search?theme={theme}&size=20", headers=headers
    ).json()
    assert all(item.get("id") != article_id for item in search.get("items", []))


def test_documents_pagination_and_apply_merge(client) -> None:
    from app.config import get_settings

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    headers = {}
    documents = client.get(
        "/api/v1/admin/materials/documents", headers=headers,
        params={"page": 1, "size": 3},
    ).json()["data"]
    assert documents["total"] > 0
    assert len(documents["items"]) <= 3
    key = documents["items"][0]
    theme, article_id = key["theme"], key["article_id"]

    assert client.post(
        "/api/v1/admin/materials/visibility", headers=headers,
        json={"theme": theme, "article_id": article_id, "visibility": "restricted",
              "user_ids": ["user-a"]},
    ).status_code == 200

    assert client.post(
        "/api/v1/admin/materials/visibility/apply", headers=headers,
        json={"keys": [{"theme": theme, "article_id": article_id}],
              "visibility": "hidden", "note": "批量备注"},
    ).status_code == 200
    item = client.get(
        "/api/v1/admin/materials/visibility", headers=headers,
        params={"theme": theme, "article_id": article_id},
    ).json()["data"]["item"]
    assert item["visibility"] == "hidden"
    assert item["allowed_users"] == ["user-a"]
    assert item["visibility_note"] == "批量备注"

    assert client.post(
        "/api/v1/admin/materials/visibility/apply", headers=headers,
        json={"keys": [{"theme": theme, "article_id": article_id}],
              "user_ids": ["user-b"], "overwrite_users": True},
    ).status_code == 200
    item = client.get(
        "/api/v1/admin/materials/visibility", headers=headers,
        params={"theme": theme, "article_id": article_id},
    ).json()["data"]["item"]
    assert item["allowed_users"] == ["user-b"]


def test_theme_hidden_overrides_document_visibility(client) -> None:
    import sqlite3
    import uuid

    from app.config import get_settings
    from app.security import create_access_token

    settings = get_settings()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": settings.initial_admin_password},
    )
    assert login.status_code == 200
    headers = {}
    doc = client.get(
        "/api/v1/admin/materials/documents", headers=headers,
        params={"page": 1, "size": 1},
    ).json()["data"]["items"][0]
    theme, article_id = doc["theme"], doc["article_id"]
    assert client.post(
        "/api/v1/admin/materials/visibility", headers=headers,
        json={"theme": theme, "article_id": article_id, "visibility": "public"},
    ).status_code == 200

    viewer_id = uuid.uuid4().hex
    conn = sqlite3.connect(str(settings.knowledge_db_path))
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(user_id, username, password_hash, role, disabled, created_at) "
        "VALUES (?, ?, ?, 'viewer', 0, datetime('now'))",
        (viewer_id, "theme_viewer", "x"),
    )
    conn.commit()
    conn.close()
    token = create_access_token(
        subject=viewer_id, role="viewer", username="theme_viewer"
    )[0]
    viewer_headers = {"Authorization": f"Bearer {token}"}
    assert client.get(
        f"/api/article/{theme}/{article_id}", headers=viewer_headers
    ).status_code == 200

    assert client.post(
        "/api/v1/admin/materials/theme-visibility", headers=headers,
        json={"theme": theme, "visible": False, "note": "整库暂不可见"},
    ).status_code == 200
    # 主题隐藏后必须拒绝访问；401/403 均表示不可见，具体码取决于会话代次校验时序。
    assert client.get(
        f"/api/article/{theme}/{article_id}", headers=viewer_headers
    ).status_code in (401, 403)
    search = client.get(
        f"/api/search?theme={theme}&size=20", headers=viewer_headers
    ).json()
    assert search.get("total") == 0

    assert client.post(
        "/api/v1/admin/materials/theme-visibility", headers=headers,
        json={"theme": theme, "visible": True},
    ).status_code == 200


def test_theme_apply_updates_all_materials(client) -> None:
    from app.config import get_settings

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert login.status_code == 200
    headers = {}
    themes = client.get("/api/themes", headers=headers).json()["themes"]
    theme = themes[0]["slug"]
    response = client.post(
        "/api/v1/admin/materials/visibility/theme-apply", headers=headers,
        json={"theme": theme, "visibility": "authenticated", "note": "全主题测试"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["changed"] > 0
    structure = client.get(
        "/api/v1/admin/materials/structure", headers=headers
    ).json()["data"]
    row = next(item for item in structure["themes"] if item["theme"] == theme)
    assert row["visibility"]["authenticated"] == row["total"]
    client.post(
        "/api/v1/admin/materials/visibility/theme-apply", headers=headers,
        json={"theme": theme, "visibility": "public"},
    )
