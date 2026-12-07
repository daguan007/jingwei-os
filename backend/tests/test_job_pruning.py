"""job_manager 任务记录上限回归测试。"""
from __future__ import annotations

from app.services.jobs import JobManager, JobRecord


def test_job_manager_prunes_old_finished_records() -> None:
    manager = JobManager()
    manager.MAX_JOBS = 3
    for i in range(10):
        manager._jobs[f"job-{i}"] = JobRecord(
            run_id=f"job-{i}", kind="sync", status="done",
            started_at=f"2026-12-07T10:00:{i:02d}",
        )
    manager._prune_jobs()
    assert len(manager._jobs) == 3
    assert "job-9" in manager._jobs
    assert "job-0" not in manager._jobs


def test_job_manager_never_prunes_running_records() -> None:
    manager = JobManager()
    manager.MAX_JOBS = 1
    manager._jobs["old-running"] = JobRecord(
        run_id="old-running", kind="llm_summary", status="running",
        started_at="2026-12-07T09:00:00",
    )
    manager._jobs["new-done"] = JobRecord(
        run_id="new-done", kind="sync", status="done",
        started_at="2026-12-07T10:00:00",
    )
    manager._prune_jobs()
    assert "old-running" in manager._jobs
    assert "new-done" in manager._jobs
