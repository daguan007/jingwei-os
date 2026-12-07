"""后台任务管理：把同步 / 对账从 HTTP 请求中异步化，并提供单飞锁。

任务状态保存在进程内（不持久化），服务重启后未完成的任务标记为 interrupted。
HTTP 端点通过 ``run_id`` 轮询状态，避免长时间占用连接与事件循环。
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Coroutine

from ..config import get_settings
from ..database import get_knowledge_sessionmaker
from ..domain.extraction.persons import RosterIndex
from ..domain.sync import SyncReport, SyncService
from ..repositories.archive import ArchiveRepository
from ..repositories.knowledge import KnowledgeRepository


@dataclass
class JobRecord:
    run_id: str
    kind: str
    status: str = "queued"  # queued / running / done / failed / interrupted / cancelled
    started_at: str = ""
    finished_at: str = ""
    result: dict[str, Any] | None = None
    error: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    progress: dict[str, Any] | None = None
    cancel_requested: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "kind": self.kind,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "result": self.result,
            "error": self.error,
            "params": self.params,
            "progress": self.progress,
            "cancel_requested": self.cancel_requested,
        }


def _build_service(session, *, dry_run: bool = False) -> SyncService:
    settings = get_settings()
    roster_path = (
        settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
    )
    return SyncService(
        ArchiveRepository(),
        KnowledgeRepository(session),
        RosterIndex(roster_path),
        settings,
        dry_run=dry_run,
    )


class JobManager:
    # 进程内任务记录上限：只保留最近若干条供前端轮询/回溯，
    # 避免长时间运行的服务因历史任务（含 params/progress/result）无限增长。
    MAX_JOBS = 100

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()
        self._single_flight = asyncio.Lock()

    def _prune_jobs(self) -> None:
        """按开始时间保留最近 MAX_JOBS 条，运行中的任务永不清理。"""
        if len(self._jobs) <= self.MAX_JOBS:
            return
        ordered = sorted(
            self._jobs.values(), key=lambda r: r.started_at, reverse=True
        )
        for record in ordered[self.MAX_JOBS:]:
            if record.status in ("queued", "running"):
                continue
            self._jobs.pop(record.run_id, None)

    @property
    def busy(self) -> bool:
        return self._single_flight.locked()

    @property
    def lock(self) -> asyncio.Lock:
        """单飞锁：同步与对账互斥，避免并发全量任务互相踩踏。"""
        return self._single_flight

    def submit_sync(self, *, themes: list[str] | None, dry_run: bool) -> JobRecord:
        return self._submit(
            "sync", {"themes": themes or [], "dry_run": dry_run},
            lambda run_id: self._run_sync(run_id, themes=themes, dry_run=dry_run),
        )

    def submit_reconcile(self) -> JobRecord:
        return self._submit(
            "reconcile", {}, lambda run_id: self._run_reconcile(run_id)
        )

    def submit_summary(self, params: dict[str, Any]) -> JobRecord:
        return self._submit(
            "llm_summary", params,
            lambda run_id: self._run_summary(run_id, params),
        )

    def _submit(
        self, kind: str, params: dict[str, Any],
        factory: Callable[[str], Coroutine[Any, Any, dict[str, Any]]],
    ) -> JobRecord:
        run_id = uuid.uuid4().hex
        record = JobRecord(
            run_id=run_id, kind=kind, params=params,
            started_at=datetime.now().isoformat(timespec="seconds"),
        )
        self._jobs[run_id] = record
        self._prune_jobs()

        async def runner() -> None:
            async with self._single_flight:
                record.status = "running"
                try:
                    record.result = await factory(run_id)
                    # 协作式取消：检查点已退出循环，标记为 cancelled 而非 done
                    record.status = "cancelled" if record.cancel_requested else "done"
                except asyncio.CancelledError:
                    record.status = "cancelled"
                    raise
                except Exception as exc:  # 任务失败必须留痕
                    record.error = f"{type(exc).__name__}: {exc}"
                    record.status = "failed"
                finally:
                    record.finished_at = datetime.now().isoformat(timespec="seconds")
                    self._tasks.pop(run_id, None)

        task = asyncio.create_task(runner(), name=f"jingwei-{kind}-{run_id[:8]}")
        self._tasks[run_id] = task
        return record

    async def _run_sync(
        self, run_id: str, *, themes: list[str] | None, dry_run: bool
    ) -> dict[str, Any]:
        async with get_knowledge_sessionmaker()() as session:
            service = _build_service(session, dry_run=dry_run)
            service.run_id_override = run_id  # 报告 run_id 与任务 ID 一致
            report: SyncReport = await service.sync(themes)
            return report.as_dict()

    async def _run_reconcile(self, run_id: str) -> dict[str, Any]:
        async with get_knowledge_sessionmaker()() as session:
            service = _build_service(session)
            return await service.reconcile()

    async def _run_summary(self, run_id: str, params: dict[str, Any]) -> dict[str, Any]:
        from ..domain.extraction.persons import RosterIndex
        from .summary import SummaryGenerationService

        settings = get_settings()
        record = self.get(run_id)
        async with get_knowledge_sessionmaker()() as session:
            roster_path = (
                settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
            )
            service = SummaryGenerationService(
                ArchiveRepository(), KnowledgeRepository(session),
                RosterIndex(roster_path), settings,
            )
            return await service.generate(**{
                key: params[key]
                for key in (
                    "limit", "provider", "model_id", "only_missing", "importance",
                    "dry_run", "theme_slugs", "prompt_profile", "regenerate_policy",
                    "existing_models",
                )
                if key in params
            }, run_id=run_id, created_by=str(params.get("requested_by") or ""),
                cancel=lambda: self.is_cancel_requested(run_id),
                progress=lambda snapshot: setattr(record, "progress", snapshot))

    def cancel(self, run_id: str) -> bool:
        """请求协作式取消；当前仅 llm_summary 任务实现了检查点中断。

        推理线程中的 ``model.generate`` 无法被安全抢占，取消标志会在当前
        文档推理完成后由生成循环的下一个检查点响应，避免留下孤儿线程。
        """
        record = self._jobs.get(run_id)
        if (
            not record
            or record.kind != "llm_summary"
            or record.status not in ("queued", "running")
        ):
            return False
        if record.cancel_requested:
            return True
        record.cancel_requested = True
        return True

    def is_cancel_requested(self, run_id: str) -> bool:
        record = self._jobs.get(run_id)
        return bool(record and record.cancel_requested)

    def get(self, run_id: str) -> JobRecord | None:
        return self._jobs.get(run_id)

    def list(self, limit: int = 50) -> list[JobRecord]:
        items = sorted(
            self._jobs.values(), key=lambda r: r.started_at, reverse=True
        )[:limit]
        return items

    def interrupt_pending(self) -> None:
        """服务启动时把上次遗留的 queued/running 任务标记为中断。"""
        for record in self._jobs.values():
            if record.status in ("queued", "running"):
                record.status = "interrupted"
                record.finished_at = datetime.now().isoformat(timespec="seconds")


job_manager = JobManager()
