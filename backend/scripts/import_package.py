#!/usr/bin/env python3
"""方案 A 内容包 CLI（v0.1：仅 dry-run）。

用法：
    .venv/Scripts/python.exe scripts/import_package.py --dry-run <package.zip>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.services.import_package import ImportPackageError, dry_run  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校史经纬内容包导入工具")
    parser.add_argument("--dry-run", required=True, help="待校验的 zip 包路径")
    args = parser.parse_args(argv)
    try:
        report = dry_run(Path(args.dry_run), get_settings())
    except ImportPackageError as exc:
        print(json.dumps({"status": "blocked", "blockers": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
