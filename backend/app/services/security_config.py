"""安全与反爬运行时配置（单一事实来源）。

设计要点
--------
* 只覆盖“安全与反爬”模块的 16 个运行时参数；JWT 密钥、监听地址等
  启动期配置仍留在 .env，绝不入库。
* 读路径严格只读：进程内 TTL 缓存 + SELECT，绝不执行 UPSERT，
  避免重蹈 FeatureService 每 2 秒写库触发 database is locked 的覆辙。
* .env 作为初值来源（迁移/首次自举时写入一次），之后以库中值为准；
  页面保存后立即 invalidate()，下一个请求即生效。
"""

from __future__ import annotations

import ipaddress
import re
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterator

from ..config import get_settings

# --------------------------------------------------------------------------
# 参数规格：key → (类型, 最小值, 最大值, 分组, 标签, 说明)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Spec:
    kind: str                 # str / int / cidr
    group: str
    label: str
    description: str
    minimum: int = 0
    maximum: int = 0


SETTING_SPECS: dict[str, Spec] = {
    "allowed_client_ips": Spec(
        "cidr", "网络边界", "IP 白名单",
        "逗号分隔的 IP/CIDR；留空表示不按来源 IP 过滤。",
    ),
    "trusted_proxy_ips": Spec(
        "cidr", "网络边界", "可信代理",
        "逗号分隔的代理 IP/CIDR；仅这些来源的 X-Forwarded-For 会被采信。",
    ),
    "download_alert_threshold": Spec(
        "int", "下载熔断", "下载阈值（次/小时）",
        "单 IP 一小时内附件下载次数达到该值即封禁。", 10, 100000,
    ),
    "download_block_minutes": Spec(
        "int", "下载熔断", "封禁时长（分钟）",
        "触发熔断后临时封禁的分钟数。", 1, 10080,
    ),
    "download_window_seconds": Spec(
        "int", "下载熔断", "统计窗口（秒）",
        "下载次数统计的时间窗口，默认 3600 秒（1 小时）。", 60, 86400,
    ),
    "file_signature_ttl": Spec(
        "int", "附件签名", "签名有效期（秒）",
        "附件签名 URL 的有效时长；仅 admin 可修改。", 30, 86400,
    ),
    "rate_file": Spec("int", "接口限流", "/file/ 次/分钟", "附件接口每分钟请求上限。", 1, 100000),
    "rate_search": Spec("int", "接口限流", "/api/search 次/分钟", "检索接口每分钟请求上限。", 1, 100000),
    "rate_article": Spec("int", "接口限流", "/api/article 次/分钟", "详情接口每分钟请求上限。", 1, 100000),
    "rate_graph": Spec("int", "接口限流", "/api/v1/graph 次/分钟", "图谱接口每分钟请求上限。", 1, 100000),
    "rate_events": Spec("int", "接口限流", "/api/v1/events 次/分钟", "事件接口每分钟请求上限。", 1, 100000),
    "rate_persons": Spec("int", "接口限流", "/api/v1/persons 次/分钟", "人物接口每分钟请求上限。", 1, 100000),
    "rate_roster": Spec("int", "接口限流", "/api/v1/roster 次/分钟", "名册接口每分钟请求上限。", 1, 100000),
    "rate_review": Spec("int", "接口限流", "/api/v1/review 次/分钟", "复核接口每分钟请求上限。", 1, 100000),
    "rate_features": Spec("int", "接口限流", "/api/v1/features 次/分钟", "功能开关接口每分钟请求上限。", 1, 100000),
    "rate_window_seconds": Spec(
        "int", "接口限流", "限流窗口（秒）",
        "分桶限流的滑动窗口长度，默认 60 秒。", 1, 3600,
    ),
}

# 默认值：在 .env 中已存在的字段取其值，其余用内置默认。
def _defaults() -> dict[str, str]:
    settings = get_settings()
    rate_defaults = {
        "rate_file": 60, "rate_search": 60, "rate_article": 60,
        "rate_graph": 30, "rate_events": 120, "rate_persons": 120,
        "rate_roster": 120, "rate_review": 120, "rate_features": 300,
    }
    return {
        "allowed_client_ips": settings.allowed_client_ips,
        "trusted_proxy_ips": settings.trusted_proxy_ips,
        "download_alert_threshold": str(settings.download_alert_threshold),
        "download_block_minutes": str(settings.download_block_minutes),
        "file_signature_ttl": str(settings.file_signature_ttl),
        "download_window_seconds": "3600",
        "rate_window_seconds": "60",
        **{key: str(value) for key, value in rate_defaults.items()},
    }


class ValidationError(ValueError):
    """配置值不合法。"""


