"""单份材料可见性：同步只读 + 统一判定。

可见性元数据放在可写衍生库 events.sqlite3，不修改原始主题库，
保持"归档库只读"约束。缺省视为 authenticated（不改变存量行为）。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ..config import get_settings

VISIBILITIES = ("public", "authenticated", "restricted", "hidden")

DEFAULT_THEME_RECORD = {
    "visible": 1,
    "visibility_note": "",
    "updated_at": "",
    "updated_by": "",
}

DEFAULT_RECORD = {
    "visibility": "public",
    "visibility_note": "",
    "allowed_users": [],
    "updated_at": "",
    "updated_by": "",
}


def normalize_record(row: dict | None) -> dict[str, Any]:
    if not row:
        return dict(DEFAULT_RECORD, allowed_users=[])
    raw_users = row.get("allowed_users") or "[]"
    try:
        users = json.loads(raw_users)
    except (TypeError, ValueError):
        users = []
    return {
        "visibility": row.get("visibility") or "authenticated",
        "visibility_note": row.get("visibility_note") or "",
        "allowed_users": [str(item) for item in users] if isinstance(users, list) else [],
        "updated_at": row.get("updated_at") or "",
        "updated_by": row.get("updated_by") or "",
    }


def can_see_record(record: dict[str, Any], user: Any) -> bool:
    visibility = record.get("visibility") or "authenticated"
    role = getattr(user, "role", "anonymous")
    if role == "admin":
        return True
    if visibility == "public":
        return True
    if role == "anonymous":
        return False
    if visibility == "authenticated":
        return True
    if visibility == "restricted":
        return getattr(user, "user_id", None) in record.get("allowed_users", [])
    return False


class VisibilityStore:
    """同步只读访问，供兼容端点在 def 路由内使用。"""

    def __init__(self, db_path: Path | None = None):
        settings = get_settings()
        self.db_path = db_path or settings.knowledge_db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=1")
        return conn

    def get(self, theme: str, article_id: int) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT visibility, visibility_note, allowed_users, updated_at, updated_by "
                "FROM material_visibility WHERE theme=? AND article_id=?",
                (theme, article_id),
            ).fetchone()
            return normalize_record(dict(row) if row else None)
        except sqlite3.OperationalError:
            return dict(DEFAULT_RECORD, allowed_users=[])
        finally:
            conn.close()

    def records_for_theme(self, theme: str) -> dict[int, dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT article_id, visibility, visibility_note, allowed_users, "
                "updated_at, updated_by FROM material_visibility WHERE theme=?",
                (theme,),
            ).fetchall()
            return {row["article_id"]: normalize_record(dict(row)) for row in rows}
        except sqlite3.OperationalError:
            return {}
        finally:
            conn.close()

    def get_theme(self, theme: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT visible, visibility_note, updated_at, updated_by "
                "FROM theme_visibility WHERE theme=?", (theme,)
            ).fetchone()
            return dict(row) if row else dict(DEFAULT_THEME_RECORD)
        except sqlite3.OperationalError:
            return dict(DEFAULT_THEME_RECORD)
        finally:
            conn.close()

    def theme_records(self) -> dict[str, dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT theme, visible, visibility_note, updated_at, updated_by "
                "FROM theme_visibility"
            ).fetchall()
            return {row["theme"]: dict(row) for row in rows}
        except sqlite3.OperationalError:
            return {}
        finally:
            conn.close()

    def hidden_themes(self, user: Any) -> set[str]:
        if getattr(user, "role", "anonymous") == "admin":
            return set()
        return {
            theme for theme, record in self.theme_records().items()
            if not record.get("visible", 1)
        }

    def effective_record(
        self, theme: str, article_id: int, user: Any = None
    ) -> dict[str, Any]:
        theme_record = self.get_theme(theme)
        if not theme_record.get("visible", 1) and getattr(user, "role", "admin") != "admin":
            return {**DEFAULT_RECORD, "visibility": "hidden",
                    "visibility_note": theme_record.get("visibility_note") or "主题不可见"}
        return self.get(theme, article_id)

    def excluded_ids(self, theme: str, user: Any) -> set[int]:
        return {
            article_id for article_id, record in self.records_for_theme(theme).items()
            if not can_see_record(record, user)
        }

    def can_see(self, theme: str, article_id: int, user: Any) -> bool:
        if self.get_theme(theme).get("visible", 1) == 0 \
                and getattr(user, "role", "anonymous") != "admin":
            return False
        return can_see_record(self.get(theme, article_id), user)


class VisibilityResolver:
    """生成派生视图（事件/人物/图谱）的可见性 SQL 条件。

    只生成内部 SQL 片段，参数绑定，避免应用层全量过滤。
    """

    def __init__(self, user: Any | None = None):
        self.user = user
        self.role = getattr(user, "role", "anonymous")
        self.user_id = getattr(user, "user_id", None) or ""
        self.params: dict[str, Any] = {}
        if self.role != "admin":
            self.params["vis_uid"] = self.user_id

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def occurrence_sql(self, alias: str = "o") -> str:
        if self.is_admin:
            return "1=1"
        return f"""(
            COALESCE(tv.visible, 1) = 1 AND (
                COALESCE(mv.visibility, 'public') IN ('public', 'authenticated')
                OR (
                    COALESCE(mv.visibility, 'public') = 'restricted'
                    AND EXISTS (
                        SELECT 1 FROM json_each(COALESCE(mv.allowed_users, '[]')) je
                        WHERE je.value = :vis_uid
                    )
                )
            )
        )""".replace("tv.", f"tv.").replace("mv.", f"mv.")

    def event_sql(self, alias: str = "e") -> str:
        if self.is_admin:
            return "1=1"
        occ = self.occurrence_sql("o")
        return (
            f"{alias}.event_id IN ("
            "SELECT DISTINCT o.event_id FROM event_occurrences o "
            "LEFT JOIN theme_visibility tv ON tv.theme = o.theme "
            "LEFT JOIN material_visibility mv "
            "ON mv.theme = o.theme AND mv.article_id = o.article_id "
            f"WHERE {occ}"
            ")"
        )

    def person_sql(self, alias: str = "p") -> str:
        if self.is_admin:
            return "1=1"
        event_condition = self.event_sql("e")
        return (
            f"{alias}.person_id IN ("
            "SELECT DISTINCT ep.person_id FROM event_participants ep "
            "JOIN events e ON e.event_id = ep.event_id "
            f"WHERE {event_condition}"
            ")"
        )

    def relation_sql(self, alias: str = "r") -> str:
        if self.is_admin:
            return "1=1"
        occ = self.occurrence_sql("o")
        return (
            f"EXISTS (SELECT 1 FROM event_occurrences o "
            "LEFT JOIN theme_visibility tv ON tv.theme = o.theme "
            "LEFT JOIN material_visibility mv "
            "ON mv.theme = o.theme AND mv.article_id = o.article_id "
            f"WHERE o.event_id = {alias}.from_event "
            f"AND o.source_url = {alias}.source_url AND {occ}) "
            f"AND EXISTS (SELECT 1 FROM events e "
            f"WHERE e.event_id = {alias}.to_event AND {self.event_sql('e')}) "
            f"AND EXISTS (SELECT 1 FROM events e "
            f"WHERE e.event_id = {alias}.from_event AND {self.event_sql('e')})"
        )
