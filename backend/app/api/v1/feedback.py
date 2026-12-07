"""史料校正与补充反馈：提交、个人查看与管理员处理。"""
from __future__ import annotations

import csv
import hashlib
import json
import io
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...config import get_settings
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin, require_viewer
from ...ratelimit import limiter
from ...repositories.knowledge import KnowledgeRepository

router = APIRouter()

PUBLIC_SUBMIT_LIMIT = 3
PUBLIC_SUBMIT_WINDOW = 60
_public_submit_times: dict[str, deque[float]] = {}


def _require_authenticated(user: CurrentUser) -> None:
    if user.role == "anonymous" or not user.user_id:
        raise HTTPException(status_code=401, detail="请先登录后再提交反馈")


def _deny_submit_only_history(user: CurrentUser) -> None:
    _require_authenticated(user)
    if user.feedback_submit_only:
        raise HTTPException(status_code=403, detail="公共账号不可查看已提交的反馈记录")


def _check_public_rate_limit(user: CurrentUser) -> None:
    if not user.feedback_submit_only:
        return
    now = time.monotonic()
    key = user.user_id or user.username
    times = _public_submit_times.setdefault(key, deque())
    while times and now - times[0] > PUBLIC_SUBMIT_WINDOW:
        times.popleft()
    if len(times) >= PUBLIC_SUBMIT_LIMIT:
        raise HTTPException(status_code=429, detail="提交过于频繁，请稍后再试")
    times.append(now)

TARGET_TYPES = {"article", "event", "report", "person"}
CATEGORIES = {"correction", "supplement", "source"}
STATUSES = {"submitted", "reviewing", "accepted", "rejected", "needs_info", "withdrawn"}
REVIEWABLE = {"submitted", "reviewing", "needs_info"}
ALLOWED_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp",
    ".pdf", ".doc", ".docx", ".txt", ".md",
}
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 10
MAX_URLS = 10


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _feedback_dir() -> Path:
    settings = get_settings()
    directory = Path(settings.knowledge_db).parent / "feedback" / "files"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _validate_url(url: str) -> str:
    value = url.strip()
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="补充网址必须使用 http/https")
    return value


