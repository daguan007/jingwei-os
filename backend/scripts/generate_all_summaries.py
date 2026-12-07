#!/usr/bin/env python3
"""全量生成事件 LLM 摘要并入库（默认使用本地 Qwen2.5-0.5B-Instruct）。

特性
----
* 一次加载模型，顺序推理，避免重复初始化；
* 逐主题遍历归档只读库，按稳定 event_id 定位事件；
* 已生成且原文指纹未变的事件自动跳过，支持断点续跑；
* 每 N 条提交一次事务并保存进度，异常不会丢失已完成结果；
* 支持 dry-run、限量、主题/重要性筛选、失败上限与运行日志。

用法
----
    # 先试运行 5 条，不写库
    .venv/Scripts/python.exe scripts/generate_all_summaries.py --dry-run --limit 5

    # 真实生成 100 条
    .venv/Scripts/python.exe scripts/generate_all_summaries.py --limit 100

    # 全量生成（中断后用同一命令继续即可）
    .venv/Scripts/python.exe scripts/generate_all_summaries.py

    # 只处理某个主题
    .venv/Scripts/python.exe scripts/generate_all_summaries.py --themes 校务公开
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.database import get_knowledge_sessionmaker  # noqa: E402
from app.domain.extraction.persons import RosterIndex  # noqa: E402
from app.domain.extraction.pipeline import ExtractionPipeline  # noqa: E402
from app.repositories.archive import ArchiveRepository  # noqa: E402
from app.repositories.knowledge import KnowledgeRepository  # noqa: E402
from app.services.llm import LLMError, LLMService, source_fingerprint  # noqa: E402


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def read_progress(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"done": [], "failed": {}, "started_at": now(), "updated_at": now()}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("done", [])
        data.setdefault("failed", {})
        return data
    except (json.JSONDecodeError, OSError):
        return {"done": [], "failed": {}, "started_at": now(), "updated_at": now()}


def write_progress(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def log_line(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{now()}] {message}\n")
    print(message, flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="全量生成事件 LLM 摘要并入库")
    parser.add_argument("--dry-run", action="store_true", help="只生成不写库")
    parser.add_argument("--limit", type=int, default=0, help="最多生成条数，0 表示全量")
    parser.add_argument("--themes", nargs="*", default=None, help="限定主题目录名")
    parser.add_argument("--importance", default="", help="只处理指定重要性（S/A/B/C）")
    parser.add_argument(
        "--only-missing", action="store_true",
        help="跳过已有摘要的事件（默认仍会重算原文指纹变化者）",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="忽略已有摘要与指纹，强制重新生成（用于修正旧版摘要）",
    )
    parser.add_argument("--provider", default="", help="覆盖配置中的模型后端")
    parser.add_argument("--commit-every", type=int, default=10, help="每多少条提交一次")
    parser.add_argument("--max-failures", type=int, default=20, help="连续失败上限")
    parser.add_argument("--progress-file", default="", help="进度文件路径")
    parser.add_argument("--log-file", default="", help="日志文件路径")
    return parser.parse_args()


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    export_dir = settings.exports_dir
    export_dir.mkdir(parents=True, exist_ok=True)
    progress_path = Path(args.progress_file) if args.progress_file else export_dir / "summary_progress.json"
    log_path = Path(args.log_file) if args.log_file else export_dir / "summary_generation.log"
    report_path = export_dir / "summary_generation_report.json"

    progress = read_progress(progress_path)
    done: set[str] = set() if args.force else set(progress["done"])
    log_line(log_path, f"启动：dry_run={args.dry_run} limit={args.limit} done={len(done)}")

    archive = ArchiveRepository()
    roster_path = settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
    pipeline = ExtractionPipeline(archive, RosterIndex(roster_path))

    started = time.perf_counter()
    stats: dict[str, Any] = {
        "started_at": now(), "dry_run": args.dry_run,
        "generated": 0, "skipped": 0, "failed": 0, "scanned": 0,
        "errors": [],
    }

    async with get_knowledge_sessionmaker()() as session:
        repository = KnowledgeRepository(session)
        config = await repository.get_llm_config()
        if args.provider:
            config["provider"] = args.provider

        llm = None
        try:
            llm = LLMService(config)
        except LLMError as exc:
            log_line(log_path, f"模型初始化失败：{exc}")
            return 2

        registry = {row["theme"]: row for row in await repository.list_themes()}
        enabled_themes = [
            theme for theme in archive.list_themes()
            if (not args.themes or theme.slug in args.themes)
            and registry.get(theme.slug)
            and registry[theme.slug]["enabled"]
        ]
        log_line(log_path, f"启用主题：{[t.slug for t in enabled_themes]}")

        for theme in enabled_themes:
            documents = await asyncio.to_thread(archive.iter_documents, theme)
            for doc in documents:
                if args.limit > 0 and stats["generated"] >= args.limit:
                    break
                stats["scanned"] += 1
                title = (doc.get("title") or "").strip()
                body = (doc.get("content_text") or "").strip()
                if not title or not body:
                    continue

                event_id = pipeline.event_id_for(doc, theme)
                if event_id in done:
                    stats["skipped"] += 1
                    continue
                state = await repository.get_summary_state(event_id)
                if not state:
                    continue
                if args.importance and state.get("importance") != args.importance:
                    continue
                fingerprint = source_fingerprint(title, body)
                if not args.force and (
                    state.get("summary_source_sha256") == fingerprint
                    and (args.only_missing or state.get("summary_llm"))
                ):
                    done.add(event_id)
                    stats["skipped"] += 1
                    continue

                try:
                    result = await asyncio.to_thread(llm.summarize, title, body)
                except LLMError as exc:
                    stats["failed"] += 1
                    progress["failed"][event_id] = str(exc)
                    if len(stats["errors"]) < 10:
                        stats["errors"].append(f"{event_id}: {exc}")
                    log_line(log_path, f"生成失败 {event_id}: {exc}")
                    if stats["failed"] >= args.max_failures:
                        log_line(log_path, "连续失败达到上限，终止")
                        break
                    continue

                stats["generated"] += 1
                if not args.dry_run:
                    await repository.save_llm_summary(
                        event_id,
                        summary=result.summary,
                        model=result.model,
                        source_sha256=result.source_sha256,
                        status="draft",
                    )
                done.add(event_id)
                progress["failed"].pop(event_id, None)

                if stats["generated"] % args.commit_every == 0:
                    if not args.dry_run:
                        await session.commit()
                        progress["done"] = sorted(done)
                        progress["updated_at"] = now()
                        write_progress(progress_path, progress)
                    log_line(
                        log_path,
                        f"进度：已生成 {stats['generated']}，跳过 {stats['skipped']}，"
                        f"扫描 {stats['scanned']}，耗时 {time.perf_counter() - started:.0f}s",
                    )

            if args.limit > 0 and stats["generated"] >= args.limit:
                break
            if stats["failed"] >= args.max_failures:
                break

        if not args.dry_run:
            await session.commit()
            progress["done"] = sorted(done)
            progress["updated_at"] = now()
            write_progress(progress_path, progress)

    # 脚本为短生命周期进程：显式卸载共享模型缓存并尽力归还 OS 内存。
    # 服务进程不自动卸载，以保留缓存避免重复加载。
    if llm is not None:
        unloaded = llm.unload()
        log_line(log_path, f"模型缓存已卸载：{unloaded} 项")

    stats["finished_at"] = now()
    stats["elapsed_seconds"] = round(time.perf_counter() - started, 1)
    stats["total_done"] = len(done)
    report_path.write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log_line(
        log_path,
        f"完成：生成 {stats['generated']} / 跳过 {stats['skipped']} / 失败 {stats['failed']} "
        f"/ 累计完成 {len(done)}，报告 {report_path}",
    )
    return 0 if stats["failed"] < args.max_failures else 1


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
