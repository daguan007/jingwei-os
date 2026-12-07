"""史料反馈：提交、个人撤回、管理员处理与附件鉴权。"""
from __future__ import annotations

import sqlite3
import uuid

from app.config import get_settings
from app.security import create_access_token


def _setup_viewer(client) -> dict:
    settings = get_settings()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": settings.initial_admin_password},
    )
    assert login.status_code == 200
    viewer_id = uuid.uuid4().hex
    conn = sqlite3.connect(str(settings.knowledge_db_path))
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(user_id, username, password_hash, role, disabled, created_at) "
        "VALUES (?, ?, ?, 'viewer', 0, datetime('now'))",
        (viewer_id, "feedback_viewer", "x"),
    )
    conn.commit()
    conn.close()
    token = create_access_token(
        subject=viewer_id, role="viewer", username="feedback_viewer"
    )[0]
    return {"Authorization": f"Bearer {token}"}


def test_feedback_flow_with_withdraw_and_admin(client) -> None:
    viewer_headers = _setup_viewer(client)
    data = {
        "target_type": "article", "target_id": "12",
        "target_theme": "校务公告", "target_title": "测试材料",
        "category": "correction", "summary": "日期疑似有误",
        "detail": "原文落款为 2010 年，索引写成 2011 年",
        "proposed_value": "2010", "evidence_quote": "二〇一〇年",
        "urls": "https://example.org/source",
    }
    response = client.post(
        "/api/v1/feedback/submissions", headers=viewer_headers, data=data,
        files=[("files", ("note.txt", b"evidence", "text/plain"))],
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["data"]["submission_id"]

    mine = client.get("/api/v1/feedback/mine", headers=viewer_headers).json()["data"]
    assert mine["total"] >= 1
    detail = client.get(
        f"/api/v1/feedback/mine/{submission_id}", headers=viewer_headers
    ).json()["data"]
    assert len(detail["attachments"]) == 2
    upload = next(item for item in detail["attachments"] if item["kind"] == "upload")

    attachment = client.get(
        f"/api/v1/feedback/attachments/{upload['attachment_id']}",
        headers=viewer_headers,
    )
    assert attachment.status_code == 200

    admin_login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": get_settings().initial_admin_password},
    )
    assert admin_login.status_code == 200
    admin = client.get(
        f"/api/v1/admin/feedback/{submission_id}"
    ).json()["data"]
    assert admin["summary"] == "日期疑似有误"

    decision = client.patch(
        f"/api/v1/admin/feedback/{submission_id}",
        json={"status": "reviewing", "note": "已受理"},
    )
    assert decision.status_code == 200
    assert client.post(
        f"/api/v1/admin/feedback/{submission_id}/to-review"
    ).status_code == 200

    withdrawn = client.post(
        f"/api/v1/feedback/mine/{submission_id}/withdraw", headers=viewer_headers
    )
    assert withdrawn.status_code == 200
    final = client.get(
        f"/api/v1/feedback/mine/{submission_id}", headers=viewer_headers
    ).json()["data"]
    assert final["status"] == "withdrawn"
    assert final["withdrawn_at"]


def _setup_submit_only(client) -> dict:
    settings = get_settings()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": settings.initial_admin_password},
    )
    assert login.status_code == 200
    user_id = uuid.uuid4().hex
    conn = sqlite3.connect(str(settings.knowledge_db_path))
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(user_id, username, password_hash, role, disabled, created_at, feedback_submit_only) "
        "VALUES (?, ?, ?, 'viewer', 0, datetime('now'), 1)",
        (user_id, "feedback_public", "x"),
    )
    conn.commit()
    conn.close()
    token = create_access_token(
        subject=user_id, role="viewer", username="feedback_public"
    )[0]
    return {"Authorization": f"Bearer {token}"}


def test_anonymous_cannot_submit_feedback(client) -> None:
    response = client.post(
        "/api/v1/feedback/submissions",
        data={
            "target_type": "article", "target_id": "1",
            "category": "correction", "summary": "匿名测试",
        },
    )
    assert response.status_code == 401


def test_submit_only_account_cannot_read_history(client) -> None:
    headers = _setup_submit_only(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    assert me["feedback_submit_only"] is True

    submitted = client.post(
        "/api/v1/feedback/submissions", headers=headers,
        data={
            "target_type": "article", "target_id": "7",
            "category": "correction", "summary": "公共账号测试",
        },
    )
    assert submitted.status_code == 200
    submission_id = submitted.json()["data"]["submission_id"]

    assert client.get("/api/v1/feedback/mine", headers=headers).status_code == 403
    assert client.get(
        f"/api/v1/feedback/mine/{submission_id}", headers=headers
    ).status_code == 403
    assert client.post(
        f"/api/v1/feedback/mine/{submission_id}/withdraw", headers=headers
    ).status_code == 403

    admin_list = client.get("/api/v1/admin/feedback").json()["data"]["items"]
    assert any(item["submission_id"] == submission_id for item in admin_list)