def validate(key: str, raw: Any) -> str:
    """校验并归一化单个配置值，返回字符串存储形式。"""
    spec = SETTING_SPECS.get(key)
    if spec is None:
        raise ValidationError(f"未知配置项：{key}")
    value = str(raw).strip()
    if spec.kind == "cidr":
        if value:
            for chunk in value.split(","):
                item = chunk.strip()
                if not item:
                    continue
                try:
                    ipaddress.ip_network(item, strict=False)
                except ValueError as exc:
                    raise ValidationError(f"{key} 含非法 IP/CIDR：{item}") from exc
        return value
    if spec.kind == "int":
        if not re.fullmatch(r"\d+", value):
            raise ValidationError(f"{key} 必须是整数")
        number = int(value)
        if not (spec.minimum <= number <= spec.maximum):
            raise ValidationError(
                f"{key} 需在 {spec.minimum}—{spec.maximum} 之间"
            )
        return str(number)
    return value


class SecurityConfigService:
    """安全配置数据访问层（进程内单例，读路径零写库）。"""

    _instance: "SecurityConfigService | None" = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._cache: dict[str, str] | None = None
        self._cache_at = 0.0
        self._cache_ttl = 2.0
        self._lock = threading.RLock()

    @classmethod
    def instance(cls) -> "SecurityConfigService":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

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
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _ensure_tables(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS security_settings (
              key TEXT PRIMARY KEY, value TEXT NOT NULL,
              updated_by TEXT, updated_at TEXT
            )
            """
        )

    def ensure_defaults(self) -> None:
        """幂等补齐默认配置；仅在 lifespan 启动 / 表缺失时调用。"""
        defaults = _defaults()
        with self._session() as conn:
            self._ensure_tables(conn)
            for key, value in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO security_settings "
                    "(key, value, updated_by, updated_at) VALUES (?, ?, ?, ?)",
                    (key, value, "system", datetime.now().isoformat(timespec="seconds")),
                )
        self.invalidate()

    def _read_all(self) -> dict[str, str]:
        sql = "SELECT key, value FROM security_settings"
        try:
            with self._session() as conn:
                return {row["key"]: row["value"] for row in conn.execute(sql).fetchall()}
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
        self.ensure_defaults()
        with self._session() as conn:
            return {row["key"]: row["value"] for row in conn.execute(sql).fetchall()}

    def get_all(self, *, force: bool = False) -> dict[str, str]:
        import time

        now = time.monotonic()
        with self._lock:
            if not force and self._cache is not None and now - self._cache_at < self._cache_ttl:
                return dict(self._cache)
            items = self._read_all()
            if not items:
                self.ensure_defaults()
                items = self._read_all()
            # 补齐新增规格键，避免旧库缺字段
            defaults = _defaults()
            for key, value in defaults.items():
                items.setdefault(key, value)
            self._cache = items
            self._cache_at = now
            return dict(items)

    def get_int(self, key: str) -> int:
        value = self.get_all().get(key)
        if value is None:
            value = _defaults()[key]
        return int(value)

    def get_str(self, key: str) -> str:
        value = self.get_all().get(key)
        return value if value is not None else _defaults()[key]

    def invalidate(self) -> None:
        with self._lock:
            self._cache = None
            self._cache_at = 0.0

    def update(self, changes: dict[str, Any], updated_by: str) -> dict[str, str]:
        """校验并批量更新；返回更新后的全量配置。"""
        normalized: dict[str, str] = {}
        for key, raw in changes.items():
            normalized[key] = validate(key, raw)
        now = datetime.now().isoformat(timespec="seconds")
        with self._session() as conn:
            self._ensure_tables(conn)
            for key, value in normalized.items():
                conn.execute(
                    """
                    INSERT INTO security_settings (key, value, updated_by, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                      value = excluded.value,
                      updated_by = excluded.updated_by,
                      updated_at = excluded.updated_at
                    """,
                    (key, value, updated_by, now),
                )
        self.invalidate()
        return self.get_all(force=True)

    def reset(self, updated_by: str) -> dict[str, str]:
        """恢复出厂配置。"""
        defaults = _defaults()
        now = datetime.now().isoformat(timespec="seconds")
        with self._session() as conn:
            self._ensure_tables(conn)
            for key, value in defaults.items():
                conn.execute(
                    """
                    INSERT INTO security_settings (key, value, updated_by, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                      value = excluded.value,
                      updated_by = excluded.updated_by,
                      updated_at = excluded.updated_at
                    """,
                    (key, value, updated_by, now),
                )
            conn.execute("DELETE FROM security_settings WHERE key NOT IN (%s)" % ",".join("?" * len(defaults)), list(defaults))
        self.invalidate()
        return self.get_all(force=True)

    def public_items(self) -> list[dict[str, Any]]:
        """返回供管理页渲染的规格 + 当前值。"""
        values = self.get_all()
        return [
            {
                "key": key,
                "value": values.get(key, _defaults()[key]),
                "kind": spec.kind,
                "group": spec.group,
                "label": spec.label,
                "description": spec.description,
                "minimum": spec.minimum,
                "maximum": spec.maximum,
            }
            for key, spec in SETTING_SPECS.items()
        ]
