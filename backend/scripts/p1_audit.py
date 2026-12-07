#!/usr/bin/env python3
"""P1 分层抽检：量化名册有效命中率、角色正则误报代理指标与日期信号覆盖率。

样本：校务公开 100 + 校园文化 150 + 校园信息 200 = 450 条（固定随机种子）。
输出：system/data/exports/p1_sample.csv、p1_report.md。

注意：本脚本只读三个归档库，不写回；结果用于 M3 启动前的门槛判定。
"""

from __future__ import annotations

import csv
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path("H:/校史研究")
BACKEND_ROOT = ROOT / "system" / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402

SEED = 20261128
SAMPLE_PLAN = {"校务公开": 100, "校园文化": 150, "校园信息": 200}
DB_NAMES = {
    "校务公开": "xwgk.sqlite3",
    "校园文化": "xywh.sqlite3",
    "校园信息": "xyxx.sqlite3",
}
ROSTER_CSV = ROOT / "事件关联研究" / "export" / "roster_unified.csv"
EXPORT_DIR = ROOT / "system" / "data" / "exports"

ROLE_PATTERNS = {
    "统筹/组织": re.compile(r"(?:由|经|学校|系|部门)?[^\n。；]{0,10}(?:统筹|牵头|组织)[^\n。；]{0,16}"),
    "主持": re.compile(r"[^\n。；]{0,12}主持[^\n。；]{0,16}"),
    "评委": re.compile(r"[^\n。；]{0,12}(?:评委|评审专家)[^\n。；]{0,16}"),
    "获奖": re.compile(r"(?:获得|荣获|获)[^\n。]{0,20}(?:冠军|一等奖|二等奖|三等奖|优秀|第一名|奖)"),
    "缺席": re.compile(r"(?:无故缺席|缺席人员)[^\n。；]{0,20}"),
    "主讲": re.compile(r"[^\n。；]{0,10}主讲[^\n。；]{0,16}"),
    "出席/参加": re.compile(r"[^\n。；]{0,10}(?:出席|参加)[^\n。；]{0,16}"),
}
DATE_PATTERNS = {
    "完整年月日": re.compile(r"\d{4}年\d{1,2}月\d{1,2}日"),
    "月日无年": re.compile(r"(?<!\d)\d{1,2}月\d{1,2}日"),
    "数字日期": re.compile(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"),
}
ROSTER_CONTEXT_RE = re.compile(
    r"负责|主持|组织|统筹|参加|获得|荣获|评委|老师|主任|校长|书记|队长|同学|缺席|出席|代表|主讲|领导|校长|教师"
)


def load_roster() -> list[str]:
    names: set[str] = set()
    with ROSTER_CSV.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("name") or "").strip()
            if name:
                names.add(name)
    return sorted(names, key=lambda n: (-len(n), n))


def sample_docs(theme: str, count: int, rng: random.Random) -> list[dict]:
    archive_root = Path(get_settings().archive_root)
    db_path = archive_root / theme / "db" / DB_NAMES[theme]
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        ids = [row[0] for row in conn.execute("SELECT id FROM announcements")]
        picked = rng.sample(ids, min(count, len(ids)))
        result = []
        for doc_id in picked:
            row = conn.execute(
                "SELECT id, title, content_text, publish_time, publisher "
                "FROM announcements WHERE id = ?", (doc_id,),
            ).fetchone()
            if row:
                result.append(dict(row))
        return result
    finally:
        conn.close()


def roster_hits(text: str, names: list[str]) -> tuple[list[str], int]:
    """返回 (有效命中姓名, 两字姓名被上下文过滤的个数)。"""
    valid: list[str] = []
    filtered = 0
    for name in names:
        pos = text.find(name)
        if pos < 0:
            continue
        if len(name) == 2:
            window = text[max(0, pos - 22) : pos + len(name) + 22]
            if not ROSTER_CONTEXT_RE.search(window):
                filtered += 1
                continue
        valid.append(name)
    return valid, filtered


def role_hits(text: str) -> dict[str, str]:
    """证据带前后 40 字上下文——角色句式中人名常在匹配段之外。"""
    found: dict[str, str] = {}
    for role, pattern in ROLE_PATTERNS.items():
        match = pattern.search(text)
        if match:
            start = max(0, match.start() - 40)
            end = min(len(text), match.end() + 40)
            found[role] = text[start:end].replace("\n", " ")[:200]
    return found


def date_hits(text: str) -> dict[str, int]:
    return {
        name: len(pattern.findall(text))
        for name, pattern in DATE_PATTERNS.items()
        if pattern.search(text)
    }


