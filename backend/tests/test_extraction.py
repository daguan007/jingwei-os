"""M3 抽取规则单元测试。"""

from __future__ import annotations

from pathlib import Path

from app.domain.extraction.classifier import canonical_title, classify, stable_event_id
from app.domain.extraction.dates import normalize_dates
from app.domain.extraction.persons import (
    PersonHit,
    RosterIndex,
    role_for,
    scan_unlisted,
)


def test_full_date_from_body() -> None:
    result = normalize_dates("2025年3月15日，学校举行技能节。", "2025-03-20")
    assert result.start_date == "2025-03-15"
    assert result.basis == "body"
    assert result.event_year == 2025


def test_month_day_inferred_from_publish_year() -> None:
    result = normalize_dates("5月8日起，本人主持系部工作。", "2026-05-20")
    assert result.start_date == "2026-05-08"
    assert result.basis == "inferred"


def test_publish_time_fallback() -> None:
    result = normalize_dates("正文不含日期信号。", "2024-01-02")
    assert result.start_date == "2024-01-02"
    assert result.basis == "publish_time"


def test_stable_event_id_is_frozen_by_year() -> None:
    first = stable_event_id("校运会", "校运会", 2025)
    assert first == stable_event_id("校运会", "校运会", 2025)
    assert first != stable_event_id("校运会", "校运会", 2026)


def test_canonical_title_does_not_collapse_to_generic_word() -> None:
    title = canonical_title("关于党费收支情况的公示")
    assert len(title) >= 4
    assert title != "公示"


def test_classify_prefers_title_over_body() -> None:
    category, _tags = classify(
        "正文大量出现课程、教材、实训、公开课等教学词。",
        "试用期满转正述职述廉报告",
    )
    assert category == "治理与管理"


def test_role_prefers_award_over_organization() -> None:
    text = "何佳芝获二等奖，机械电子系评为优秀组织奖。"
    hit = PersonHit(
        name="何佳芝", dept="机械电子系", snippet="何佳芝获二等奖",
        position=0, confidence=0.9,
    )
    assert role_for(text, hit) == ("获奖者", "参与")


def test_unlisted_candidate_filters_non_person_words() -> None:
    roster = RosterIndex(Path("H:/nonexistent-roster.csv"))
    text = "本人主持工作，认真参加活动，又在统筹推进。学生蔡旭涛获得一等奖。"
    names = [item["name"] for item in scan_unlisted(text, roster)]
    assert "蔡旭涛" in names
    for noise in ("本人", "认真", "又在", "学生蔡旭"):
        assert noise not in names
