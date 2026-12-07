"""事件衍生库读写 Repository（唯一可写库）。"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..domain.extraction.events import ExtractedEvent


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class KnowledgeRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ---------- 写入 ----------
    async def upsert_event(self, event: ExtractedEvent) -> bool:
        """返回 True 表示新增事件。

        注意：source_count 不再在此处递增。它由 ``add_occurrence`` 按实际
        插入的行数驱动，避免同一文档重复抽取时虚增来源计数。
        """
        existing = (
            await self.session.execute(
                text("SELECT 1 FROM events WHERE event_id = :id"),
                {"id": event.event_id},
            )
        ).first()
        if existing:
            return False
        await self.session.execute(
            text(
                "INSERT INTO events (event_id, canonical_title, event_type, category, "
                "topic_tags, series_id, start_date, end_date, date_candidates, "
                "date_precision, date_basis, summary, importance, source_count, "
                "status, created_at, updated_at) VALUES (:event_id, :title, :etype, "
                ":category, :tags, :series, :start, :end, :dates, :precision, :basis, "
                ":summary, :importance, 0, 'auto', :now, :now)"
            ),
            {
                "event_id": event.event_id,
                "title": event.canonical_title,
                "etype": None,
                "category": event.category,
                "tags": json.dumps(event.topic_tags, ensure_ascii=False),
                "series": event.series_id,
                "start": event.start_date,
                "end": event.end_date,
                "dates": json.dumps(event.date_candidates, ensure_ascii=False),
                "precision": event.date_precision,
                "basis": event.date_basis,
                "summary": event.summary,
                "importance": event.importance,
                "now": _now(),
            },
        )
        return True

    async def add_occurrence(
        self,
        event_id: str,
        theme: str,
        article_id: int,
        source_url: str,
        evidence: str,
        confidence: float,
        evidence_tier: str = "",
    ) -> bool:
        """写入 occurrence；仅当确实新增时才递增事件 source_count。

        evidence_tier 来自主题注册表的证据级，在同步时下推到每条来源记录。
        """
        import uuid

        result = await self.session.execute(
            text(
                "INSERT OR IGNORE INTO event_occurrences "
                "(occurrence_id, event_id, theme, article_id, source_url, "
                "evidence_quote, confidence, status, evidence_tier) "
                "VALUES (:id, :event, :theme, :article, :url, :evidence, :conf, "
                "'synced', :tier)"
            ),
            {
                "id": uuid.uuid4().hex,
                "event": event_id,
                "theme": theme,
                "article": article_id,
                "url": source_url,
                "evidence": evidence[:300],
                "conf": confidence,
                "tier": evidence_tier or None,
            },
        )
        inserted = bool(getattr(result, "rowcount", 0) > 0)
        if inserted:
            await self.session.execute(
                text(
                    "UPDATE events SET source_count = source_count + 1, updated_at = :now "
                    "WHERE event_id = :id"
                ),
                {"now": _now(), "id": event_id},
            )
        return inserted

    async def upsert_person(
        self, person_id: str, name: str, org: str, needs_disambiguation: int = 0
    ) -> None:
        await self.session.execute(
            text(
                "INSERT OR IGNORE INTO persons "
                "(person_id, canonical_name, aliases, org, person_type, "
                "needs_disambiguation) VALUES (:id, :name, '[]', :org, NULL, :flag)"
            ),
            {
                "id": person_id,
                "name": name,
                "org": org,
                "flag": needs_disambiguation,
            },
        )

    async def add_participant(
        self,
        event_id: str,
        person_id: str,
        role: str,
        role_tier: str,
        evidence: str,
        source_url: str,
        confidence: float,
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO event_participants "
                "(event_id, person_id, role, role_tier, evidence_quote, source_url, "
                "confidence, status) VALUES (:event, :person, :role, :tier, :evidence, "
                ":url, :conf, 'auto') "
                "ON CONFLICT(event_id, person_id, role) DO UPDATE SET "
                "role_tier = excluded.role_tier, "
                "evidence_quote = excluded.evidence_quote, "
                "source_url = excluded.source_url, "
                "confidence = excluded.confidence, "
                "status = CASE WHEN event_participants.status IN ('auto', '') "
                "THEN 'auto' ELSE event_participants.status END"
            ),
            {
                "event": event_id,
                "person": person_id,
                "role": role,
                "tier": role_tier,
                "evidence": evidence[:300],
                "url": source_url,
                "conf": confidence,
            },
        )

    async def add_relation(self, relation: dict) -> None:
        await self.session.execute(
            text(
                "INSERT OR IGNORE INTO event_relations "
                "(relation_id, from_event, to_event, relation_type, confidence, "
                "evidence_quote, source_url, status) "
                "VALUES (:relation_id, :from_event, :to_event, :relation_type, "
                ":confidence, :evidence_quote, :source_url, :status)"
            ),
            relation,
        )

    async def add_relation_if_missing(self, relation: dict) -> bool:
        """幂等写入关联边；不覆盖人工复核后的状态。返回是否新增。"""
        result = await self.session.execute(
            text(
                "INSERT OR IGNORE INTO event_relations "
                "(relation_id, from_event, to_event, relation_type, confidence, "
                "evidence_quote, source_url, status) "
                "VALUES (:relation_id, :from_event, :to_event, :relation_type, "
                ":confidence, :evidence_quote, :source_url, :status)"
            ),
            relation,
        )
        return bool(getattr(result, "rowcount", 0) > 0)

    async def enqueue_review(
        self,
        item_type: str,
        ref_id: str,
        reason: str,
        confidence: float,
        evidence: str,
        source_url: str,
        payload: dict | None = None,
    ) -> None:
        import uuid

        await self.session.execute(
            text(
                "INSERT OR IGNORE INTO review_queue "
                "(item_id, item_type, ref_id, reason, confidence, evidence_quote, "
                "source_url, decision, payload) VALUES (:id, :type, :ref, :reason, "
                ":conf, :evidence, :url, 'pending', :payload)"
            ),
            {
                "id": uuid.uuid4().hex,
                "type": item_type,
                "ref": ref_id,
                "reason": reason,
                "conf": confidence,
                "evidence": evidence[:300],
                "url": source_url,
                "payload": json.dumps(payload or {}, ensure_ascii=False),
            },
        )

    async def record_run(
        self,
        run_id: str,
        rule_version: str,
        counts: dict,
        started_at: str,
        notes: str = "",
    ) -> None:
        await self.session.execute(
            text(
                "INSERT OR REPLACE INTO extraction_runs "
                "(run_id, rule_version, model_version, started_at, finished_at, "
                "counts, notes) VALUES (:id, :rules, 'rule-only', :started, :finished, "
                ":counts, :notes)"
            ),
            {
                "id": run_id,
                "rules": rule_version,
                "started": started_at,
                "finished": _now(),
                "counts": json.dumps(counts, ensure_ascii=False),
                "notes": notes,
            },
        )

    # ---------- 查询 ----------
    async def list_events(
        self,
        *,
        theme: str = "",
        date_from: str = "",
        date_to: str = "",
        category: str = "",
        series: str = "",
        keyword: str = "",
        org: str = "",
        valid_at: str = "",
        only_summarized: bool = False,
        summary_model: str = "",
        sort: str = "date",
        limit: int = 50,
        offset: int = 0,
        visibility: VisibilityResolver | None = None,
    ) -> list[dict]:
        conditions: list[str] = ["1=1"]
        params: dict = {"limit": limit, "offset": offset}
        if theme:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_occurrences o "
                "WHERE o.event_id = e.event_id AND o.theme = :theme)"
            )
            params["theme"] = theme
        if only_summarized:
            conditions.append("e.summary_llm IS NOT NULL")
        if summary_model:
            conditions.append("e.summary_model = :summary_model")
            params["summary_model"] = summary_model
        if date_from:
            conditions.append("e.start_date >= :date_from")
            params["date_from"] = date_from
        if date_to:
            conditions.append("e.start_date <= :date_to")
            params["date_to"] = date_to
        if category:
            conditions.append("e.category = :category")
            params["category"] = category
        if series:
            conditions.append("e.series_id = :series")
            params["series"] = series
        if keyword:
            conditions.append("(e.canonical_title LIKE :kw OR e.summary LIKE :kw)")
            params["kw"] = f"%{keyword}%"
        if org:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_participants ep JOIN persons p "
                "ON p.person_id = ep.person_id WHERE ep.event_id = e.event_id "
                "AND p.org = :org)"
            )
            params["org"] = org
        if valid_at:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_participants ep JOIN role_assertions ra "
                "ON ra.person_id = ep.person_id WHERE ep.event_id = e.event_id "
                "AND ra.valid_from <= :valid_at "
                "AND (ra.valid_to IS NULL OR ra.valid_to >= :valid_at))"
            )
            params["valid_at"] = valid_at
        if visibility:
            conditions.append(visibility.event_sql("e"))
            params.update(visibility.params)
        order_by = (
            "e.summary_at DESC, e.start_date DESC"
            if sort == "summary" else "e.start_date DESC"
        )
        sql = (
            "SELECT e.* FROM events e WHERE "
            + " AND ".join(conditions)
            + f" ORDER BY {order_by} LIMIT :limit OFFSET :offset"
        )
        rows = (await self.session.execute(text(sql), params)).fetchall()
        return [dict(row._mapping) for row in rows]

    async def count_events(
        self,
        *,
        date_from: str = "", date_to: str = "", category: str = "",
        series: str = "", keyword: str = "", org: str = "",
        valid_at: str = "", only_summarized: bool = False,
        summary_model: str = "",
        theme: str = "",
        visibility: VisibilityResolver | None = None,
    ) -> int:
        conditions: list[str] = ["1=1"]
        params: dict = {}
        if theme:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_occurrences o "
                "WHERE o.event_id = e.event_id AND o.theme = :theme)"
            )
            params["theme"] = theme
        if date_from:
            conditions.append("e.start_date >= :date_from")
            params["date_from"] = date_from
        if date_to:
            conditions.append("e.start_date <= :date_to")
            params["date_to"] = date_to
        if category:
            conditions.append("e.category = :category")
            params["category"] = category
        if series:
            conditions.append("e.series_id = :series")
            params["series"] = series
        if keyword:
            conditions.append("(e.canonical_title LIKE :kw OR e.summary LIKE :kw)")
            params["kw"] = f"%{keyword}%"
        if org:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_participants ep JOIN persons p "
                "ON p.person_id = ep.person_id WHERE ep.event_id = e.event_id "
                "AND p.org = :org)"
            )
            params["org"] = org
        if valid_at:
            conditions.append(
                "EXISTS (SELECT 1 FROM event_participants ep JOIN role_assertions ra "
                "ON ra.person_id = ep.person_id WHERE ep.event_id = e.event_id "
                "AND ra.valid_from <= :valid_at "
                "AND (ra.valid_to IS NULL OR ra.valid_to >= :valid_at))"
            )
            params["valid_at"] = valid_at
        if only_summarized:
            conditions.append("e.summary_llm IS NOT NULL")
        if summary_model:
            conditions.append("e.summary_model = :summary_model")
            params["summary_model"] = summary_model
        if visibility:
            conditions.append(visibility.event_sql("e"))
            params.update(visibility.params)
        return int(
            (
                await self.session.execute(
                    text(
                        "SELECT COUNT(*) FROM events e WHERE "
                        + " AND ".join(conditions)
                    ),
                    params,
                )
            ).scalar()
        )

    async def summary_coverage(self, basis: str = "document") -> dict:
        """按主题/模型统计摘要覆盖；basis=document|event。"""
        event_basis = basis == "event"

        if event_basis:
            total_sql = (
                "SELECT theme, COUNT(DISTINCT event_id) AS total "
                "FROM event_occurrences GROUP BY theme"
            )
            done_sql = (
                "SELECT o.theme, COUNT(DISTINCT o.event_id) AS done, "
                "MAX(e.summary_at) AS last_generated "
                "FROM event_occurrences o JOIN events e ON e.event_id = o.event_id "
                "WHERE e.summary_llm IS NOT NULL GROUP BY o.theme"
            )
            model_sql = (
                "SELECT o.theme, e.summary_model AS model, "
                "COUNT(DISTINCT o.event_id) AS count, MAX(e.summary_at) AS last_generated "
                "FROM event_occurrences o JOIN events e ON e.event_id = o.event_id "
                "WHERE e.summary_llm IS NOT NULL GROUP BY o.theme, e.summary_model"
            )
        else:
            total_sql = (
                "SELECT theme, COUNT(*) AS total FROM event_occurrences GROUP BY theme"
            )
            done_sql = (
                "SELECT o.theme, COUNT(*) AS done, MAX(e.summary_at) AS last_generated "
                "FROM event_occurrences o JOIN events e ON e.event_id = o.event_id "
                "WHERE e.summary_llm IS NOT NULL GROUP BY o.theme"
            )
            model_sql = (
                "SELECT o.theme, e.summary_model AS model, COUNT(*) AS count, "
                "MAX(e.summary_at) AS last_generated "
                "FROM event_occurrences o JOIN events e ON e.event_id = o.event_id "
                "WHERE e.summary_llm IS NOT NULL GROUP BY o.theme, e.summary_model"
            )

        profile_sql = (
            "SELECT COALESCE(NULLIF(summary_prompt_profile, ''), 'school_event') "
            "AS profile, COUNT(*) AS count, MAX(summary_at) AS last_generated "
            "FROM events WHERE summary_llm IS NOT NULL GROUP BY profile"
        )
        themes: dict[str, dict] = {}
        for row in (await self.session.execute(text(total_sql))).fetchall():
            item = dict(row._mapping)
            themes[item["theme"]] = {
                "theme": item["theme"], "total": item["total"],
                "done": 0, "percent": 0.0, "last_generated": "", "models": [],
            }
        for row in (await self.session.execute(text(done_sql))).fetchall():
            item = dict(row._mapping)
            if item["theme"] in themes:
                themes[item["theme"]]["done"] = item["done"]
                themes[item["theme"]]["last_generated"] = item["last_generated"] or ""

        models: dict[str, dict] = {}
        for row in (await self.session.execute(text(model_sql))).fetchall():
            item = dict(row._mapping)
            theme, model = item["theme"], item["model"]
            if not model or theme not in themes:
                continue
            themes[theme]["models"].append(
                {"model": model, "count": item["count"]}
            )
            entry = models.setdefault(
                model, {"model": model, "count": 0, "themes": set(), "last_generated": ""}
            )
            entry["count"] += item["count"]
            entry["themes"].add(theme)
            if item["last_generated"] and item["last_generated"] > entry["last_generated"]:
                entry["last_generated"] = item["last_generated"]

        profile_rows = [
            dict(row._mapping)
            for row in (await self.session.execute(text(profile_sql))).fetchall()
        ]
        profile_rows.sort(key=lambda item: (-item["count"], item["profile"]))

        theme_rows = sorted(
            themes.values(), key=lambda item: (-item["total"], item["theme"])
        )
        for item in theme_rows:
            item["percent"] = (
                round(item["done"] * 100 / item["total"], 1) if item["total"] else 0.0
            )
            item["models"].sort(key=lambda x: (-x["count"], x["model"]))

        model_rows = [
            {
                "model": key, "count": value["count"],
                "themes": len(value["themes"]),
                "last_generated": value["last_generated"],
            }
            for key, value in models.items()
        ]
        model_rows.sort(key=lambda item: (-item["count"], item["model"]))

        matrix = []
        model_names = [item["model"] for item in model_rows]
        for item in theme_rows:
            counts = {row["model"]: row["count"] for row in item["models"]}
            matrix.append(
                {"theme": item["theme"], **{name: counts.get(name, 0) for name in model_names}}
            )

        total = sum(item["total"] for item in theme_rows)
        done = sum(item["done"] for item in theme_rows)
        last = max(
            (item["last_generated"] for item in model_rows if item["last_generated"]),
            default="",
        )
        return {
            "basis": basis,
            "summary": {
                "total": total, "done": done,
                "percent": round(done * 100 / total, 1) if total else 0.0,
                "last_generated": last,
            },
            "themes": theme_rows,
            "models": model_rows,
            "profiles": profile_rows,
            "matrix": {"models": model_names, "rows": matrix},
        }

    async def list_summary_models(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT summary_model AS model, COUNT(*) AS count "
                    "FROM events WHERE summary_model IS NOT NULL "
                    "GROUP BY summary_model ORDER BY count DESC, model"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_event(
        self, event_id: str, visibility: VisibilityResolver | None = None
    ) -> dict | None:
        check_condition = "1=1"
        check_params: dict = {"id": event_id}
        if visibility:
            check_condition = visibility.event_sql("e")
            check_params.update(visibility.params)
        visible = (
            await self.session.execute(
                text(
                    "SELECT 1 FROM events e WHERE e.event_id = :id "
                    f"AND {check_condition} LIMIT 1"
                ),
                check_params,
            )
        ).first()
        if not visible:
            return None
        row = (
            await self.session.execute(
                text("SELECT * FROM events WHERE event_id = :id"), {"id": event_id}
            )
        ).first()
        if not row:
            return None
        event = dict(row._mapping)
        occ_condition = "1=1"
        occ_params: dict = {"id": event_id}
        if visibility:
            occ_condition = visibility.occurrence_sql("o")
            occ_params.update(visibility.params)
        occurrences = (
            await self.session.execute(
                text(
                    "SELECT o.theme, o.article_id, o.source_url, o.evidence_quote, "
                    "o.confidence, o.evidence_tier FROM event_occurrences o "
                    "LEFT JOIN theme_visibility tv ON tv.theme = o.theme "
                    "LEFT JOIN material_visibility mv "
                    "ON mv.theme = o.theme AND mv.article_id = o.article_id "
                    f"WHERE o.event_id = :id AND {occ_condition}"
                ),
                occ_params,
            )
        ).fetchall()
        participants = (
            await self.session.execute(
                text(
                    "SELECT ep.*, p.canonical_name, p.org FROM event_participants ep "
                    "JOIN persons p ON p.person_id = ep.person_id "
                    "WHERE ep.event_id = :id"
                ),
                {"id": event_id},
            )
        ).fetchall()
        relations = (
            await self.session.execute(
                text(
                    "SELECT * FROM event_relations WHERE from_event = :id OR to_event = :id"
                ),
                {"id": event_id},
            )
        ).fetchall()
        event["occurrences"] = [dict(r._mapping) for r in occurrences]
        event["participants"] = [dict(r._mapping) for r in participants]

        relation_rows = [dict(r._mapping) for r in relations]
        neighbor_ids = {
            item["to_event"] if item["from_event"] == event_id else item["from_event"]
            for item in relation_rows
        }
        titles: dict[str, str] = {}
        if neighbor_ids:
            placeholders = ",".join(f":id{index}" for index in range(len(neighbor_ids)))
            rows = (
                await self.session.execute(
                    text(
                        "SELECT event_id, canonical_title FROM events WHERE event_id IN "
                        f"({placeholders})"
                    ),
                    {f"id{index}": value for index, value in enumerate(neighbor_ids)},
                )
            ).fetchall()
            titles = {row[0]: row[1] for row in rows}
        for item in relation_rows:
            other_id = (
                item["to_event"] if item["from_event"] == event_id else item["from_event"]
            )
            item["other_event_id"] = other_id
            item["other_event_title"] = titles.get(other_id, other_id)
        event["relations"] = relation_rows
        return event

    async def list_persons(
        self, *, org: str = "", keyword: str = "", limit: int = 50, offset: int = 0,
        visibility: VisibilityResolver | None = None,
    ) -> list[dict]:
        conditions = ["1=1"]
        params: dict = {"limit": limit, "offset": offset}
        if org:
            conditions.append("org = :org")
            params["org"] = org
        if keyword:
            conditions.append("canonical_name LIKE :kw")
            params["kw"] = f"%{keyword}%"
        if visibility:
            conditions.append(visibility.person_sql("p"))
            params.update(visibility.params)
        rows = (
            await self.session.execute(
                text(
                    "SELECT p.*, (SELECT COUNT(*) FROM event_participants ep "
                    "WHERE ep.person_id = p.person_id) AS event_count "
                    "FROM persons p WHERE " + " AND ".join(conditions)
                    + " ORDER BY canonical_name LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def person_events(
        self, person_id: str, *, role: str = "", limit: int = 100,
        visibility: VisibilityResolver | None = None,
    ) -> list[dict]:
        sql = (
            "SELECT e.*, ep.role, ep.role_tier, ep.evidence_quote FROM events e "
            "JOIN event_participants ep ON ep.event_id = e.event_id "
            "WHERE ep.person_id = :person"
        )
        params: dict = {"person": person_id, "limit": limit}
        if role:
            sql += " AND ep.role = :role"
            params["role"] = role
        if visibility:
            sql += " AND " + visibility.event_sql("e")
            params.update(visibility.params)
        sql += " ORDER BY e.start_date DESC LIMIT :limit"
        rows = (await self.session.execute(text(sql), params)).fetchall()
        return [dict(row._mapping) for row in rows]

    async def timeline(
        self, *, date_from: str = "", date_to: str = "", category: str = "",
        visibility: VisibilityResolver | None = None,
    ) -> list[dict]:
        conditions = ["start_date IS NOT NULL"]
        params: dict = {}
        if date_from:
            conditions.append("start_date >= :date_from")
            params["date_from"] = date_from
        if date_to:
            conditions.append("start_date <= :date_to")
            params["date_to"] = date_to
        if category:
            conditions.append("category = :category")
            params["category"] = category
        if visibility:
            conditions.append(visibility.event_sql("events"))
            params.update(visibility.params)
        rows = (
            await self.session.execute(
                text(
                    "SELECT substr(start_date,1,7) AS month, category, COUNT(*) AS count "
                    "FROM events WHERE " + " AND ".join(conditions)
                    + " GROUP BY month, category ORDER BY month DESC"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def series_list(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT s.*, COUNT(e.event_id) AS actual_count FROM series s "
                    "LEFT JOIN events e ON e.series_id = s.series_id "
                    "GROUP BY s.series_id ORDER BY s.last_year DESC"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def roster_entries(
        self, *, dept: str = "", name: str = "", limit: int = 100
    ) -> list[dict]:
        conditions = ["1=1"]
        params: dict = {"limit": limit}
        if dept:
            conditions.append("(r.dept_csv LIKE :dept OR r.dept_html LIKE :dept)")
            params["dept"] = f"%{dept}%"
        if name:
            conditions.append("r.name LIKE :name")
            params["name"] = f"%{name}%"
        rows = (
            await self.session.execute(
                text(
                    "SELECT r.*, s.observed_period FROM roster_entries r "
                    "JOIN roster_snapshots s ON s.snapshot_id = r.snapshot_id "
                    "WHERE " + " AND ".join(conditions) + " LIMIT :limit"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def dept_changes(self, *, status: str = "", limit: int = 100) -> list[dict]:
        sql = (
            "SELECT d.*, p.canonical_name FROM dept_change_events d "
            "JOIN persons p ON p.person_id = d.person_id"
        )
        params: dict = {"limit": limit}
        if status:
            sql += " WHERE d.status = :status"
            params["status"] = status
        sql += " LIMIT :limit"
        rows = (await self.session.execute(text(sql), params)).fetchall()
        return [dict(row._mapping) for row in rows]

    @staticmethod
    def _review_filters(
        *, item_type: str, reason: str, min_confidence: float | None,
        max_confidence: float | None,
    ) -> tuple[str, dict]:
        conditions = ["decision = 'pending'"]
        params: dict = {}
        if item_type:
            conditions.append("item_type = :item_type")
            params["item_type"] = item_type
        if reason:
            conditions.append("reason LIKE :reason")
            params["reason"] = f"%{reason}%"
        if min_confidence is not None:
            conditions.append("confidence >= :min_conf")
            params["min_conf"] = min_confidence
        if max_confidence is not None:
            conditions.append("confidence <= :max_conf")
            params["max_conf"] = max_confidence
        return " AND ".join(conditions), params

    async def review_items(
        self, *, limit: int = 50, offset: int = 0, item_type: str = "",
        reason: str = "", min_confidence: float | None = None,
        max_confidence: float | None = None,
    ) -> list[dict]:
        clause, params = self._review_filters(
            item_type=item_type, reason=reason,
            min_confidence=min_confidence, max_confidence=max_confidence,
        )
        rows = (
            await self.session.execute(
                text(
                    f"SELECT * FROM review_queue WHERE {clause} "
                    "ORDER BY confidence DESC, item_id LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": limit, "offset": offset},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def review_count(
        self, *, item_type: str = "", reason: str = "",
        min_confidence: float | None = None,
        max_confidence: float | None = None,
    ) -> int:
        clause, params = self._review_filters(
            item_type=item_type, reason=reason,
            min_confidence=min_confidence, max_confidence=max_confidence,
        )
        return int(
            (
                await self.session.execute(
                    text(f"SELECT COUNT(*) FROM review_queue WHERE {clause}"), params
                )
            ).scalar()
        )

    async def decide_review(
        self,
        item_id: str,
        decision: str,
        decided_by: str,
        role: str = "",
        role_tier: str = "",
    ) -> dict | None:
        """复核决策；accepted 时按载荷写回正式表。"""
        row = (
            await self.session.execute(
                text("SELECT * FROM review_queue WHERE item_id = :id"),
                {"id": item_id},
            )
        ).first()
        if not row:
            return None
        item = dict(row._mapping)
        if item.get("decision") != "pending":
            raise ValueError("复核项已处理，不可重复或反向裁决")
        if decision == "accepted":
            payload = json.loads(item.get("payload") or "{}")
            if item["item_type"] in ("participant", "person") and role:
                import hashlib

                person_id = payload.get("person_id") or hashlib.sha256(
                    f"{payload.get('name', '')}|{payload.get('org', '')}|snapshot".encode()
                ).hexdigest()[:16]
                await self.upsert_person(
                    person_id, payload.get("name", ""), payload.get("org", "")
                )
                await self.add_participant(
                    payload.get("event_id", ""), person_id, role,
                    role_tier or "参与", item.get("evidence_quote") or "",
                    item.get("source_url") or "", 0.9,
                )
            elif item["item_type"] == "event":
                await self.session.execute(
                    text("UPDATE events SET status = 'confirmed' WHERE event_id = :id"),
                    {"id": item.get("ref_id")},
                )
            elif item["item_type"] == "relation":
                await self.session.execute(
                    text(
                        "UPDATE event_relations SET status = 'auto' WHERE relation_id = :id"
                    ),
                    {"id": item.get("ref_id")},
                )
        await self.session.execute(
            text(
                "UPDATE review_queue SET decision = :decision, decided_by = :who, "
                "decided_at = :now WHERE item_id = :id AND decision = 'pending'"
            ),
            {
                "decision": decision,
                "who": decided_by,
                "now": _now(),
                "id": item_id,
            },
        )
        item["decision"] = decision
        item["decided_by"] = decided_by
        return item

    async def source_state(self, theme: str) -> dict[str, dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT doc_key, content_sha256, crawled_at, status, last_run_id "
                    "FROM source_state WHERE theme = :theme"
                ),
                {"theme": theme},
            )
        ).fetchall()
        return {row[0]: dict(row._mapping) for row in rows}

    async def upsert_source_state(
        self,
        theme: str,
        doc_key: str,
        content_sha256: str,
        crawled_at: str,
        run_id: str,
        status: str = "synced",
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO source_state (theme, doc_key, content_sha256, crawled_at, "
                "last_run_id, status) VALUES (:theme, :key, :sha, :crawled, :run, :status) "
                "ON CONFLICT(theme, doc_key) DO UPDATE SET "
                "content_sha256 = excluded.content_sha256, "
                "crawled_at = excluded.crawled_at, "
                "last_run_id = excluded.last_run_id, status = excluded.status"
            ),
            {
                "theme": theme, "key": doc_key, "sha": content_sha256,
                "crawled": crawled_at, "run": run_id, "status": status,
            },
        )

    async def mark_orphan(self, theme: str, doc_key: str) -> None:
        """源文档失效：occurrence 标 orphan，事件来源计数减一并归档归零事件。

        ``doc_key`` 为稳定键 ``source_url``。只处理尚未 orphan 的记录，
        保证重复同步/重试不会重复扣减 source_count。
        """
        rows = (
            await self.session.execute(
                text(
                    "SELECT occurrence_id, event_id FROM event_occurrences "
                    "WHERE theme = :theme AND source_url = :key AND status <> 'orphan'"
                ),
                {"theme": theme, "key": doc_key},
            )
        ).fetchall()
        for row in rows:
            changed = await self.session.execute(
                text(
                    "UPDATE event_occurrences SET status = 'orphan' "
                    "WHERE occurrence_id = :id AND status <> 'orphan'"
                ),
                {"id": row[0]},
            )
            if not getattr(changed, "rowcount", 0):
                continue
            await self.session.execute(
                text(
                    "UPDATE events SET source_count = MAX(0, source_count - 1) "
                    "WHERE event_id = :id"
                ),
                {"id": row[1]},
            )
            remaining = (
                await self.session.execute(
                    text(
                        "SELECT COUNT(*) FROM event_occurrences WHERE event_id = :id "
                        "AND status <> 'orphan'"
                    ),
                    {"id": row[1]},
                )
            ).scalar()
            if not remaining:
                await self.session.execute(
                    text(
                        "UPDATE events SET status = 'archived', updated_at = :now "
                        "WHERE event_id = :id"
                    ),
                    {"id": row[1], "now": _now()},
                )
        await self.session.execute(
            text(
                "UPDATE source_state SET status = 'orphan' "
                "WHERE theme = :theme AND doc_key = :key"
            ),
            {"theme": theme, "key": doc_key},
        )

    async def set_source_meta(
        self, theme: str, *, run_id: str, crawled_at: str | None, incremental: bool
    ) -> None:
        column = "last_incremental_run_id" if incremental else "last_full_run_id"
        await self.session.execute(
            text(
                f"INSERT INTO source_meta (theme, last_synced_crawled_at, {column}) "
                "VALUES (:theme, :crawled, :run) ON CONFLICT(theme) DO UPDATE SET "
                "last_synced_crawled_at = excluded.last_synced_crawled_at, "
                f"{column} = excluded.{column}"
            ),
            {"theme": theme, "crawled": crawled_at, "run": run_id},
        )

    async def register_theme(
        self,
        theme: str,
        name: str,
        db_path: str,
        adapter: str,
        enabled: bool = False,
        evidence_tier: str = "S",
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO source_themes (theme, name, db_path, adapter, "
                "evidence_tier, enabled) VALUES (:theme, :name, :path, :adapter, "
                ":tier, :enabled) ON CONFLICT(theme) DO UPDATE SET "
                "name = excluded.name, db_path = excluded.db_path, "
                "adapter = excluded.adapter, evidence_tier = excluded.evidence_tier, "
                "enabled = excluded.enabled"
            ),
            {
                "theme": theme, "name": name, "path": db_path,
                "adapter": adapter, "tier": evidence_tier,
                "enabled": int(enabled),
            },
        )

    async def update_evidence_tier(self, theme: str, evidence_tier: str) -> bool:
        """只改证据级，不触碰注册表的其它字段；同步更新该主题已有来源记录。"""
        result = await self.session.execute(
            text("UPDATE source_themes SET evidence_tier = :tier WHERE theme = :theme"),
            {"tier": evidence_tier, "theme": theme},
        )
        if not getattr(result, "rowcount", 0):
            return False
        await self.session.execute(
            text(
                "UPDATE event_occurrences SET evidence_tier = :tier WHERE theme = :theme"
            ),
            {"tier": evidence_tier, "theme": theme},
        )
        return True

    async def list_themes(self) -> list[dict]:
        rows = (
            await self.session.execute(text("SELECT * FROM source_themes ORDER BY theme"))
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def export_rows(self, *, kind: str, limit: int = 1000) -> list[dict]:
        table, order = {
            "events": ("events", "start_date DESC"),
            "review": ("review_queue", "confidence DESC"),
            "participants": ("event_participants", "confidence DESC"),
            "relations": ("event_relations", "confidence DESC"),
        }.get(kind, ("events", "start_date DESC"))
        rows = (
            await self.session.execute(
                text(f"SELECT * FROM {table} ORDER BY {order} LIMIT :limit"),
                {"limit": min(max(limit, 1), 5000)},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_graph(
        self, center: str, center_type: str = "event", depth: int = 1, limit: int = 200,
        visibility: VisibilityResolver | None = None,
    ) -> dict:
        """局部子图：一跳取参与/关联边，二跳只展开一跳中的事件节点。"""
        nodes: dict[str, dict] = {}
        edges: list[dict] = []
        visited: set[tuple[str, str]] = set()
        truncated = False

        def add_node(node_id: str, kind: str, label: str, **props) -> None:
            if node_id not in nodes:
                nodes[node_id] = {"id": node_id, "type": kind, "label": label, **props}

        if center_type == "event":
            event_filter = (
                visibility.event_sql("e") if visibility else "1=1"
            )
            center_params = {"id": center}
            if visibility:
                center_params.update(visibility.params)
            row = (
                await self.session.execute(
                    text(
                        "SELECT canonical_title, category FROM events e "
                        f"WHERE e.event_id = :id AND {event_filter}"
                    ),
                    center_params,
                )
            ).first()
            if not row:
                return {"nodes": [], "edges": [], "truncated": False}
            add_node(center, "event", row[0], category=row[1])
        else:
            person_filter = (
                visibility.person_sql("p") if visibility else "1=1"
            )
            center_params = {"id": center}
            if visibility:
                center_params.update(visibility.params)
            row = (
                await self.session.execute(
                    text(
                        "SELECT canonical_name, org, needs_disambiguation FROM persons p "
                        f"WHERE p.person_id = :id AND {person_filter}"
                    ),
                    center_params,
                )
            ).first()
            if not row or row[2]:
                return {"nodes": [], "edges": [], "truncated": False}
            add_node(center, "person", row[0], org=row[1])

        visited.add((center, center_type))
        frontier: list[tuple[str, str]] = [(center, center_type)]
        meta_cache: dict[str, tuple[str, str]] = {}

        async def fetch_meta(ids: list[str]) -> None:
            """批量取事件标题，替代逐邻居单条查询（N+1）。"""
            missing = [item for item in ids if item and item not in meta_cache]
            for start in range(0, len(missing), 400):
                chunk = missing[start : start + 400]
                names = [f"id{index}" for index in range(len(chunk))]
                placeholders = ",".join(f":{name}" for name in names)
                meta_params = dict(zip(names, chunk))
                event_filter = (
                    visibility.event_sql("events") if visibility else "1=1"
                )
                if visibility:
                    meta_params.update(visibility.params)
                rows = (
                    await self.session.execute(
                        text(
                            "SELECT event_id, canonical_title, category FROM events "
                            f"WHERE event_id IN ({placeholders}) AND {event_filter}"
                        ),
                        meta_params,
                    )
                ).fetchall()
                for row in rows:
                    meta_cache[row[0]] = (row[1], row[2])
            for item in missing:
                meta_cache.setdefault(item, ("", ""))

        for current_depth in range(1, max(1, min(depth, 2)) + 1):
            upcoming: list[tuple[str, str]] = []
            for node_id, kind in frontier:
                if len(nodes) >= limit:
                    truncated = True
                    break
                if kind == "event":
                    participant_rows = (
                        await self.session.execute(
                            text(
                                "SELECT p.person_id, p.canonical_name, p.org, "
                                "p.needs_disambiguation, ep.role, ep.role_tier, "
                                "ep.evidence_quote, ep.source_url, ep.confidence "
                                "FROM event_participants ep JOIN persons p "
                                "ON p.person_id = ep.person_id WHERE ep.event_id = :id"
                            ),
                            {"id": node_id},
                        )
                    ).fetchall()
                    for item in participant_rows:
                        if item[3] or (item[8] or 0) < 0.5 or len(nodes) >= limit:
                            continue
                        add_node(item[0], "person", item[1], org=item[2])
                        edges.append(
                            {
                                "source": node_id, "target": item[0],
                                "type": "participant", "label": item[4],
                                "tier": item[5], "confidence": item[8],
                                "evidence_quote": item[6], "source_url": item[7],
                            }
                        )
                        if (item[0], "person") not in visited:
                            visited.add((item[0], "person"))
                            upcoming.append((item[0], "person"))

                    rel_filter = visibility.relation_sql("r") if visibility else "1=1"
                    rel_params = {"id": node_id}
                    if visibility:
                        rel_params.update(visibility.params)
                    relation_rows = (
                        await self.session.execute(
                            text(
                                "SELECT from_event, to_event, relation_type, confidence, "
                                "evidence_quote, source_url FROM event_relations r "
                                f"WHERE r.from_event = :id AND {rel_filter} "
                                "UNION ALL "
                                "SELECT from_event, to_event, relation_type, confidence, "
                                "evidence_quote, source_url FROM event_relations r "
                                f"WHERE r.to_event = :id AND r.from_event <> :id AND {rel_filter}"
                            ),
                            rel_params,
                        )
                    ).fetchall()
                    candidates = []
                    for item in relation_rows:
                        other = item[1] if item[0] == node_id else item[0]
                        if item[2] == "co_occurs" and (item[3] or 0) < 0.7:
                            continue
                        if other in nodes or len(nodes) >= limit:
                            continue
                        candidates.append(other)
                    await fetch_meta(candidates)
                    for item in relation_rows:
                        other = item[1] if item[0] == node_id else item[0]
                        if item[2] == "co_occurs" and (item[3] or 0) < 0.7:
                            continue
                        if other in nodes or len(nodes) >= limit:
                            continue
                        meta = meta_cache.get(other)
                        if not meta or not meta[0]:
                            continue
                        add_node(other, "event", meta[0], category=meta[1])
                        edges.append(
                            {
                                "source": node_id, "target": other,
                                "type": item[2], "label": item[2],
                                "confidence": item[3],
                                "evidence_quote": item[4], "source_url": item[5],
                            }
                        )
                        if (other, "event") not in visited:
                            visited.add((other, "event"))
                            upcoming.append((other, "event"))
                else:
                    event_filter = (
                        visibility.event_sql("e") if visibility else "1=1"
                    )
                    person_params = {"id": node_id}
                    if visibility:
                        person_params.update(visibility.params)
                    person_rows = (
                        await self.session.execute(
                            text(
                                "SELECT ep.event_id, ep.role, ep.role_tier, "
                                "ep.evidence_quote, ep.source_url, ep.confidence "
                                "FROM event_participants ep JOIN events e "
                                "ON e.event_id = ep.event_id "
                                f"WHERE ep.person_id = :id AND {event_filter}"
                            ),
                            person_params,
                        )
                    ).fetchall()
                    candidates = []
                    for item in person_rows:
                        if item[5] is not None and item[5] < 0.5:
                            continue
                        if item[0] in nodes or len(nodes) >= limit:
                            continue
                        candidates.append(item[0])
                    await fetch_meta(candidates)
                    for item in person_rows:
                        if item[5] is not None and item[5] < 0.5:
                            continue
                        if item[0] in nodes or len(nodes) >= limit:
                            continue
                        meta = meta_cache.get(item[0])
                        if not meta or not meta[0]:
                            continue
                        add_node(item[0], "event", meta[0], category=meta[1])
                        edges.append(
                            {
                                "source": node_id, "target": item[0],
                                "type": "participant", "label": item[1],
                                "tier": item[2], "confidence": item[5],
                                "evidence_quote": item[3], "source_url": item[4],
                            }
                        )
                        if (item[0], "event") not in visited:
                            visited.add((item[0], "event"))
                            upcoming.append((item[0], "event"))

            # 二跳只展开一跳中的事件节点
            frontier = (
                [node for node in upcoming if node[1] == "event"]
                if current_depth == 1
                else []
            )
        return {
            "nodes": list(nodes.values()),
            "edges": edges,
            "truncated": truncated,
        }

    # ---------- LLM 摘要 ----------
    async def get_llm_config(self) -> dict:
        row = (
            await self.session.execute(
                text("SELECT * FROM llm_settings WHERE id = 'default'")
            )
        ).first()
        if not row:
            await self.session.execute(
                text("INSERT INTO llm_settings (id, provider) VALUES ('default', 'qwen_local')")
            )
            await self.session.commit()
            return await self.get_llm_config()
        return dict(row._mapping)

    async def update_llm_config(self, changes: dict, updated_by: str) -> dict:
        allowed = {
            "provider", "ollama_url", "ollama_model", "deepseek_api_key",
            "deepseek_model", "qwen_model", "temperature",
            "max_input_chars", "timeout_seconds",
        }
        fields = {key: value for key, value in changes.items() if key in allowed}
        if not fields:
            return await self.get_llm_config()
        assignments = ", ".join(f"{key} = :{key}" for key in fields)
        await self.session.execute(
            text(
                f"UPDATE llm_settings SET {assignments}, updated_by = :who, "
                "updated_at = :now WHERE id = 'default'"
            ),
            {**fields, "who": updated_by, "now": _now()},
        )
        return await self.get_llm_config()

    async def get_summary_state(self, event_id: str) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT summary_llm, summary_model, summary_at, "
                    "summary_source_sha256, summary_status, summary_points, "
                    "summary_prompt_profile, summary_prompt_version, "
                    "summary_active_version_id, importance, canonical_title FROM events "
                    "WHERE event_id = :id"
                ),
                {"id": event_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def save_llm_summary(
        self, event_id: str, *, summary: str, model: str,
        source_sha256: str, status: str = "draft",
        points: list[str] | None = None,
        profile_id: str = "", prompt_version: int = 0,
        version_id: str = "",
    ) -> None:
        await self.session.execute(
            text(
                "UPDATE events SET summary_llm = :summary, summary_model = :model, "
                "summary_at = :at, summary_source_sha256 = :sha, "
                "summary_status = :status, summary_points = :points, "
                "summary_prompt_profile = :profile, "
                "summary_prompt_version = :prompt_version, "
                "summary_active_version_id = :version_id, "
                "updated_at = :now WHERE event_id = :id"
            ),
            {
                "summary": summary, "model": model, "at": _now(),
                "sha": source_sha256, "status": status, "now": _now(),
                "id": event_id,
                "points": json.dumps(points or [], ensure_ascii=False),
                "profile": profile_id, "prompt_version": prompt_version,
                "version_id": version_id,
            },
        )

    async def event_source(self, event_id: str) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT theme, article_id, source_url FROM event_occurrences "
                    "WHERE event_id = :id ORDER BY occurrence_id LIMIT 1"
                ),
                {"id": event_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    # ---------- 研究报告 ----------
    async def list_reports(self, *, enabled_only: bool = True) -> list[dict]:
        clause = "enabled = 1" if enabled_only else "1=1"
        rows = (
            await self.session.execute(
                text(
                    f"SELECT * FROM research_reports WHERE {clause} "
                    "ORDER BY sort_order, slug"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_report(self, slug: str) -> dict | None:
        row = (
            await self.session.execute(
                text("SELECT * FROM research_reports WHERE slug = :slug"),
                {"slug": slug},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def upsert_report(
        self, *, slug: str, title: str, summary: str, category: str,
        md_path: str, html_path: str, source_dir: str,
        enabled: bool = True, sort_order: int = 100,
        category_slug: str = "",
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO research_reports "
                "(slug, title, summary, category, md_path, html_path, source_dir, "
                " category_slug, enabled, sort_order, updated_at) "
                "VALUES (:slug, :title, :summary, :category, :md_path, :html_path, "
                " :source_dir, :category_slug, :enabled, :sort_order, :now) "
                "ON CONFLICT(slug) DO UPDATE SET "
                "title=excluded.title, summary=excluded.summary, "
                "category=excluded.category, md_path=excluded.md_path, "
                "html_path=excluded.html_path, source_dir=excluded.source_dir, "
                "category_slug=excluded.category_slug, "
                "enabled=excluded.enabled, sort_order=excluded.sort_order, "
                "updated_at=excluded.updated_at"
            ),
            {
                "slug": slug, "title": title, "summary": summary,
                "category": category, "md_path": md_path,
                "html_path": html_path, "source_dir": source_dir,
                "category_slug": category_slug or source_dir,
                "enabled": int(enabled), "sort_order": sort_order,
                "now": _now(),
            },
        )

    async def replace_citations(
        self, slug: str, rows: list[dict], *, version_id: int,
    ) -> None:
        """替换指定版本的引用。

        P0-1：主键含 version_id（迁移 0021），同报告跨版本同引用不再互相覆盖。
        P1-3：meta 未提供 artifact_id 时用 COALESCE 保留既有值，避免 refresh 把
        种子脚本回写的相关件关联清空。
        """
        if version_id is None:  # pragma: no cover - 类型保护，禁止全量删除
            raise ValueError("replace_citations requires an explicit version_id")
        # 先 UPSERT 本版本引用（COALESCE 保留既有 artifact_id），再清除本版本已不存在的引用。
        # 不能直接 DELETE 再 INSERT，否则 artifact_id 会被清空（P1-3）。
        for item in rows:
            await self.session.execute(
                text(
                    "INSERT INTO report_citations "
                    "(report_slug, version_id, ref_key, title, source_url, archive_theme, "
                    " archive_id, note, quote, location, source_type, artifact_id) "
                    "VALUES (:slug, :vid, :key, :title, :url, :theme, :article, :note, "
                    " :quote, :location, :source_type, :artifact_id) "
                    "ON CONFLICT(report_slug, version_id, ref_key, source_url) DO UPDATE SET "
                    "title=excluded.title, archive_theme=excluded.archive_theme, "
                    "archive_id=excluded.archive_id, note=excluded.note, "
                    "quote=excluded.quote, location=excluded.location, "
                    "source_type=excluded.source_type, "
                    "artifact_id=COALESCE(excluded.artifact_id, report_citations.artifact_id)"
                ),
                {
                    "slug": slug, "vid": version_id, "key": item["ref_key"],
                    "title": item.get("title", ""), "url": item["source_url"],
                    "theme": item.get("archive_theme"),
                    "article": item.get("archive_id"),
                    "note": item.get("note", ""),
                    "quote": item.get("quote", ""),
                    "location": item.get("location", ""),
                    "source_type": item.get("source_type", ""),
                    "artifact_id": item.get("artifact_id"),
                },
            )
        if rows:
            urls = [item["source_url"] for item in rows]
            placeholders = ", ".join(f":url{i}" for i in range(len(urls)))
            await self.session.execute(
                text(
                    "DELETE FROM report_citations WHERE report_slug = :slug "
                    f"AND version_id = :vid AND source_url NOT IN ({placeholders})"
                ),
                {"slug": slug, "vid": version_id,
                 **{f"url{i}": url for i, url in enumerate(urls)}},
            )

    async def list_citations(self, slug: str, version_id: int | None = None) -> list[dict]:
        clause = "report_slug = :slug"
        params: dict = {"slug": slug}
        if version_id is not None:
            clause += " AND version_id = :vid"
            params["vid"] = version_id
        rows = (
            await self.session.execute(
                text(
                    f"SELECT * FROM report_citations WHERE {clause} "
                    "ORDER BY ref_key, rowid"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    # ---------- 研究报告版本与构件 ----------
    async def list_versions(self, report_slug: str) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM research_report_versions WHERE report_slug = :slug "
                    "ORDER BY sort_order, id"
                ),
                {"slug": report_slug},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_version(self, report_slug: str, version_id: int) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT * FROM research_report_versions "
                    "WHERE report_slug = :slug AND id = :vid"
                ),
                {"slug": report_slug, "vid": version_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def get_official_version(self, report_slug: str) -> dict | None:
        report = await self.get_report(report_slug)
        if report and report.get("official_version_id"):
            found = await self.get_version(report_slug, int(report["official_version_id"]))
            # P0-2：指针可能指向已 archived/draft 的版本（种子脚本旧行为或手工修正前），
            # 不能无条件信任；仅当目标仍是 official 时才采用，否则回退到状态查询。
            if found and found.get("status") == "official":
                return found
        row = (
            await self.session.execute(
                text(
                    "SELECT * FROM research_report_versions "
                    "WHERE report_slug = :slug AND status = 'official' "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"slug": report_slug},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def upsert_version(
        self, *, report_slug: str, version_label: str, status: str,
        md_path: str, html_path: str = "", summary: str = "",
        changelog: str = "", source_count: int = 0,
        created_by: str = "", sort_order: int = 0,
        set_official: bool = False,
    ) -> int:
        now = _now()

        # 若管理员已把正式版指向其他版本，刷新目录时不得把本版本重新标为 official，
        # 否则版本表里会出现两个 official。仅首次创建或显式 set_official 时允许。
        if status == "official" and not set_official:
            current = (
                await self.session.execute(
                    text(
                        "SELECT id, status FROM research_report_versions "
                        "WHERE report_slug = :slug AND version_label = :label"
                    ),
                    {"slug": report_slug, "label": version_label},
                )
            ).first()
            report_row = (
                await self.session.execute(
                    text("SELECT official_version_id FROM research_reports WHERE slug = :slug"),
                    {"slug": report_slug},
                )
            ).first()
            official_id = int(report_row[0]) if report_row and report_row[0] else 0
            if official_id and (not current or int(current[0]) != official_id):
                status = str(current[1]) if current else "draft"

        await self.session.execute(
            text(
                "INSERT INTO research_report_versions "
                "(report_slug, version_label, status, md_path, html_path, summary, "
                " changelog, source_count, created_at, published_at, created_by, sort_order) "
                "VALUES (:slug, :label, :status, :md, :html, :summary, :changelog, "
                " :count, :now, :published, :by, :order) "
                "ON CONFLICT(report_slug, version_label) DO UPDATE SET "
                "status=excluded.status, md_path=excluded.md_path, "
                "html_path=excluded.html_path, summary=excluded.summary, "
                "changelog=excluded.changelog, source_count=excluded.source_count, "
                "published_at=excluded.published_at"
                # sort_order 由管理端/种子脚本维护，refresh 不覆盖（P1-3）
            ),
            {
                "slug": report_slug, "label": version_label, "status": status,
                "md": md_path, "html": html_path, "summary": summary,
                "changelog": changelog, "count": source_count,
                "now": now, "published": now if status == "official" else "",
                "by": created_by, "order": sort_order,
            },
        )
        row = (
            await self.session.execute(
                text(
                    "SELECT id FROM research_report_versions "
                    "WHERE report_slug = :slug AND version_label = :label"
                ),
                {"slug": report_slug, "label": version_label},
            )
        ).first()
        version_id = int(row[0])
        if set_official:
            # 显式切换正式版：其余 official 降为 archived
            await self.session.execute(
                text(
                    "UPDATE research_report_versions SET status = 'archived' "
                    "WHERE report_slug = :slug AND id != :vid AND status = 'official'"
                ),
                {"slug": report_slug, "vid": version_id},
            )
            await self.session.execute(
                text(
                    "UPDATE research_report_versions SET status = 'official', "
                    "published_at = :now WHERE id = :vid"
                ),
                {"vid": version_id, "now": now},
            )
            await self.session.execute(
                text(
                    "UPDATE research_reports SET official_version_id = :vid, "
                    "md_path = :md, html_path = :html WHERE slug = :slug"
                ),
                {"vid": version_id, "md": md_path, "html": html_path, "slug": report_slug},
            )
        elif status == "official":
            # 刷新目录时仅在新报告尚未设置正式版时自动指向，
            # 避免覆盖管理员在版本表中手动切换的结果。
            await self.session.execute(
                text(
                    "UPDATE research_reports SET official_version_id = :vid, "
                    "md_path = :md, html_path = :html "
                    "WHERE slug = :slug AND COALESCE(official_version_id, 0) = 0"
                ),
                {"vid": version_id, "md": md_path, "html": html_path, "slug": report_slug},
            )
        return version_id

    async def set_official_version(self, report_slug: str, version_id: int) -> bool:
        row = await self.get_version(report_slug, version_id)
        if not row:
            return False
        await self.session.execute(
            text(
                "UPDATE research_report_versions "
                "SET status = 'archived', published_at = '' "
                "WHERE report_slug = :slug AND id != :vid AND status = 'official'"
            ),
            {"slug": report_slug, "vid": version_id},
        )
        await self.session.execute(
            text(
                "UPDATE research_report_versions SET status = 'official', "
                "published_at = :now WHERE report_slug = :slug AND id = :vid"
            ),
            {"slug": report_slug, "vid": version_id, "now": _now()},
        )
        await self.session.execute(
            text(
                "UPDATE research_reports SET official_version_id = :vid, "
                "md_path = :md, html_path = :html WHERE slug = :slug"
            ),
            {"vid": version_id, "md": row["md_path"], "html": row["html_path"], "slug": report_slug},
        )
        return True

    async def list_artifacts(self, report_slug: str, version_id: int | None = None) -> list[dict]:
        clause = "report_slug = :slug"
        params: dict = {"slug": report_slug}
        if version_id is not None:
            clause += " AND (version_id = :vid OR version_id IS NULL)"
            params["vid"] = version_id
        rows = (
            await self.session.execute(
                text(
                    f"SELECT * FROM research_artifacts WHERE {clause} "
                    "ORDER BY sort_order, id"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_artifact(self, report_slug: str, artifact_id: int) -> dict | None:
        """按主题 + 主键精确定位相关件，供安全浏览端点鉴权后读取本地文件。"""
        row = (
            await self.session.execute(
                text(
                    "SELECT * FROM research_artifacts "
                    "WHERE report_slug = :slug AND id = :id"
                ),
                {"slug": report_slug, "id": artifact_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def upsert_artifact(
        self, *, report_slug: str, kind: str, title: str,
        path: str = "", url: str = "", description: str = "",
        version_id: int | None = None, visibility: str = "authenticated",
        sort_order: int = 0, artifact_id: int | None = None,
    ) -> int:
        now = _now()
        if artifact_id:
            # 归属校验：只能更新本主题下的相关件，避免越权改其他报告
            existing = (
                await self.session.execute(
                    text("SELECT report_slug FROM research_artifacts WHERE id = :id"),
                    {"id": artifact_id},
                )
            ).first()
            if not existing or existing[0] != report_slug:
                raise LookupError(f"artifact {artifact_id} not found in {report_slug}")
            await self.session.execute(
                text(
                    "UPDATE research_artifacts SET kind=:kind, title=:title, path=:path, "
                    "url=:url, description=:description, version_id=:vid, "
                    "visibility=:vis, sort_order=:order, updated_at=:now WHERE id=:id"
                ),
                {
                    "kind": kind, "title": title, "path": path, "url": url,
                    "description": description, "vid": version_id, "vis": visibility,
                    "order": sort_order, "now": now, "id": artifact_id,
                },
            )
            return artifact_id
        result = await self.session.execute(
            text(
                "INSERT INTO research_artifacts "
                "(report_slug, version_id, kind, title, path, url, description, "
                " visibility, sort_order, updated_at) "
                "VALUES (:slug, :vid, :kind, :title, :path, :url, :description, "
                " :vis, :order, :now)"
            ),
            {
                "slug": report_slug, "vid": version_id, "kind": kind,
                "title": title, "path": path, "url": url,
                "description": description, "vis": visibility,
                "order": sort_order, "now": now,
            },
        )
        return int(result.lastrowid)

    # ---------- 研究分类与可见性 ----------
    async def list_categories(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text("SELECT * FROM research_categories ORDER BY sort_order, slug")
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_category(self, slug: str) -> dict | None:
        row = (
            await self.session.execute(
                text("SELECT * FROM research_categories WHERE slug = :slug"),
                {"slug": slug},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def upsert_category(
        self, *, slug: str, name: str, description: str = "",
        sort_order: int = 100, visibility: str | None = None,
    ) -> None:
        if visibility:
            await self.session.execute(
                text(
                    "INSERT INTO research_categories "
                    "(slug, name, description, visibility, sort_order, updated_at) "
                    "VALUES (:slug, :name, :desc, :vis, :order, :now) "
                    "ON CONFLICT(slug) DO UPDATE SET "
                    "name=excluded.name, description=excluded.description, "
                    "sort_order=excluded.sort_order, updated_at=excluded.updated_at"
                ),
                {
                    "slug": slug, "name": name, "desc": description,
                    "vis": visibility, "order": sort_order, "now": _now(),
                },
            )
        else:
            await self.session.execute(
                text(
                    "INSERT INTO research_categories "
                    "(slug, name, description, visibility, sort_order, updated_at) "
                    "VALUES (:slug, :name, :desc, 'authenticated', :order, :now) "
                    "ON CONFLICT(slug) DO UPDATE SET "
                    "name=excluded.name, description=excluded.description, "
                    "sort_order=excluded.sort_order, updated_at=excluded.updated_at"
                ),
                {
                    "slug": slug, "name": name, "desc": description,
                    "order": sort_order, "now": _now(),
                },
            )

    async def set_category_visibility(self, slug: str, visibility: str) -> bool:
        result = await self.session.execute(
            text(
                "UPDATE research_categories SET visibility = :vis, updated_at = :now "
                "WHERE slug = :slug"
            ),
            {"vis": visibility, "now": _now(), "slug": slug},
        )
        return bool(getattr(result, "rowcount", 0) > 0)

    async def set_report_visibility(self, slug: str, visibility: str) -> bool:
        result = await self.session.execute(
            text(
                "UPDATE research_reports SET visibility = :vis, updated_at = :now "
                "WHERE slug = :slug"
            ),
            {"vis": visibility, "now": _now(), "slug": slug},
        )
        return bool(getattr(result, "rowcount", 0) > 0)

    async def list_reports_by_category(self, slug: str) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM research_reports WHERE category_slug = :slug "
                    "ORDER BY sort_order, slug"
                ),
                {"slug": slug},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    # ---------- 单份材料可见性 ----------
    async def get_material_visibility(self, theme: str, article_id: int) -> dict:
        row = (
            await self.session.execute(
                text(
                    "SELECT theme, article_id, visibility, visibility_note, "
                    "allowed_users, updated_at, updated_by "
                    "FROM material_visibility WHERE theme=:theme AND article_id=:article_id"
                ),
                {"theme": theme, "article_id": article_id},
            )
        ).first()
        return dict(row._mapping) if row else {}

    async def set_material_visibility(
        self, *, theme: str, article_id: int, visibility: str,
        note: str = "", allowed_users: list[str] | None = None,
        updated_by: str = "",
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO material_visibility "
                "(theme, article_id, visibility, visibility_note, allowed_users, "
                "updated_at, updated_by) VALUES (:theme, :article_id, :visibility, "
                ":note, :users, :now, :by) "
                "ON CONFLICT(theme, article_id) DO UPDATE SET "
                "visibility=excluded.visibility, visibility_note=excluded.visibility_note, "
                "allowed_users=excluded.allowed_users, updated_at=excluded.updated_at, "
                "updated_by=excluded.updated_by"
            ),
            {
                "theme": theme, "article_id": article_id, "visibility": visibility,
                "note": note, "users": json.dumps(allowed_users or [], ensure_ascii=False),
                "now": _now(), "by": updated_by,
            },
        )

    async def patch_material_visibility(
        self, *, theme: str, article_id: int, updated_by: str,
        visibility: str | None = None,
        note: str | None = None,
        user_ids: list[str] | None = None,
        overwrite_users: bool = False,
    ) -> None:
        """字段级更新：未传入的字段保持原值；用户默认合并，显式勾选才覆盖。"""
        existing = await self.get_material_visibility(theme, article_id)
        current_visibility = existing.get("visibility") or "public"
        current_note = existing.get("visibility_note") or ""
        current_users: list[str] = []
        try:
            parsed = json.loads(existing.get("allowed_users") or "[]")
            if isinstance(parsed, list):
                current_users = [str(item) for item in parsed]
        except (TypeError, ValueError):
            current_users = []
        if user_ids is None:
            final_users = list(current_users)
        elif overwrite_users:
            final_users = list(user_ids)
        else:
            final_users = list(dict.fromkeys([*current_users, *user_ids]))
        await self.set_material_visibility(
            theme=theme, article_id=article_id,
            visibility=visibility or current_visibility,
            note=note if note is not None else current_note,
            allowed_users=final_users, updated_by=updated_by,
        )

    async def apply_theme_visibility(
        self, *, theme: str, article_ids: list[int], visibility: str,
        note: str | None, user_ids: list[str] | None,
        overwrite_users: bool, updated_by: str,
    ) -> int:
        rows = (
            await self.session.execute(
                text(
                    "SELECT article_id, allowed_users FROM material_visibility "
                    "WHERE theme=:theme"
                ),
                {"theme": theme},
            )
        ).fetchall()
        existing: dict[int, list[str]] = {}
        for row in rows:
            try:
                parsed = json.loads(row[1] or "[]")
            except (TypeError, ValueError):
                parsed = []
            existing[int(row[0])] = (
                [str(item) for item in parsed] if isinstance(parsed, list) else []
            )
        now = _now()
        for article_id in article_ids:
            current_users = existing.get(article_id, [])
            if user_ids is None:
                final_users = current_users
            elif overwrite_users:
                final_users = list(user_ids)
            else:
                final_users = list(dict.fromkeys([*current_users, *user_ids]))
            await self.session.execute(
                text(
                    "INSERT INTO material_visibility "
                    "(theme, article_id, visibility, visibility_note, allowed_users, "
                    "updated_at, updated_by) VALUES (:theme, :id, :vis, :note, :users, "
                    ":now, :by) ON CONFLICT(theme, article_id) DO UPDATE SET "
                    "visibility=excluded.visibility, "
                    "visibility_note=excluded.visibility_note, "
                    "allowed_users=excluded.allowed_users, "
                    "updated_at=excluded.updated_at, updated_by=excluded.updated_by"
                ),
                {
                    "theme": theme, "id": article_id, "vis": visibility,
                    "note": note or "", "users": json.dumps(final_users, ensure_ascii=False),
                    "now": now, "by": updated_by,
                },
            )
        return len(article_ids)

    async def list_material_visibility(
        self, *, theme: str = "", visibility: str = "", limit: int = 100
    ) -> list[dict]:
        clauses = ["1=1"]
        params: dict = {"limit": limit}
        if theme:
            clauses.append("theme = :theme")
            params["theme"] = theme
        if visibility:
            clauses.append("visibility = :visibility")
            params["visibility"] = visibility
        rows = (
            await self.session.execute(
                text(
                    "SELECT theme, article_id, visibility, visibility_note, "
                    "allowed_users, updated_at, updated_by FROM material_visibility "
                    "WHERE " + " AND ".join(clauses) +
                    " ORDER BY updated_at DESC, theme, article_id LIMIT :limit"
                ),
                params,
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def list_users(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT user_id, username, role FROM users "
                    "WHERE disabled=0 ORDER BY role, username"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    # ---------- 主题级可见性 ----------
    async def get_theme_visibility(self, theme: str) -> dict:
        row = (
            await self.session.execute(
                text(
                    "SELECT theme, visible, visibility_note, updated_at, updated_by "
                    "FROM theme_visibility WHERE theme=:theme"
                ),
                {"theme": theme},
            )
        ).first()
        return dict(row._mapping) if row else {}

    async def set_theme_visibility(
        self, *, theme: str, visible: bool, note: str = "", updated_by: str = ""
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO theme_visibility "
                "(theme, visible, visibility_note, updated_at, updated_by) "
                "VALUES (:theme, :visible, :note, :now, :by) "
                "ON CONFLICT(theme) DO UPDATE SET "
                "visible=excluded.visible, visibility_note=excluded.visibility_note, "
                "updated_at=excluded.updated_at, updated_by=excluded.updated_by"
            ),
            {
                "theme": theme, "visible": 1 if visible else 0, "note": note,
                "now": _now(), "by": updated_by,
            },
        )

    async def list_theme_visibility(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT theme, visible, visibility_note, updated_at, updated_by "
                    "FROM theme_visibility ORDER BY theme"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    # ---------- 史料反馈 ----------
    async def create_feedback(
        self, item: dict, attachments: list[dict]
    ) -> None:
        await self.session.execute(
            text(
                "INSERT INTO feedback_submissions ("
                "submission_id, user_id, username, created_at, updated_at, "
                "target_type, target_id, target_theme, target_title, target_url, "
                "category, summary, detail, proposed_value, evidence_quote, status, "
                "handler_note"
                ") VALUES ("
                ":submission_id, :user_id, :username, :created_at, :updated_at, "
                ":target_type, :target_id, :target_theme, :target_title, :target_url, "
                ":category, :summary, :detail, :proposed_value, :evidence_quote, "
                "'submitted', ''"
                ")"
            ),
            item,
        )
        for attachment in attachments:
            await self.session.execute(
                text(
                    "INSERT INTO feedback_attachments ("
                    "attachment_id, submission_id, kind, original_name, stored_name, "
                    "content_type, size, sha256, url, created_at"
                    ") VALUES ("
                    ":attachment_id, :submission_id, :kind, :original_name, :stored_name, "
                    ":content_type, :size, :sha256, :url, :created_at"
                    ")"
                ),
                attachment,
            )

    async def list_feedback(
        self, *, user_id: str = "", status: str = "", target_type: str = "",
        category: str = "", limit: int = 50, offset: int = 0
    ) -> tuple[list[dict], int]:
        conditions = ["1=1"]
        params: dict = {"limit": limit, "offset": offset}
        if user_id:
            conditions.append("user_id = :user_id")
            params["user_id"] = user_id
        if status:
            conditions.append("status = :status")
            params["status"] = status
        if target_type:
            conditions.append("target_type = :target_type")
            params["target_type"] = target_type
        if category:
            conditions.append("category = :category")
            params["category"] = category
        where = " AND ".join(conditions)
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM feedback_submissions WHERE " + where +
                    " ORDER BY created_at DESC LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).fetchall()
        total = int(
            (
                await self.session.execute(
                    text(
                        "SELECT COUNT(*) FROM feedback_submissions WHERE " + where
                    ),
                    params,
                )
            ).scalar()
        )
        return [dict(row._mapping) for row in rows], total

    async def get_feedback(self, submission_id: str) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT * FROM feedback_submissions WHERE submission_id=:id"
                ),
                {"id": submission_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def get_feedback_attachments(self, submission_id: str) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM feedback_attachments WHERE submission_id=:id "
                    "ORDER BY created_at, attachment_id"
                ),
                {"id": submission_id},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def get_feedback_attachment(self, attachment_id: str) -> dict | None:
        row = (
            await self.session.execute(
                text(
                    "SELECT * FROM feedback_attachments WHERE attachment_id=:id"
                ),
                {"id": attachment_id},
            )
        ).first()
        return dict(row._mapping) if row else None

    async def update_feedback_status(
        self, *, submission_id: str, status: str, handler: str = "",
        note: str = "", review_item_id: str | None = None
    ) -> bool:
        result = await self.session.execute(
            text(
                "UPDATE feedback_submissions SET status=:status, updated_at=:now, "
                "handled_by=:handler, handled_at=:now, handler_note=:note, "
                "review_item_id=COALESCE(:review_id, review_item_id) "
                "WHERE submission_id=:id"
            ),
            {
                "status": status, "now": _now(), "handler": handler,
                "note": note, "review_id": review_item_id, "id": submission_id,
            },
        )
        return bool(getattr(result, "rowcount", 0) > 0)

    async def withdraw_feedback(self, submission_id: str, user_id: str) -> bool:
        result = await self.session.execute(
            text(
                "UPDATE feedback_submissions SET status='withdrawn', "
                "updated_at=:now, withdrawn_at=:now "
                "WHERE submission_id=:id AND user_id=:user_id "
                "AND status IN ('submitted', 'reviewing', 'needs_info')"
            ),
            {"now": _now(), "id": submission_id, "user_id": user_id},
        )
        return bool(getattr(result, "rowcount", 0) > 0)

    # ---------- 摘要 prompt profile 与版本 ----------
    async def list_prompt_profiles(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM prompt_profiles WHERE status='active' "
                    "ORDER BY domain DESC, profile_id"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def list_prompt_profile_rules(self) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM prompt_profile_rules WHERE enabled=1 "
                    "ORDER BY priority DESC, theme, category"
                )
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def summary_targets(self) -> dict:
        themes = (
            await self.session.execute(
                text(
                    "SELECT s.theme, s.name, s.db_path, "
                    "(SELECT COUNT(*) FROM event_occurrences o WHERE o.theme=s.theme) AS documents "
                    "FROM source_themes s WHERE s.enabled=1 ORDER BY s.theme"
                )
            )
        ).fetchall()
        models = (
            await self.session.execute(
                text(
                    "SELECT summary_model AS model, COUNT(*) AS count FROM events "
                    "WHERE summary_llm IS NOT NULL AND summary_model IS NOT NULL "
                    "GROUP BY summary_model ORDER BY count DESC, summary_model"
                )
            )
        ).fetchall()
        return {
            "themes": [dict(row._mapping) for row in themes],
            "models": [dict(row._mapping) for row in models],
        }

    async def save_summary_version(
        self, *, event_id: str, profile_id: str, prompt_version: int,
        provider: str, model: str, summary: str, points: list[str],
        structured: dict, source_sha256: str, run_id: str,
        created_by: str, version_id: str,
    ) -> str:
        await self.session.execute(
            text(
                "INSERT INTO summary_versions "
                "(version_id, event_id, profile_id, prompt_version, provider, model, "
                "summary, points, structured, source_sha256, status, run_id, "
                "created_by, created_at) VALUES "
                "(:version_id, :event_id, :profile_id, :prompt_version, :provider, "
                ":model, :summary, :points, :structured, :source_sha256, 'archived', "
                ":run_id, :created_by, :now)"
            ),
            {
                "version_id": version_id, "event_id": event_id,
                "profile_id": profile_id, "prompt_version": prompt_version,
                "provider": provider, "model": model, "summary": summary,
                "points": json.dumps(points, ensure_ascii=False),
                "structured": json.dumps(structured, ensure_ascii=False),
                "source_sha256": source_sha256, "run_id": run_id,
                "created_by": created_by, "now": _now(),
            },
        )
        return version_id

    async def list_summary_versions(self, event_id: str) -> list[dict]:
        rows = (
            await self.session.execute(
                text(
                    "SELECT * FROM summary_versions WHERE event_id=:id "
                    "ORDER BY created_at DESC"
                ),
                {"id": event_id},
            )
        ).fetchall()
        return [dict(row._mapping) for row in rows]

    async def activate_summary_version(self, version_id: str, actor: str) -> dict | None:
        row = (
            await self.session.execute(
                text("SELECT * FROM summary_versions WHERE version_id=:id"),
                {"id": version_id},
            )
        ).first()
        if not row:
            return None
        item = dict(row._mapping)
        await self.save_llm_summary(
            item["event_id"], summary=item["summary"], model=item["model"],
            source_sha256=item["source_sha256"], status="draft",
            points=json.loads(item["points"] or "[]"),
            profile_id=item["profile_id"],
            prompt_version=int(item["prompt_version"] or 0),
            version_id=version_id,
        )
        await self.session.execute(
            text("UPDATE summary_versions SET status='active' WHERE version_id=:id"),
            {"id": version_id},
        )
        await self.session.execute(
            text(
                "UPDATE summary_versions SET status='archived' "
                "WHERE event_id=:event AND version_id<>:id"
            ),
            {"event": item["event_id"], "id": version_id},
        )
        return item
