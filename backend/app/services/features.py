"""功能开关与资料访问日志服务（系统控制面）。

设计要点
--------
* 单一事实来源：``feature_flags`` 表同时驱动后端鉴权与前端导航，
  管理员改配置即时生效，无需改代码或重编译前端。
* 表访问使用原生 sqlite3（同步、短事务），避免与异步 ORM 会话互相嵌套；
  开关读取带 TTL 缓存，写入后立即失效。
* 公开模块只允许出现在 ``app`` 组且 ``required_role=viewer`` 的模块上，
  防止把 editor / admin 能力误开放给匿名用户。
* ``locked`` 模块（如 ``/file`` 附件端点）不允许被隐藏或取消公开，
  以保证 browser 兼容契约与正文图片可用性不被误配置破坏。
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator

from ..config import get_settings

# --------------------------------------------------------------------------
# 默认模块清单：新增功能只需在此追加一行 / 或在管理页新增记录
# --------------------------------------------------------------------------
MODULE_DEFS: list[dict[str, Any]] = [
    # ---- 应用功能 ----
    dict(module_key="search", label="资料检索", module_group="archive", path="/search",
         icon="search", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=10, description="跨主题全文检索、筛选与分页"),
    dict(module_key="article", label="资料详情", module_group="archive", path="",
         icon="article", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=11, description="文档正文、附件与原始链接"),
    dict(module_key="events", label="事件时间轴", module_group="archive", path="/events",
         icon="event", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=20, description="规范事件、系列、时间轴与关联"),
    dict(module_key="persons", label="人物索引", module_group="archive", path="/persons",
         icon="person", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=30, description="人物档案与人物事件时间线"),
    dict(module_key="roster", label="名册查询", module_group="archive", path="",
         icon="badge", visible=1, public=0, required_role="viewer", log_access=1,
         locked=0, sort_order=31, description="教工名册与部门变更轨迹"),
    dict(module_key="graph", label="关系图谱", module_group="archive", path="/graph",
         icon="hub", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=40, description="中心节点局部子图"),
    dict(module_key="feedback", label="史料反馈", module_group="archive",
         path="/me/feedback", icon="feedback", visible=1, public=0,
         required_role="viewer", log_access=1, locked=0, sort_order=90,
         description="提交史料校正与补充意见，查看个人提交记录"),
    dict(module_key="review", label="复核工作台", module_group="admin", path="/review",
         icon="fact_check", visible=1, public=0, required_role="editor", log_access=1,
         locked=0, sort_order=50, description="抽取复核、人工裁决与导出"),
    dict(module_key="export", label="数据导出", module_group="admin", path="",
         icon="download", visible=1, public=0, required_role="editor", log_access=1,
         locked=0, sort_order=51, description="CSV / JSONL 导出"),
    dict(module_key="appearance", label="外观设置", module_group="admin",
         path="/appearance", icon="palette", visible=1, public=0,
         required_role="viewer", log_access=0, locked=0, sort_order=70,
         description="阅读主题选择与正文预览，偏好保存在本机"),
    # 附件端点：browser 兼容契约 + <img> 无令牌请求，必须始终公开
    dict(module_key="file", label="附件与图片", module_group="archive", path="",
         icon="image", visible=1, public=1, required_role="viewer", log_access=1,
         locked=1, sort_order=60,
         description="受保护不可关闭：HTML 正文图片由浏览器直连，无法携带 JWT"),
    # ---- 研究报告：原始资料的研究过程与结果，条目由报告注册表动态提供 ----
    dict(module_key="reports", label="全部报告", module_group="research", path="/reports",
         icon="menu_book", visible=1, public=1, required_role="viewer", log_access=1,
         locked=0, sort_order=10,
         description="时代背景、建设与管理等研究文档，引用可回链原始资料"),
    # ---- 管理功能 ----
    dict(module_key="admin_sync", label="同步与对账", module_group="admin", path="/admin",
         icon="sync", visible=1, public=0, required_role="admin", log_access=0,
         locked=0, sort_order=100, description="主题注册、增量同步、一致性对账"),
    dict(module_key="admin_features", label="功能开关", module_group="admin",
         path="/admin/features", icon="tune", visible=1, public=0,
         required_role="admin", log_access=0, locked=1, sort_order=110,
         description="受保护不可隐藏：关闭后管理员将无法重新开启其他模块"),
    dict(module_key="admin_access", label="访问日志", module_group="admin",
         path="/admin/access", icon="insights", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=120,
         description="资料访问日志查询与可视化统计"),
    dict(module_key="admin_llm", label="模型与摘要", module_group="admin",
         path="/admin/llm", icon="smart_toy", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=130,
         description="LLM 后端配置、摘要预览与批量生成"),
    dict(module_key="admin_research", label="研究报告管理", module_group="admin",
         path="/admin/research", icon="menu_book", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=140,
         description="研究分类与报告的可见性控制、刷新与注册"),
    dict(module_key="admin_security", label="安全与反爬", module_group="admin",
         path="/admin/security", icon="shield", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=150,
         description="IP 封禁、下载熔断状态与防护配置"),
    dict(module_key="admin_coverage", label="摘要覆盖看板", module_group="admin",
         path="/admin/summary-coverage", icon="pie_chart", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=160,
         description="按主题与模型查看摘要提取覆盖情况"),
    dict(module_key="admin_materials", label="材料可见性", module_group="admin",
         path="/admin/materials", icon="lock", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=170,
         description="查看材料结构并控制单份材料可见性"),
    dict(module_key="admin_feedback", label="反馈管理", module_group="admin",
         path="/admin/feedback", icon="feedback", visible=1, public=0,
         required_role="admin", log_access=1, locked=0, sort_order=190,
         description="统一查看与处理史料反馈"),
    dict(module_key="admin_users", label="用户管理", module_group="admin",
         path="/admin/users", icon="people", visible=1, public=0,
         required_role="admin", log_access=0, locked=0, sort_order=180,
         description="创建与管理用户账号、角色与会话"),
]

ROLE_ORDER = {"anonymous": -1, "viewer": 0, "editor": 1, "admin": 2}

# --------------------------------------------------------------------------
# 请求路径 → 模块键。显式排除的端点不参与开关控制（否则会自锁或递归）。
# --------------------------------------------------------------------------
_PATH_RULES: list[tuple[re.Pattern[str], str | None]] = [
    (re.compile(r"^/$"), None),
    (re.compile(r"^/docs|^/openapi\.json|^/redoc|^/assets/|^/favicon"), None),
    (re.compile(r"^/api/v1/health$"), None),
    (re.compile(r"^/api/v1/features$"), None),
    (re.compile(r"^/api/v1/auth/"), None),
    (re.compile(r"^/api/v1/admin/feedback"), "admin_feedback"),
    (re.compile(r"^/api/v1/admin/materials"), "admin_materials"),
    (re.compile(r"^/api/v1/feedback"), "feedback"),
    (re.compile(r"^/api/v1/admin/users"), "admin_users"),
    (re.compile(r"^/api/v1/admin/features"), "admin_features"),
    (re.compile(r"^/api/v1/admin/access-"), "admin_access"),
    (re.compile(r"^/api/v1/admin/"), "admin_sync"),
    (re.compile(r"^/api/v1/sync/|^/api/v1/themes/"), "admin_sync"),
    (re.compile(r"^/api/v1/reports"), "reports"),
    (re.compile(r"^/api/v1/review|^/api/v1/export"), "review"),
    (re.compile(r"^/api/v1/events|^/api/v1/timeline|^/api/v1/series|^/api/v1/relations"), "events"),
    (re.compile(r"^/api/v1/persons"), "persons"),
    (re.compile(r"^/api/v1/roster"), "roster"),
    (re.compile(r"^/api/v1/graph"), "graph"),
    (re.compile(r"^/api/v1/timeline"), "events"),
    (re.compile(r"^/api/search"), "search"),
    (re.compile(r"^/api/publishers|^/api/themes"), "search"),
    (re.compile(r"^/api/article/"), "article"),
    (re.compile(r"^/file/"), "file"),
]

# 这些路径即使命中模块也不写访问日志，避免统计接口自我膨胀
_NO_LOG_PATHS = (
    "/api/v1/admin/access-logs",
    "/api/v1/admin/access-stats",
    "/api/v1/features",
    "/api/v1/health",
)


class FeatureService:
    """功能开关 / 访问日志的数据访问层（进程内单例）。"""

    _instance: "FeatureService | None" = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._cache: list[dict[str, Any]] | None = None
        self._cache_at = 0.0
        self._cache_ttl = 2.0
        self._lock = threading.Lock()

    @classmethod
    def instance(cls) -> "FeatureService":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    # ---------- 连接 ----------
    @staticmethod
    def _connect() -> sqlite3.Connection:
        path = get_settings().knowledge_db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path.as_posix(), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        """短事务上下文：sqlite3 的 ``with conn`` 只提交不关闭，这里显式关闭。"""
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------- 初始化 ----------
    def _ensure_tables(self, conn: sqlite3.Connection) -> None:
        """容错：未执行 Alembic 时也能自举（正常路径由 0003 迁移建表）。"""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS feature_flags (
              module_key TEXT PRIMARY KEY, label TEXT NOT NULL,
              module_group TEXT NOT NULL DEFAULT 'app', path TEXT NOT NULL DEFAULT '',
              icon TEXT NOT NULL DEFAULT '', visible INTEGER NOT NULL DEFAULT 1,
              public INTEGER NOT NULL DEFAULT 0,
              required_role TEXT NOT NULL DEFAULT 'viewer',
              log_access INTEGER NOT NULL DEFAULT 1, locked INTEGER NOT NULL DEFAULT 0,
              sort_order INTEGER NOT NULL DEFAULT 100, description TEXT,
              updated_by TEXT, updated_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS resource_access_logs (
              log_id TEXT PRIMARY KEY, user_id TEXT, username TEXT,
              module_key TEXT NOT NULL, path TEXT, method TEXT, status_code INTEGER,
              ip TEXT, user_agent TEXT, target TEXT,
              is_anonymous INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_access_created "
            "ON resource_access_logs(created_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_access_module "
            "ON resource_access_logs(module_key, created_at)"
        )

    def ensure_defaults(self) -> None:
        """幂等补齐默认模块；新增模块版本升级后会自动出现在管理页。"""
        with self._session() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            self._ensure_tables(conn)
            for item in MODULE_DEFS:
                # 版本升级时同步结构性字段（分组/路径/图标/排序），
                # 但保留管理员设置的 visible/public/required_role/log_access。
                conn.execute(
                    """
                    INSERT INTO feature_flags
                      (module_key, label, module_group, path, icon, visible, public,
                       required_role, log_access, locked, sort_order, description,
                       updated_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(module_key) DO UPDATE SET
                      label = excluded.label,
                      module_group = excluded.module_group,
                      path = excluded.path,
                      icon = excluded.icon,
                      locked = excluded.locked,
                      sort_order = excluded.sort_order,
                      description = excluded.description
                    """,
                    (
                        item["module_key"], item["label"], item["module_group"],
                        item["path"], item["icon"], item["visible"], item["public"],
                        item["required_role"], item["log_access"], item["locked"],
                        item["sort_order"], item["description"], "system",
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )

    # ---------- 读取 ----------
    def _read_all(self) -> list[dict[str, Any]]:
        """只读加载开关表；仅在表缺失时自举默认配置。

        默认模块已由 lifespan 启动时落库，读取路径绝不再执行 UPSERT。
        此前 get_all() 每次缓存过期（2 秒）都重写 17 行，与并发写入争抢
        SQLite 写锁，曾触发 ASGI 500 ``database is locked``。
        """
        sql = (
            "SELECT * FROM feature_flags "
            "ORDER BY module_group, sort_order, module_key"
        )
        try:
            with self._session() as conn:
                return [dict(row) for row in conn.execute(sql).fetchall()]
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
        # 兼容未走 lifespan 的调用方（如直接实例化服务的脚本）
        self.ensure_defaults()
        with self._session() as conn:
            return [dict(row) for row in conn.execute(sql).fetchall()]

    def get_all(self, *, force: bool = False) -> list[dict[str, Any]]:
        now = datetime.now().timestamp()
        # 查库也持锁，避免缓存过期瞬间多线程同时击穿到 SQLite
        with self._lock:
            if (
                not force
                and self._cache is not None
                and now - self._cache_at < self._cache_ttl
            ):
                return [dict(row) for row in self._cache]
            items = self._read_all()
            if not items:
                self.ensure_defaults()
                items = self._read_all()
            self._cache = [dict(row) for row in items]
            self._cache_at = now
        return items

    def invalidate(self) -> None:
        with self._lock:
            self._cache = None
            self._cache_at = 0.0

    def get(self, module_key: str) -> dict[str, Any] | None:
        for item in self.get_all():
            if item["module_key"] == module_key:
                return item
        return None

    @staticmethod
    def resolve(path: str) -> str | None:
        for pattern, module_key in _PATH_RULES:
            if pattern.match(path):
                return module_key
        return None

    def visible_for(self, role: str) -> list[dict[str, Any]]:
        """返回导航可用模块：匿名仅公开模块；登录用户按角色层级过滤。"""
        level = ROLE_ORDER.get(role, -1)
        result = []
        for item in self.get_all():
            if not item["visible"]:
                continue
            required = ROLE_ORDER.get(item["required_role"], 0)
            if item["public"] or level >= required:
                result.append(item)
        return result

    # ---------- 写入 ----------
    def update(self, updates: list[dict[str, Any]], updated_by: str) -> list[dict[str, Any]]:
        """批量更新开关；返回更新后的完整清单。非法配置直接抛 ValueError。"""
        current = {item["module_key"]: item for item in self.get_all(force=True)}
        allowed_fields = {"visible", "public", "log_access", "required_role", "sort_order"}
        now = datetime.now().isoformat(timespec="seconds")
        with self._session() as conn:
            for change in updates:
                key = str(change.get("module_key") or "")
                if key not in current:
                    raise ValueError(f"未知模块：{key}")
                old = current[key]
                merged = dict(old)
                for field in allowed_fields:
                    if field in change:
                        merged[field] = change[field]
                merged["visible"] = int(bool(merged["visible"]))
                merged["public"] = int(bool(merged["public"]))
                merged["log_access"] = int(bool(merged["log_access"]))
                merged["sort_order"] = int(merged["sort_order"])
                role = str(merged["required_role"])
                if role not in ROLE_ORDER or role == "anonymous":
                    raise ValueError(f"非法角色：{role}")
                if old["locked"]:
                    if not merged["visible"]:
                        raise ValueError(
                            f"模块「{old['label']}」为受保护模块，不可隐藏（否则无法恢复）"
                        )
                    if old["public"] and not merged["public"]:
                        raise ValueError(
                            f"模块「{old['label']}」为受保护模块，不可取消免登录公开"
                        )
                    if role != old["required_role"]:
                        raise ValueError("受保护模块不可修改所需角色")
                # 用「原有角色」判断，禁止同一次请求把高权限模块降为 viewer 再公开
                if merged["public"] and (
                    old["module_group"] not in ("archive", "research", "app")
                    or old["required_role"] != "viewer"
                    or key in {"review", "export"}
                ):
                    raise ValueError(
                        "仅「应用功能」中原本要求为 viewer 的模块可设为免登录公开"
                    )
                conn.execute(
                    """
                    UPDATE feature_flags
                       SET visible=?, public=?, log_access=?, required_role=?,
                           sort_order=?, updated_by=?, updated_at=?
                     WHERE module_key=?
                    """,
                    (
                        merged["visible"], merged["public"], merged["log_access"],
                        role, merged["sort_order"], updated_by, now, key,
                    ),
                )
        self.invalidate()
        return self.get_all(force=True)

    def reset_defaults(self, updated_by: str) -> list[dict[str, Any]]:
        """恢复出厂模块配置（仅作用于开关表，不触碰任何归档或事件数据）。"""
        now = datetime.now().isoformat(timespec="seconds")
        keys = {item["module_key"] for item in MODULE_DEFS}
        with self._session() as conn:
            placeholders = ",".join("?" for _ in keys)
            conn.execute(
                f"DELETE FROM feature_flags WHERE module_key NOT IN ({placeholders})",
                list(keys),
            )
            for item in MODULE_DEFS:
                conn.execute(
                    """
                    UPDATE feature_flags
                       SET label=?, module_group=?, path=?, icon=?, visible=?,
                           public=?, required_role=?, log_access=?, locked=?,
                           sort_order=?, description=?, updated_by=?, updated_at=?
                     WHERE module_key=?
                    """,
                    (
                        item["label"], item["module_group"], item["path"], item["icon"],
                        item["visible"], item["public"], item["required_role"],
                        item["log_access"], item["locked"], item["sort_order"],
                        item["description"], updated_by, now, item["module_key"],
                    ),
                )
        self.ensure_defaults()
        self.invalidate()
        return self.get_all(force=True)

    # ---------- 访问日志 ----------
    def log_access(
        self,
        *,
        module_key: str,
        path: str,
        method: str,
        status_code: int,
        ip: str,
        user_agent: str,
        target: str,
        user_id: str | None,
        username: str,
        is_anonymous: int,
    ) -> None:
        with self._session() as conn:
            conn.execute(
                """
                INSERT INTO resource_access_logs
                  (log_id, user_id, username, module_key, path, method, status_code,
                   ip, user_agent, target, is_anonymous, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex, user_id, username, module_key, path, method,
                    status_code, ip, user_agent[:300], target[:500], is_anonymous,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )

    def prune(self, keep_days: int) -> int:
        """按保留天数清理访问日志，返回删除行数。"""
        cutoff = (
            datetime.now() - timedelta(days=max(1, keep_days))
        ).isoformat(timespec="seconds")
        with self._session() as conn:
            removed = conn.execute(
                "DELETE FROM resource_access_logs WHERE created_at < ?", (cutoff,)
            ).rowcount
        return int(removed)

    @staticmethod
    def should_log(path: str, flag: dict[str, Any] | None) -> bool:
        if flag is None or not flag.get("log_access"):
            return False
        return not path.startswith(_NO_LOG_PATHS)

    # ---------- 日志查询与统计 ----------
    def access_logs(
        self,
        *,
        page: int = 1,
        size: int = 20,
        module: str = "",
        status: str = "",
        keyword: str = "",
        anonymous: str = "",
    ) -> dict[str, Any]:
        where, params = ["1=1"], []
        if module:
            where.append("module_key = ?")
            params.append(module)
        if status:
            where.append("status_code = ?")
            params.append(int(status))
        if keyword:
            where.append("(path LIKE ? OR target LIKE ? OR username LIKE ?)")
            params.extend([f"%{keyword}%"] * 3)
        if anonymous in ("0", "1"):
            where.append("is_anonymous = ?")
            params.append(int(anonymous))
        clause = " AND ".join(where)
        size = max(1, min(100, size))
        page = max(1, page)
        with self._session() as conn:
            total = conn.execute(
                f"SELECT COUNT(*) FROM resource_access_logs WHERE {clause}", params
            ).fetchone()[0]
            rows = conn.execute(
                f"""SELECT * FROM resource_access_logs WHERE {clause}
                    ORDER BY created_at DESC, log_id DESC LIMIT ? OFFSET ?""",
                [*params, size, (page - 1) * size],
            ).fetchall()
        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "page": page,
            "size": size,
            "pages": (total + size - 1) // size,
        }

    def access_stats(self, days: int = 14) -> dict[str, Any]:
        days = max(1, min(90, days))
        since = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        with self._session() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM resource_access_logs WHERE substr(created_at,1,10) >= ?",
                (since,),
            ).fetchone()[0]
            trend_rows = conn.execute(
                """SELECT substr(created_at,1,10) AS d, COUNT(*) AS c,
                          SUM(CASE WHEN is_anonymous=1 THEN 1 ELSE 0 END) AS anon
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ?
                    GROUP BY d ORDER BY d""",
                (since,),
            ).fetchall()
            by_module = [dict(r) for r in conn.execute(
                """SELECT module_key, COUNT(*) AS count
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ?
                    GROUP BY module_key ORDER BY count DESC""",
                (since,),
            ).fetchall()]
            by_status = [dict(r) for r in conn.execute(
                """SELECT status_code, COUNT(*) AS count
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ?
                    GROUP BY status_code ORDER BY count DESC""",
                (since,),
            ).fetchall()]
            top_targets = [dict(r) for r in conn.execute(
                """SELECT target, module_key, COUNT(*) AS count
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ? AND target <> ''
                    GROUP BY target, module_key ORDER BY count DESC LIMIT 10""",
                (since,),
            ).fetchall()]
            hourly = [dict(r) for r in conn.execute(
                """SELECT substr(created_at,12,2) AS hour, COUNT(*) AS count
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ?
                    GROUP BY hour ORDER BY hour""",
                (since,),
            ).fetchall()]
            top_users = [dict(r) for r in conn.execute(
                """SELECT CASE WHEN is_anonymous=1 THEN '匿名访客' ELSE username END AS name,
                          COUNT(*) AS count
                     FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ?
                    GROUP BY name ORDER BY count DESC LIMIT 10""",
                (since,),
            ).fetchall()]
            anonymous_count = conn.execute(
                """SELECT COUNT(*) FROM resource_access_logs
                    WHERE substr(created_at,1,10) >= ? AND is_anonymous=1""",
                (since,),
            ).fetchone()[0]

        trend_map = {r["d"]: r for r in trend_rows}
        trend = []
        for offset in range(days):
            day = (datetime.now() - timedelta(days=days - 1 - offset)).strftime("%Y-%m-%d")
            row = trend_map.get(day)
            count = int(row["c"]) if row else 0
            anon = int(row["anon"] or 0) if row else 0
            trend.append({
                "date": day,
                "count": count,
                "anonymous": anon,
                "logged_in": count - anon,
            })

        hour_map = {int(r["hour"]): int(r["count"]) for r in hourly if r["hour"]}
        labels = {item["module_key"]: item["label"] for item in self.get_all()}
        for row in by_module:
            row["label"] = labels.get(row["module_key"], row["module_key"])

        return {
            "days": days,
            "since": since,
            "total": total,
            "anonymous": anonymous_count,
            "logged_in": total - anonymous_count,
            "trend": trend,
            "by_module": by_module,
            "by_status": by_status,
            "top_targets": top_targets,
            "hourly": [{"hour": h, "count": hour_map.get(h, 0)} for h in range(24)],
            "top_users": top_users,
        }