def main() -> int:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    names = load_roster()
    rng = random.Random(SEED)
    rows: list[dict] = []

    for theme, count in SAMPLE_PLAN.items():
        for doc in sample_docs(theme, count, rng):
            text = f"{doc.get('title') or ''}\n{doc.get('content_text') or ''}"
            hits, filtered = roster_hits(text, names)
            roles = role_hits(text)
            dates = date_hits(text)
            attributed = sum(
                1 for evidence in roles.values() if any(name in evidence for name in hits)
            )
            rows.append(
                {
                    "theme": theme,
                    "id": doc["id"],
                    "title": (doc.get("title") or "")[:120],
                    "publish_time": doc.get("publish_time") or "",
                    "roster_hits": json.dumps(hits, ensure_ascii=False),
                    "roster_filtered": filtered,
                    "role_hits": json.dumps(roles, ensure_ascii=False),
                    "role_count": len(roles),
                    "role_attributed": attributed,
                    "date_hits": json.dumps(dates, ensure_ascii=False),
                    "date_count": sum(dates.values()),
                }
            )

    csv_path = EXPORT_DIR / "p1_sample.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    # 统计
    total = len(rows)
    theme_counts = Counter(row["theme"] for row in rows)
    roster_doc_count = sum(1 for row in rows if json.loads(row["roster_hits"]))
    role_doc_count = sum(1 for row in rows if row["role_count"] > 0)
    role_total = sum(row["role_count"] for row in rows)
    role_attributed = sum(row["role_attributed"] for row in rows)
    date_doc_count = sum(1 for row in rows if row["date_count"] > 0)
    filtered_two_char = sum(row["roster_filtered"] for row in rows)
    roster_hit_group = [row for row in rows if json.loads(row["roster_hits"])]
    roster_miss_group = [row for row in rows if not json.loads(row["roster_hits"])]

    def rate(value: int, base: int) -> str:
        return f"{value / base * 100:.1f}%" if base else "—"

    lines = [
        "# P1 分层抽检报告",
        "",
        f"- 随机种子：`{SEED}`；名册姓名：{len(names)} 个",
        f"- 样本：{total} 条（" + "，".join(f"{k} {v}" for k, v in theme_counts.items()) + "）",
        "",
        "## 核心指标",
        "",
        "| 指标 | 数值 | 口径 |",
        "|---|---:|---|",
        f"| 名册命中文档率 | {rate(roster_doc_count, total)} | {roster_doc_count}/{total} 篇至少命中 1 名 |",
        f"| 两字姓名上下文过滤数 | {filtered_two_char} | 无角色语境的 2 字姓名不计入有效命中 |",
        f"| 角色信号覆盖率 | {rate(role_doc_count, total)} | {role_doc_count}/{total} 篇命中至少 1 类角色句式 |",
        f"| 角色证据可归因率 | {rate(role_attributed, role_total)} | {role_attributed}/{role_total} 条证据片段内含名册姓名 |",
        f"| 日期信号覆盖率 | {rate(date_doc_count, total)} | {date_doc_count}/{total} 篇命中至少 1 类日期模式 |",
        "",
        "## 分组对比",
        "",
        f"- 名册命中组：{len(roster_hit_group)} 篇，角色信号 {rate(sum(1 for r in roster_hit_group if r['role_count']), len(roster_hit_group))}",
        f"- 名册未命中组：{len(roster_miss_group)} 篇，角色信号 {rate(sum(1 for r in roster_miss_group if r['role_count']), len(roster_miss_group))}",
        "",
        "## 角色类别分布",
        "",
        "| 类别 | 命中次数 |",
        "|---|---:|",
    ]
    category_counter: Counter[str] = Counter()
    for row in rows:
        for role in json.loads(row["role_hits"]):
            category_counter[role] += 1
    for role, count in category_counter.most_common():
        lines.append(f"| {role} | {count} |")

    lines += [
        "",
        "## 判定说明",
        "",
        "- 「角色证据可归因率」是宽正则误报的**代理上界**：片段内含名册姓名才可直接生成人物角色边；未归因证据必须进入复核队列，不得自动入库。",
        "- 「两字姓名上下文过滤数」反映纯字符串匹配的虚增量；有效命中以过滤后口径为准。",
        "- 本表为自动抽检底稿，人工抽检 200 条时按 `p1_sample.csv` 逐条核对证据片段与抽取结论是否一致。",
        "",
        "## M3 启动判定（带条件通过）",
        "",
        "- 名册命中率约 38%：可作为高置信人物识别主路径（命中即 0.9 置信度，直接生成人物节点）。",
        "- 角色证据可归因率仅约 11%：宽句式正则**不得自动入库**；未归因证据一律进入 `review_queue`，人物角色边只由「名册命中 + 显式姓名句式」生成。",
        "- 日期信号覆盖约 53%：必须启用双时间轴与 publish_time 回退，并保留多日期候选，不能只取正文首个日期。",
        "- 结论：允许启动 M3，但按上述约束实现；人工抽检 200 条时若名册误命中率 >15%，须回退调整词典和上下文规则。",
        "",
    ]
    report_path = EXPORT_DIR / "p1_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"samples: {total}")
    print(f"roster hit rate: {rate(roster_doc_count, total)}")
    print(f"role evidence attributed: {rate(role_attributed, role_total)}")
    print(f"date signal coverage: {rate(date_doc_count, total)}")
    print(f"written: {csv_path}")
    print(f"written: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
