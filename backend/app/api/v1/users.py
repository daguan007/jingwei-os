"""用户管理端点（admin）：列表、创建、修改、重置密码与强制下线。

安全约束：
- 仅 admin 可访问；所有写操作写审计，密码明文绝不落审计与日志。
- 不允许物理删除，只提供停用；至少保留一名启用的管理员。
- 不可停用或降级当前登录的 admin 自身，避免自锁。
- 不可对当前登录账号重置密码或强制下线，避免管理员把自己踢下线。
- token_version（会话代次）随重置密码/强制下线递增，用于列表体现会话失效。
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ...audit import write_audit
from ...database import get_knowledge_session
from ...deps import CurrentUser, require_admin
from ...security import hash_password
from ...ratelimit import limiter

router = APIRouter()

ROLES = ("viewer", "editor", "admin")
ROLE_ORDER = {"viewer": 0, "editor": 1, "admin": 2}
# 列表排序权重：admin 优先、editor 次之、viewer 末位（避免字典序 DESC 把 admin 排最后）
ROLE_SORT = {"admin": 0, "editor": 1, "viewer": 2}
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
PASSWORD_MIN = 8

# 列表/单条查询统一列集合（含 token_version，供前端体现会话代次）
_USER_COLUMNS = (
    "user_id, username, display_name, role, disabled, created_at, "
    "updated_at, updated_by, token_version, feedback_submit_only"
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(default="", max_length=64)
    role: Literal["viewer", "editor", "admin"] = "viewer"
    feedback_submit_only: bool = False


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    role: Literal["viewer", "editor", "admin"] | None = None
    disabled: bool | None = None
    feedback_submit_only: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _validate_username(username: str) -> None:
    if not USERNAME_RE.fullmatch(username):
        raise HTTPException(
            status_code=400,
            detail="用户名须为 3—64 位字母、数字、点、下划线或连字符",
        )


def _validate_password(password: str) -> None:
    if len(password) < PASSWORD_MIN:
        raise HTTPException(status_code=400, detail=f"密码至少 {PASSWORD_MIN} 位")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(status_code=400, detail="密码须同时包含字母和数字")


async def _ensure_schema(session: AsyncSession) -> None:
    """正式库若尚未执行 0016/0017，读路径自动补齐列（服务不中断）。

    注意：这是一处兜底，仅覆盖用户管理端点。迁移 0016/0017 已改为幂等，
    即便此处先补列，后续 alembic upgrade head 也不会因重复列失败。
    """
    result = await session.execute(text("PRAGMA table_info(users)"))
    columns = {row[1] for row in result.fetchall()}
    additions = {
        "display_name": "ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''",
        "updated_at": "ALTER TABLE users ADD COLUMN updated_at TEXT",
        "updated_by": "ALTER TABLE users ADD COLUMN updated_by TEXT",
        "token_version": "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0",
        "feedback_submit_only": "ALTER TABLE users ADD COLUMN feedback_submit_only INTEGER NOT NULL DEFAULT 0",
    }
    altered = False
    for column, ddl in additions.items():
        if column not in columns:
            await session.execute(text(ddl))
            altered = True
    if altered:
        await session.commit()


async def _fetch_user(session: AsyncSession, user_id: str):
    result = await session.execute(
        text(f"SELECT {_USER_COLUMNS} FROM users WHERE user_id = :uid"),
        {"uid": user_id},
    )
    return result.mappings().first()


def _public(row) -> dict:
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"] or "",
        "role": row["role"],
        "disabled": bool(row["disabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "updated_by": row["updated_by"],
        "token_version": int(row["token_version"] or 0),
        "feedback_submit_only": bool(row["feedback_submit_only"] or 0),
    }


async def _last_admin_count(session: AsyncSession) -> int:
    result = await session.execute(
        text("SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0")
    )
    return int(result.scalar() or 0)


@router.get("/admin/users/roles")
async def list_roles(
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    return {
        "code": 0, "message": "ok",
        "data": {
            "items": [
                {"role": role, "label": label, "level": ROLE_ORDER[role]}
                for role, label in (
                    ("viewer", "只读"), ("editor", "复核编辑"), ("admin", "管理员")
                )
            ]
        },
    }


@router.get("/admin/users")
async def list_users(
    role: str | None = None,
    disabled: bool | None = None,
    session: AsyncSession = Depends(get_knowledge_session),
    _user: CurrentUser = Depends(require_admin),
) -> dict:
    await _ensure_schema(session)
    sql = f"SELECT {_USER_COLUMNS} FROM users WHERE 1=1"
    params: dict = {}
    if role in ROLES:
        sql += " AND role = :role"
        params["role"] = role
    if disabled is not None:
        sql += " AND disabled = :disabled"
        params["disabled"] = 1 if disabled else 0
    # 显式按角色权重排序，admin 永远排在最前
    sql += (
        " ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'editor' THEN 1 "
        "ELSE 2 END, username"
    )
    rows = (await session.execute(text(sql), params)).mappings().all()
    return {"code": 0, "message": "ok", "data": {"items": [_public(r) for r in rows]}}


@router.post("/admin/users")
@limiter.limit("20/minute")
async def create_user(
    request: Request,
    payload: UserCreate,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    await _ensure_schema(session)
    _validate_username(payload.username)
    _validate_password(payload.password)
    exists = await session.execute(
        text("SELECT 1 FROM users WHERE username = :name"), {"name": payload.username}
    )
    if exists.first():
        raise HTTPException(status_code=400, detail="用户名已存在")

    now = _now()
    user_id = uuid.uuid4().hex
    await session.execute(
        text(
            "INSERT INTO users (user_id, username, password_hash, role, disabled, "
            "created_at, display_name, updated_at, updated_by, token_version, "
            "feedback_submit_only) "
            "VALUES (:uid, :name, :hash, :role, 0, :now, :display, :now, :by, 0, :public)"
        ),
        {
            "uid": user_id, "name": payload.username,
            "hash": hash_password(payload.password), "role": payload.role,
            "now": now, "display": payload.display_name.strip(),
            "by": user.user_id or "admin", "public": int(payload.feedback_submit_only),
        },
    )
    await session.commit()
    await write_audit(
        session, user_id=user.user_id, action="user_create", target=user_id,
        detail={"username": payload.username, "role": payload.role},
    )
    row = await _fetch_user(session, user_id)
    return {"code": 0, "message": "ok", "data": _public(row)}


@router.patch("/admin/users/{user_id}")
@limiter.limit("20/minute")
async def update_user(
    request: Request,
    user_id: str,
    payload: UserUpdate,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    await _ensure_schema(session)
    row = await _fetch_user(session, user_id)
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")

    next_role = payload.role or row["role"]
    next_disabled = row["disabled"] if payload.disabled is None else int(payload.disabled)
    is_self = user_id == user.user_id

    if is_self and (next_role != "admin" or next_disabled):
        raise HTTPException(status_code=400, detail="不能降级或停用当前登录的管理员")
    if row["role"] == "admin" and (next_role != "admin" or next_disabled):
        if await _last_admin_count(session) <= 1:
            raise HTTPException(status_code=400, detail="至少保留一名启用的管理员")

    changes: dict = {}
    if payload.display_name is not None:
        changes["display_name"] = payload.display_name.strip()
    if payload.role is not None and payload.role != row["role"]:
        changes["role"] = payload.role
    if payload.disabled is not None and next_disabled != row["disabled"]:
        changes["disabled"] = next_disabled
    if payload.feedback_submit_only is not None:
        changes["feedback_submit_only"] = int(payload.feedback_submit_only)
    if changes:
        sets = ", ".join(f"{key} = :{key}" for key in changes)
        changes.update({
            "uid": user_id, "now": _now(), "by": user.user_id or "admin"
        })
        await session.execute(
            text(
                f"UPDATE users SET {sets}, updated_at = :now, updated_by = :by "
                "WHERE user_id = :uid"
            ),
            changes,
        )
        await session.commit()
        await write_audit(
            session, user_id=user.user_id, action="user_update", target=user_id,
            detail={"changes": {k: v for k, v in changes.items()
                                if k not in ("uid", "now", "by")}},
        )
    updated = await _fetch_user(session, user_id)
    return {"code": 0, "message": "ok", "data": _public(updated)}


@router.post("/admin/users/{user_id}/reset-password")
@limiter.limit("20/minute")
async def reset_password(
    request: Request,
    user_id: str,
    payload: PasswordReset,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    await _ensure_schema(session)
    row = await _fetch_user(session, user_id)
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user_id == user.user_id:
        raise HTTPException(status_code=400, detail="不能重置当前登录账号的密码，请另用管理员账号操作")
    _validate_password(payload.password)
    now = _now()
    # 递增令牌版本，使该用户全部现有会话失效（鉴权时校验 ver）
    await session.execute(
        text(
            "UPDATE users SET password_hash = :hash, updated_at = :now, "
            "updated_by = :by, token_version = token_version + 1 "
            "WHERE user_id = :uid"
        ),
        {
            "hash": hash_password(payload.password), "now": now,
            "by": user.user_id or "admin", "uid": user_id,
        },
    )
    await session.commit()
    await write_audit(
        session, user_id=user.user_id, action="user_reset_password",
        target=user_id, detail={"username": row["username"]},
    )
    updated = await _fetch_user(session, user_id)
    return {"code": 0, "message": "ok", "data": _public(updated)}


@router.post("/admin/users/{user_id}/revoke")
@limiter.limit("20/minute")
async def revoke_user(
    request: Request,
    user_id: str,
    session: AsyncSession = Depends(get_knowledge_session),
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """强制下线：递增令牌版本，使该用户全部现有会话立即失效。"""
    await _ensure_schema(session)
    row = await _fetch_user(session, user_id)
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user_id == user.user_id:
        raise HTTPException(status_code=400, detail="不能强制下线当前登录账号，请另用管理员账号操作")
    await session.execute(
        text(
            "UPDATE users SET token_version = token_version + 1, "
            "updated_at = :now, updated_by = :by WHERE user_id = :uid"
        ),
        {"now": _now(), "by": user.user_id or "admin", "uid": user_id},
    )
    await session.commit()
    await write_audit(
        session, user_id=user.user_id, action="user_revoke", target=user_id,
        detail={"username": row["username"]},
    )
    updated = await _fetch_user(session, user_id)
    return {"code": 0, "message": "ok", "data": _public(updated)}