def extract_target(path: str, module_key: str) -> str:
    """从资料类请求路径中提取可读目标，用于 Top 资料排行。"""
    from urllib.parse import unquote

    try:
        parts = [p for p in path.split("?")[0].split("/") if p]
        if module_key == "article" and len(parts) >= 4:
            return f"{unquote(parts[2])} / {unquote(parts[3])}"
        if module_key == "file" and len(parts) >= 3:
            return unquote(parts[-1])
        if module_key in ("events", "persons", "graph") and len(parts) >= 4:
            return unquote(parts[-1])
        if module_key == "search":
            return ""
    except Exception:
        return ""
    return ""


def decode_identity(request: Any) -> tuple[str | None, str, int]:
    """尽力从 Authorization 解析身份，不校验撤销状态（中间件日志用途）。"""
    from ..security import decode_access_token

    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None, "", 1
    payload = decode_access_token(header[7:].strip())
    if not payload or not payload.get("sub"):
        return None, "", 1
    user_id = str(payload.get("sub"))
    username = str(payload.get("username") or "")
    return user_id, username, 0


# 供测试与脚本做配置快照，避免把 entire service 暴露给 API 层
def as_public(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "module_key": item["module_key"],
        "label": item["label"],
        "group": item["module_group"],
        "path": item["path"],
        "icon": item["icon"],
        "visible": bool(item["visible"]),
        "public": bool(item["public"]),
        "required_role": item["required_role"],
        "log_access": bool(item["log_access"]),
        "locked": bool(item["locked"]),
        "sort_order": item["sort_order"],
        "description": item["description"],
        "updated_by": item["updated_by"],
        "updated_at": item["updated_at"],
    }


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
