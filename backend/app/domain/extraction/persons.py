"""人物识别与角色分级。

P1 抽检结论：名册命中是高置信路径（0.9），宽句式正则只作复核候选，
不得自动入库。名册本身无职务字段，职务只从 role_assertions 反推。
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

CONTEXT_RE = re.compile(
    r"负责|主持|组织|统筹|参加|获得|荣获|评委|老师|主任|校长|书记|队长|同学|缺席|出席|代表|主讲|领导|教师"
)
# 获奖优先于组织：「优秀组织奖」不应把获奖者判成组织者
ROLE_RULES = [
    (r"获得|荣获|夺冠|第一名|一等奖|二等奖|三等奖|优秀奖|获评", "获奖者", "参与"),
    (r"负责|牵头|统筹|主管|主持全面工作", "负责人", "主责"),
    (r"组织(?!奖)|筹备|承办", "组织者", "协同"),
    (r"主持", "主持人", "协同"),
    (r"评委|评审专家|担任评委", "评委", "协同"),
    (r"主讲|授课|作讲座", "主讲", "协同"),
    (r"表彰|授予|评为|被评为", "被表彰", "关联"),
    (r"无故缺席|缺席人员", "缺席", "关联"),
    (r"参加|出席", "参与者", "参与"),
    (r"供稿|撰稿|摄影报道", "供稿人", "关联"),
]
EXPLICIT_PERSON_RE = re.compile(
    r"(?:^|[\s，。；、])(?:学生|老师|教师)?([\u4e00-\u9fa5]{2,4})"
    r"(?:同学|老师)?\s*(?:获得|荣获|主持|参加|担任)"
)
NON_PERSON_WORDS = {
    "本人", "我们又", "又在", "认真", "协同", "协同强化", "支队伍", "在分管及",
    "学生", "老师", "教师", "师生", "大家", "我们", "他们", "学校", "学院",
    "系部", "工作", "活动", "队伍", "同学", "各位", "该生", "其中", "同时",
    "我校", "全校", "本次", "此项", "上述", "以及", "并且", "因此",
}


@dataclass(frozen=True)
class PersonHit:
    name: str
    dept: str
    snippet: str
    position: int
    confidence: float = 0.9

    @property
    def person_id(self) -> str:
        key = f"{self.name}|{self.dept}|snapshot"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


class RosterIndex:
    def __init__(self, csv_path: Path):
        self.entries: dict[str, str] = {}
        if csv_path.is_file():
            with csv_path.open(encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    name = (row.get("name") or "").strip()
                    if not name:
                        continue
                    dept = (row.get("dept_csv") or row.get("dept_html") or "").strip()
                    self.entries.setdefault(name, dept)
        # 三字姓名优先，减少两字姓名子串误命中
        self.names = sorted(self.entries, key=lambda n: (-len(n), n))

    def match(self, text: str) -> list[PersonHit]:
        hits: list[PersonHit] = []
        seen: set[str] = set()
        for name in self.names:
            position = text.find(name)
            if position < 0 or name in seen:
                continue
            if len(name) == 2:
                window = text[max(0, position - 22) : position + len(name) + 22]
                if not CONTEXT_RE.search(window):
                    continue
            seen.add(name)
            snippet = text[max(0, position - 45) : position + len(name) + 45]
            hits.append(
                PersonHit(
                    name=name,
                    dept=self.entries.get(name, ""),
                    snippet=snippet.replace("\n", " "),
                    position=position,
                )
            )
        return hits


def role_for(text: str, hit: PersonHit) -> tuple[str, str] | None:
    """依据人名周边窗口判定角色；无法判定时返回 None（不自动建边）。"""
    start = max(0, hit.position - 55)
    end = min(len(text), hit.position + len(hit.name) + 55)
    window = text[start:end]
    for pattern, role, tier in ROLE_RULES:
        if re.search(pattern, window):
            return role, tier
    return None


def _clean_candidate(name: str) -> str | None:
    """去掉「学生/老师/本人」等前缀，过滤明显非人名短语。"""
    for prefix in ("学生", "老师", "教师", "本人", "该生", "同学", "我校", "全校"):
        if name.startswith(prefix) and len(name) > len(prefix):
            name = name[len(prefix) :]
    if name in NON_PERSON_WORDS:
        return None
    if not re.fullmatch(r"[\u4e00-\u9fa5]{2,4}", name):
        return None
    return name


def scan_unlisted(text: str, roster: RosterIndex) -> list[dict]:
    """名册未命中的显式姓名候选：只进复核队列，不自动入库。"""
    candidates: list[dict] = []
    seen: set[str] = set()
    for match in EXPLICIT_PERSON_RE.finditer(text or ""):
        name = _clean_candidate(match.group(1))
        if not name or name in roster.entries or name in seen:
            continue
        seen.add(name)
        snippet = text[max(0, match.start() - 35) : match.end() + 35].replace("\n", " ")
        candidates.append(
            {
                "name": name,
                "snippet": snippet,
                "role_hint": match.group(0)[-2:],
                "confidence": 0.6,
            }
        )
    return candidates[:8]
