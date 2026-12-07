"""用户管理端点测试：权限、CRUD、安全约束、会话失效与会话代次。

所有测试用户使用 uuid 后缀，保证可重复运行且不污染正式库。
审计查询使用配置解析出的测试库路径，避免硬编码绝对路径。
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.config import get_settings


def _headers(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _create(
    client: TestClient, headers: dict, prefix: str,
    role: str = "viewer", password: str = "Testpass123",
) -> tuple[str, str]:
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": name, "password": password,
            "display_name": "测试用户", "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["user_id"], name


def _login(client: TestClient, username: str, password: str = "Testpass123") -> str:
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["access_token"]


def _list_item(client: TestClient, headers: dict, user_id: str) -> dict:
    items = client.get("/api/v1/admin/users", headers=headers).json()["data"]["items"]
    return next(item for item in items if item["user_id"] == user_id)


def test_user_crud_and_roles(client: TestClient) -> None:
    headers = _headers(client)
    roles = client.get("/api/v1/admin/users/roles", headers=headers)
    assert roles.status_code == 200
    assert {item["role"] for item in roles.json()["data"]["items"]} == {
        "viewer", "editor", "admin"
    }

    user_id, name = _create(client, headers, "crud")
    target = _list_item(client, headers, user_id)
    assert target["username"] == name and target["role"] == "viewer"
    assert "password_hash" not in target
    assert target["token_version"] == 0

    updated = client.patch(
        f"/api/v1/admin/users/{user_id}",
        headers=headers,
        json={"role": "editor", "display_name": "复核员"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["role"] == "editor"
    assert updated.json()["data"]["display_name"] == "复核员"

    disabled = client.patch(
        f"/api/v1/admin/users/{user_id}", headers=headers, json={"disabled": True}
    )
    assert disabled.status_code == 200 and disabled.json()["data"]["disabled"] is True


def test_list_sorts_admin_first(client: TestClient) -> None:
    """admin 必须排在列表最前，而非字典序 DESC（viewer 反而靠前）。"""
    headers = _headers(client)
    _, viewer_name = _create(client, headers, "sortv", role="viewer")
    _, editor_name = _create(client, headers, "sorte", role="editor")
    items = client.get("/api/v1/admin/users", headers=headers).json()["data"]["items"]
    roles_order = [item["role"] for item in items if item["role"] in ("admin", "editor", "viewer")]
    # 所有 admin 出现在任意非 admin 之前
    last_admin = max((i for i, r in enumerate(roles_order) if r == "admin"), default=-1)
    first_other = min((i for i, r in enumerate(roles_order) if r != "admin"), default=len(roles_order))
    assert last_admin < first_other
    assert viewer_name in {item["username"] for item in items}
    assert editor_name in {item["username"] for item in items}


def test_non_admin_forbidden(client: TestClient) -> None:
    admin_headers = _headers(client)
    _, name = _create(client, admin_headers, "viewer")
    viewer_token = _login(client, name)
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    assert client.get("/api/v1/admin/users", headers=viewer_headers).status_code == 403
    response = client.post("/api/v1/admin/users", headers=viewer_headers, json={})
    assert response.status_code == 403


def test_duplicate_username_and_weak_password(client: TestClient) -> None:
    headers = _headers(client)
    _, name = _create(client, headers, "dupe")
    dupe = client.post(
        "/api/v1/admin/users", headers=headers,
        json={"username": name, "password": "Testpass123"},
    )
    assert dupe.status_code == 400
    weak = client.post(
        "/api/v1/admin/users", headers=headers,
        json={"username": f"weak_{uuid.uuid4().hex[:8]}", "password": "123"},
    )
    assert weak.status_code == 400


def test_last_admin_protection(client: TestClient) -> None:
    headers = _headers(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    row = next(
        item for item in client.get("/api/v1/admin/users", headers=headers).json()["data"]["items"]
        if item["username"] == me["username"]
    )
    response = client.patch(
        f"/api/v1/admin/users/{row['user_id']}", headers=headers,
        json={"role": "viewer", "disabled": True},
    )
    assert response.status_code == 400
    assert "管理员" in response.json()["detail"]


def test_me_returns_user_id(client: TestClient) -> None:
    """/auth/me 必须返回 user_id，前端据此识别当前账号并禁用自操作。"""
    headers = _headers(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    assert me["user_id"]
    assert me["username"] == "admin"


def test_reset_password_invalidates_sessions_and_bumps_version(client: TestClient) -> None:
    headers = _headers(client)
    user_id, name = _create(client, headers, "reset")
    token = _login(client, name)
    before = _list_item(client, headers, user_id)["token_version"]
    response = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=headers, json={"password": "Newpass456"},
    )
    assert response.status_code == 200
    # 返回值与列表均体现会话代次 +1
    assert response.json()["data"]["token_version"] == before + 1
    assert _list_item(client, headers, user_id)["token_version"] == before + 1
    stale = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert stale.status_code == 401
    assert _login(client, name, "Newpass456")


def test_audit_records_without_password(client: TestClient) -> None:
    """写操作必须留下审计记录，且不得包含密码明文。"""
    import sqlite3

    headers = _headers(client)
    user_id, name = _create(client, headers, "audit")
    db_path = get_settings().knowledge_db_path
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT action, target, detail FROM audit_logs "
        "WHERE action='user_create' AND target=? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()
    assert rows
    assert rows[0][0] == "user_create" and rows[0][1] == user_id
    assert name in rows[0][2]
    assert "Testpass123" not in rows[0][2]


def test_revoke_invalidates_sessions_and_bumps_version(client: TestClient) -> None:
    headers = _headers(client)
    user_id, name = _create(client, headers, "revoke")
    token = _login(client, name)
    before = _list_item(client, headers, user_id)["token_version"]
    response = client.post(f"/api/v1/admin/users/{user_id}/revoke", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["token_version"] == before + 1
    assert _list_item(client, headers, user_id)["token_version"] == before + 1
    stale = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert stale.status_code == 401


def test_self_revoke_and_reset_forbidden(client: TestClient) -> None:
    """不能对当前登录的 admin 自身强制下线或重置密码。"""
    headers = _headers(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    revoke = client.post(f"/api/v1/admin/users/{me['user_id']}/revoke", headers=headers)
    assert revoke.status_code == 400
    reset = client.post(
        f"/api/v1/admin/users/{me['user_id']}/reset-password",
        headers=headers, json={"password": "AnotherPass123"},
    )
    assert reset.status_code == 400
