"""复核工作台与导出端点（editor 及以上）。"""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_editor
from ...ratelimit import limiter
from ...repositories.knowledge import KnowledgeRepository
from ...schemas import DecisionRequest

router = APIRouter()


class BatchDecisionRequest(BaseModel):
    item_ids: list[str] = Field(default_factory=list, max_length=5000)
    decision: str = "rejected"
    # 规则模式：不传 item_ids 时按筛选条件批量处理待复核项
    item_type: str = ""
    reason: str = ""
    min_confidence: float | None = None
    max_confidence: float | None = None
    limit: int = 500


@router.post("/review/batch")
@limiter.limit("10/minute")
async def batch_review(
    request: Request,
    payload: BatchDecisionRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_editor),
) -> dict:
    """批量裁决待复核项；已决项跳过，不阻断整批。"""
    if payload.decision not in ("accepted", "rejected"):
        raise HTTPException(status_code=400, detail="decision 必须是 accepted 或 rejected")
    repository = KnowledgeRepository(session)
    if payload.item_ids:
        targets = payload.item_ids[:5000]
    else:
        targets = [
            item["item_id"]
            for item in await repository.review_items(
                limit=min(max(payload.limit, 1), 5000),
                item_type=payload.item_type,
                reason=payload.reason,
                min_confidence=payload.min_confidence,
                max_confidence=payload.max_confidence,
            )
        ]
    accepted, skipped = 0, 0
    for item_id in targets:
        try:
            item = await repository.decide_review(
                item_id, payload.decision, user.user_id
            )
        except ValueError:
            item = None
        if item is None:
            skipped += 1
        else:
            accepted += 1
    await write_audit(
        session, user_id=user.user_id, action="review", target="batch",
        detail={
            "decision": payload.decision, "accepted": accepted,
            "skipped": skipped, "mode": "ids" if payload.item_ids else "rule",
        },
    )
    await session.commit()
    return {
        "code": 0, "message": "ok",
        "data": {"accepted": accepted, "skipped": skipped},
    }


@router.get("/review")
@limiter.limit("60/minute")
async def review_queue(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    item_type: str = "",
    reason: str = "",
    min_confidence: float | None = None,
    max_confidence: float | None = None,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_editor),
) -> dict:
    repository = KnowledgeRepository(session)
    items = await repository.review_items(
        limit=min(max(limit, 1), 500), offset=max(offset, 0),
        item_type=item_type, reason=reason,
        min_confidence=min_confidence, max_confidence=max_confidence,
    )
    total = await repository.review_count(
        item_type=item_type, reason=reason,
        min_confidence=min_confidence, max_confidence=max_confidence,
    )
    return {
        "code": 0, "message": "ok",
        "data": {"items": items, "count": len(items), "total": total, "offset": offset},
    }


@router.post("/review/{item_id}/decision")
@limiter.limit("30/minute")
async def review_decision(
    request: Request,
    item_id: str,
    payload: DecisionRequest,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_editor),
) -> dict:
    repository = KnowledgeRepository(session)
    try:
        item = await repository.decide_review(
            item_id,
            payload.decision,
            user.user_id,
            role=payload.role,
            role_tier=payload.role_tier,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="复核项不存在")
    await write_audit(
        session,
        user_id=user.user_id,
        action="review",
        target=item_id,
        detail={
            "decision": payload.decision,
            "role": payload.role,
            "item_type": item.get("item_type"),
        },
    )
    await session.commit()
    return {"code": 0, "message": "ok", "data": item}


@router.get("/export")
@limiter.limit("20/minute")
async def export_data(
    request: Request,
    kind: str = "events",
    format: str = "csv",
    limit: int = 1000,
    confirm: bool = False,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_editor),
) -> Response:
    if not confirm:
        raise HTTPException(status_code=400, detail="批量导出需显式确认：confirm=true")
    allowed_kinds = {"events", "review", "participants", "relations"}
    if kind not in allowed_kinds or format not in ("csv", "jsonl"):
        raise HTTPException(status_code=400, detail="导出类型或格式不支持")
    rows = await KnowledgeRepository(session).export_rows(
        kind=kind, limit=min(max(limit, 1), 5000)
    )
    await write_audit(
        session, user_id=user.user_id, action="export", target=kind,
        detail={"format": format, "rows": len(rows)},
    )
    await session.commit()
    if format == "jsonl":
        content = "\n".join(
            json.dumps(row, ensure_ascii=False, default=str) for row in rows
        )
        return Response(content, media_type="application/x-ndjson; charset=utf-8")
    buffer = io.StringIO()
    fieldnames = list(rows[0].keys()) if rows else ["event_id"]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in fieldnames})
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="jingwei_{kind}.csv"'},
    )
