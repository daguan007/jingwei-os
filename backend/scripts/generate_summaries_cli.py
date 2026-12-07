#!/usr/bin/env python3
"""独立批量摘要脚本（可续跑，适合超长任务）。

用法（cwd = system/backend）：
    .venv/Scripts/python.exe scripts/generate_summaries_cli.py --limit 10000 --provider ollama

常用参数：
    --provider ollama|deepseek|qwen_local   留空表示使用管理页当前配置
    --dry-run                               只生成不写库
    --no-only-missing                       连已有摘要也重新生成（默认跳过）
    --theme 主题名                           可重复；限定处理的主题库
    --prompt-profile PROFILE                 指定 prompt profile；默认自动路由
    --model-id MODEL                         目标模型版本；留空用配置默认
    --regenerate-policy POLICY               缺失或原文变更 / 模型不一致 / 强制全部
    --existing-model MODEL                   可重复；只处理当前摘要属于这些模型的记录
    --importance S                          只处理指定重要性
    --progress-file data/exports/summary_cli_progress.json

Ctrl+C 为协作式取消：当前文档推理完成后退出，进度文件保留；
下次用同样命令运行会按 only_missing + 原文指纹自动续跑。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.database import get_knowledge_sessionmaker  # noqa: E402
from app.domain.extraction.persons import RosterIndex  # noqa: E402
from app.repositories.archive import ArchiveRepository  # noqa: E402
from app.repositories.knowledge import KnowledgeRepository  # noqa: E402
from app.services.summary import SummaryGenerationService  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校史经纬批量摘要生成（独立脚本）")
    parser.add_argument("--limit", type=int, default=10000, help="最多生成条数，默认 10000")
    parser.add_argument("--provider", default="", help="模型后端；留空使用管理页配置")
    parser.add_argument("--importance", default="", help="仅处理指定重要性 S/A/B/C")
    parser.add_argument("--theme", action="append", default=[], dest="themes", help="限定主题库，可重复")
    parser.add_argument("--prompt-profile", default="auto", help="prompt profile；默认自动路由")
    parser.add_argument("--model-id", default="", help="目标模型版本；留空用配置默认")
    parser.add_argument(
        "--regenerate-policy", default="missing_or_changed",
        choices=("missing_or_changed", "model_differs", "force_all"),
        help="重生成策略",
    )
    parser.add_argument(
        "--existing-model", action="append", default=[], dest="existing_models",
        help="只处理当前摘要模型在列表中的记录，可重复",
    )
    parser.add_argument("--dry-run", action="store_true", help="不写库")
    parser.add_argument(
        "--no-only-missing", action="store_true",
        help="连已有摘要和原文未变更的也重新生成",
    )
    parser.add_argument(
        "--progress-file", default="data/exports/summary_cli_progress.json",
        help="进度文件路径（相对 system 目录）",
    )
    return parser.parse_args()


def resolve_progress_path(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        system_root = BACKEND_ROOT.parent
        candidate = system_root / path
        path = candidate if candidate.parent.exists() else BACKEND_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_progress(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    progress_path = resolve_progress_path(args.progress_file)
    roster_path = settings.archive_root / "事件关联研究" / "export" / "roster_unified.csv"
    stop_requested = False

    def handle_sigint(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        if not stop_requested:
            print("\n收到 Ctrl+C，将在当前文档完成后退出…", flush=True)
            stop_requested = True
        else:
            raise KeyboardInterrupt

    signal.signal(signal.SIGINT, handle_sigint)

    async with get_knowledge_sessionmaker()() as session:
        service = SummaryGenerationService(
            ArchiveRepository(), KnowledgeRepository(session),
            RosterIndex(roster_path), settings,
        )

        def on_progress(snapshot: dict[str, Any]) -> None:
            write_progress(progress_path, {**snapshot, "status": "running"})
            print(
                f"\r扫描 {snapshot['scanned']} · 生成 {snapshot['generated']} "
                f"· 跳过 {snapshot['skipped']} · 失败 {snapshot['failed']}",
                end="", flush=True,
            )

        try:
            result = await service.generate(
                limit=args.limit,
                provider=args.provider,
                only_missing=not args.no_only_missing,
                importance=args.importance,
                dry_run=args.dry_run,
                theme_slugs=args.themes,
                prompt_profile=args.prompt_profile,
                model_id=args.model_id,
                regenerate_policy=args.regenerate_policy,
                existing_models=args.existing_models,
                created_by="cli",
                cancel=lambda: stop_requested,
                progress=on_progress,
            )
        except KeyboardInterrupt:
            write_progress(progress_path, {"status": "interrupted"})
            print("\n已中断；已提交的数据保留，可直接重跑续跑。", flush=True)
            return 130

    print()
    write_progress(progress_path, {"status": "done", "result": result})
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
