"""双时间轴日期归一：正文发生期与发布时间分离，多日期候选不丢弃。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FULL_DATE_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
MONTH_DAY_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日")
NUM_DATE_RE = re.compile(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})")
YEAR_MONTH_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月(?!\s*\d)")


@dataclass
class DateExtraction:
    start_date: str | None = None
    end_date: str | None = None
    precision: str = "unknown"
    basis: str = "unknown"
    candidates: list[dict] = field(default_factory=list)
    event_year: int | None = None


def _pad(value: int) -> str:
    return f"{value:02d}"


def _iso(year: int, month: int, day: int | None = None) -> str:
    if day is not None:
        return f"{year:04d}-{_pad(month)}-{_pad(day)}"
    return f"{year:04d}-{_pad(month)}"


def _add_candidate(
    result: DateExtraction, raw: str, normalized: str, basis: str, precision: str
) -> None:
    if any(item["normalized"] == normalized for item in result.candidates):
        return
    result.candidates.append(
        {
            "raw": raw[:80],
            "normalized": normalized,
            "basis": basis,
            "precision": precision,
        }
    )


def normalize_dates(text: str, publish_time: str | None) -> DateExtraction:
    """按「事件描述首句 → 落款 → 发布日」优先级选主日期。"""
    result = DateExtraction()
    body = text or ""
    publish = (publish_time or "")[:10]

    head = body[:400]
    tail = body[-400:]

    # ① 首句完整年月日（最高优先）
    match = FULL_DATE_RE.search(head)
    if match:
        year, month, day = (int(part) for part in match.groups())
        normalized = _iso(year, month, day)
        result.start_date = normalized
        result.precision = "day"
        result.basis = "body"
        result.event_year = year
        _add_candidate(result, match.group(0), normalized, "body", "day")

    # ② 落款完整年月日
    tail_match = FULL_DATE_RE.search(tail)
    if tail_match:
        year, month, day = (int(part) for part in tail_match.groups())
        normalized = _iso(year, month, day)
        _add_candidate(result, tail_match.group(0), normalized, "signature", "day")
        if not result.start_date:
            result.start_date = normalized
            result.precision = "day"
            result.basis = "signature"
            result.event_year = year
        elif normalized != result.start_date:
            result.end_date = normalized

    # ③ 数字日期
    num_match = NUM_DATE_RE.search(body)
    if num_match:
        year, month, day = (int(part) for part in num_match.groups())
        normalized = _iso(year, month, day)
        _add_candidate(result, num_match.group(0), normalized, "body_numeric", "day")
        if not result.start_date:
            result.start_date = normalized
            result.precision = "day"
            result.basis = "body_numeric"
            result.event_year = year

    # ④ 月日无年：按发布年补全
    md_match = MONTH_DAY_RE.search(body)
    pub_year = int(publish[:4]) if len(publish) >= 4 and publish[:4].isdigit() else None
    if md_match and pub_year:
        month, day = (int(part) for part in md_match.groups())
        normalized = _iso(pub_year, month, day)
        _add_candidate(result, md_match.group(0), normalized, "inferred", "day")
        if not result.start_date:
            result.start_date = normalized
            result.precision = "day"
            result.basis = "inferred"
            result.event_year = pub_year

    # ⑤ 仅年月
    ym_match = YEAR_MONTH_RE.search(body)
    if ym_match:
        year, month = (int(part) for part in ym_match.groups())
        normalized = _iso(year, month)
        _add_candidate(result, ym_match.group(0), normalized, "body", "month")
        if not result.start_date:
            result.start_date = normalized
            result.precision = "month"
            result.basis = "body"
            result.event_year = year

    # ⑥ 回退发布日
    if not result.start_date and publish:
        result.start_date = publish
        result.precision = "day"
        result.basis = "publish_time"
        result.event_year = int(publish[:4])
        _add_candidate(result, publish, publish, "publish_time", "day")

    if result.event_year is None:
        result.event_year = pub_year
    return result