@router.post("/feedback/submissions")
@limiter.limit("10/minute")
async def submit_feedback(
    request: Request,
    target_type: str = Form(...),
    target_id: str = Form(...),
    target_theme: str = Form(""),
    target_title: str = Form(""),
    target_url: str = Form(""),
    category: str = Form(...),
    summary: str = Form(...),
    detail: str = Form(""),
    proposed_value: str = Form(""),
    evidence_quote: str = Form(""),
    urls: Annotated[list[str], Form()] = [],
    files: Annotated[list[UploadFile], File()] = [],
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    _require_authenticated(user)
    _check_public_rate_limit(user)
    if target_type not in TARGET_TYPES or category not in CATEGORIES:
        raise HTTPException(status_code=400, detail="目标类型或反馈类别无效")
    summary = summary.strip()
    if not summary or len(summary) > 300:
        raise HTTPException(status_code=400, detail="摘要须为 1—300 字")
    if len(detail) > 10000:
        raise HTTPException(status_code=400, detail="说明过长")
    if len(files) > MAX_FILES or len(urls) > MAX_URLS:
        raise HTTPException(status_code=400, detail="附件或网址数量超限")

    submission_id = uuid.uuid4().hex
    now = _now()
    item = {
        "submission_id": submission_id,
        "user_id": user.user_id or "",
        "username": user.username,
        "created_at": now, "updated_at": now,
        "target_type": target_type, "target_id": target_id,
        "target_theme": target_theme, "target_title": target_title,
        "target_url": target_url, "category": category,
        "summary": summary, "detail": detail,
        "proposed_value": proposed_value, "evidence_quote": evidence_quote,
        "handler_note": "",
    }
    attachments: list[dict] = []
    directory = _feedback_dir() / submission_id
    directory.mkdir(parents=True, exist_ok=False)
    try:
        for upload in files:
            name = Path(upload.filename or "").name
            if Path(name).suffix.lower() not in ALLOWED_EXT:
                raise HTTPException(status_code=400, detail=f"不支持的文件类型：{name}")
            content = await upload.read()
            if len(content) > MAX_FILE_BYTES:
                raise HTTPException(status_code=400, detail=f"文件超过 20MB：{name}")
            stored = f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
            target = directory / stored
            target.write_bytes(content)
            attachments.append({
                "attachment_id": uuid.uuid4().hex,
                "submission_id": submission_id, "kind": "upload",
                "original_name": name, "stored_name": stored,
                "content_type": upload.content_type or "application/octet-stream",
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "url": "", "created_at": now,
            })
        for raw_url in urls:
            attachments.append({
                "attachment_id": uuid.uuid4().hex,
                "submission_id": submission_id, "kind": "url",
                "original_name": "", "stored_name": "",
                "content_type": "", "size": 0, "sha256": "",
                "url": _validate_url(raw_url), "created_at": now,
            })
    except Exception:
        for child in directory.iterdir():
            child.unlink()
        directory.rmdir()
        raise

    repository = KnowledgeRepository(session)
    await repository.create_feedback(item, attachments)
    await write_audit(
        session, user_id=user.user_id, action="feedback", target="submit",
        detail={"submission_id": submission_id, "target_type": target_type,
                "target_id": target_id, "attachments": len(attachments)},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {
        "submission_id": submission_id, "status": "submitted",
        "attachments": len(attachments),
    }}


@router.get("/feedback/mine")
async def list_my_feedback(
    status: str = "", target_type: str = "", category: str = "",
    limit: int = 50, offset: int = 0,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    _deny_submit_only_history(user)
    repository = KnowledgeRepository(session)
    items, total = await repository.list_feedback(
        user_id=user.user_id or "", status=status, target_type=target_type,
        category=category, limit=min(max(limit, 1), 200), offset=max(offset, 0),
    )
    return {"code": 0, "message": "ok", "data": {
        "items": items, "total": total,
    }}


@router.get("/feedback/mine/{submission_id}")
async def get_my_feedback(
    submission_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    _deny_submit_only_history(user)
    repository = KnowledgeRepository(session)
    item = await repository.get_feedback(submission_id)
    if not item or item["user_id"] != (user.user_id or ""):
        raise HTTPException(status_code=404, detail="反馈不存在")
    attachments = await repository.get_feedback_attachments(submission_id)
    return {"code": 0, "message": "ok", "data": {
        **item, "attachments": attachments,
    }}


@router.post("/feedback/mine/{submission_id}/withdraw")
@limiter.limit("20/minute")
async def withdraw_my_feedback(
    request: Request, submission_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> dict:
    _deny_submit_only_history(user)
    repository = KnowledgeRepository(session)
    changed = await repository.withdraw_feedback(submission_id, user.user_id or "")
    if not changed:
        raise HTTPException(status_code=409, detail="该反馈不可撤回")
    await write_audit(
        session, user_id=user.user_id, action="feedback", target="withdraw",
        detail={"submission_id": submission_id},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": 1}}


@router.get("/feedback/attachments/{attachment_id}")
async def download_feedback_attachment(
    attachment_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_viewer),
) -> FileResponse:
    _deny_submit_only_history(user)
    repository = KnowledgeRepository(session)
    attachment = await repository.get_feedback_attachment(attachment_id)
    if not attachment or attachment["kind"] != "upload":
        raise HTTPException(status_code=404, detail="附件不存在")
    submission = await repository.get_feedback(attachment["submission_id"])
    if not submission:
        raise HTTPException(status_code=404, detail="反馈不存在")
    if user.role != "admin" and submission["user_id"] != (user.user_id or ""):
        raise HTTPException(status_code=403, detail="无权访问该附件")
    path = _feedback_dir() / submission["submission_id"] / attachment["stored_name"]
    if not path.is_file():
        raise HTTPException(status_code=404, detail="附件文件不存在")
    return FileResponse(path, filename=attachment["original_name"])


class FeedbackDecision(BaseModel):
    status: str
    note: str = ""


@router.get("/admin/feedback")
async def admin_list_feedback(
    status: str = "", target_type: str = "", category: str = "",
    user_id: str = "", limit: int = 50, offset: int = 0,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    items, total = await repository.list_feedback(
        user_id=user_id, status=status, target_type=target_type,
        category=category, limit=min(max(limit, 1), 200), offset=max(offset, 0),
    )
    return {"code": 0, "message": "ok", "data": {
        "items": items, "total": total,
    }}


@router.get("/admin/feedback/export")
async def export_feedback(
    status: str = "", target_type: str = "", category: str = "",
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> StreamingResponse:
    repository = KnowledgeRepository(session)
    items, _ = await repository.list_feedback(
        status=status, target_type=target_type, category=category,
        limit=200, offset=0,
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "submission_id", "username", "created_at", "target_type", "target_id",
        "category", "summary", "detail", "status", "handler_note",
    ])
    for item in items:
        writer.writerow([
            item["submission_id"], item["username"], item["created_at"],
            item["target_type"], item["target_id"], item["category"],
            item["summary"], item["detail"], item["status"], item["handler_note"],
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="feedback.csv"'},
    )


@router.get("/admin/feedback/{submission_id}")
async def admin_get_feedback(
    submission_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    item = await repository.get_feedback(submission_id)
    if not item:
        raise HTTPException(status_code=404, detail="反馈不存在")
    attachments = await repository.get_feedback_attachments(submission_id)
    return {"code": 0, "message": "ok", "data": {
        **item, "attachments": attachments,
    }}


@router.patch("/admin/feedback/{submission_id}")
@limiter.limit("30/minute")
async def admin_update_feedback(
    request: Request, submission_id: str, payload: FeedbackDecision,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    if payload.status not in STATUSES:
        raise HTTPException(status_code=400, detail="不支持的状态")
    repository = KnowledgeRepository(session)
    if not await repository.update_feedback_status(
        submission_id=submission_id, status=payload.status,
        handler=user.username, note=payload.note,
    ):
        raise HTTPException(status_code=404, detail="反馈不存在")
    await write_audit(
        session, user_id=user.user_id, action="feedback", target="decision",
        detail={"submission_id": submission_id, "status": payload.status},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"changed": 1}}


@router.post("/admin/feedback/{submission_id}/to-review")
@limiter.limit("20/minute")
async def feedback_to_review(
    request: Request, submission_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    repository = KnowledgeRepository(session)
    item = await repository.get_feedback(submission_id)
    if not item:
        raise HTTPException(status_code=404, detail="反馈不存在")
    if item["status"] not in REVIEWABLE:
        raise HTTPException(status_code=409, detail="该状态不能转为复核项")
    review_id = uuid.uuid4().hex
    await session.execute(
        text(
            "INSERT INTO review_queue "
            "(item_id, item_type, ref_id, reason, confidence, evidence_quote, "
            "source_url, decision, payload) "
            "VALUES (:item_id, :item_type, :ref_id, :reason, :confidence, "
            ":evidence_quote, :source_url, 'pending', :payload)"
        ),
        {
            "item_id": review_id, "item_type": "feedback",
            "ref_id": submission_id, "reason": item["summary"][:200],
            "confidence": 0.9, "evidence_quote": item["evidence_quote"],
            "source_url": item["target_url"],
            "payload": json.dumps({
                "submission_id": submission_id, "detail": item["detail"],
                "proposed_value": item["proposed_value"],
            }, ensure_ascii=False),
        },
    )
    await repository.update_feedback_status(
        submission_id=submission_id, status="reviewing",
        handler=user.username, note="已转为复核项", review_item_id=review_id,
    )
    await write_audit(
        session, user_id=user.user_id, action="feedback", target="to_review",
        detail={"submission_id": submission_id, "review_item_id": review_id},
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": {"review_item_id": review_id}}
