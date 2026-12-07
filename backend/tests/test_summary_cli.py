"""独立摘要脚本的进度文件工具测试。"""
from __future__ import annotations

import json

from scripts.generate_summaries_cli import resolve_progress_path, write_progress


def test_progress_file_roundtrip(tmp_path) -> None:
    path = resolve_progress_path(str(tmp_path / "progress.json"))
    write_progress(path, {"status": "running", "generated": 3})
    assert json.loads(path.read_text(encoding="utf-8"))["generated"] == 3
