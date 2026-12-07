"""摘要 prompt profile 路由与版本化。

Revision ID: 0022_summary_prompt_profiles
Revises: 0021_research_citations_version_pk
Create Date: 2026-12-03
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0022_summary_prompt_profiles"
down_revision = "0021_research_citations_version_pk"
branch_labels = None
depends_on = None

PROFILES = [
    (
        "school_event", "校史事件摘要", 1, "event",
        """你是校史资料整理助手。请仅依据“原文”生成准确的中文事件摘要；“标题”只用于定位，不作为事实依据。不得使用原文之外的信息，不得编造，不得作常识性推断。
要求：
1. summary 不超过300个汉字，须包含事件主体和主要行为；时间、结果仅在原文明确出现时写入。
2. points 恰好3条，每条不超过40个汉字，只写一个事实。
3. structured 输出 {}。
4. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
    (
        "external_reference", "外部参照资料摘要", 1, "external",
        """你是职业教育文献整理助手。请仅依据“原文”生成文献化摘要；不得把题录、制度或财务材料改写成事件，不得推断原文未写出的主体、行为、结果。
要求：
1. summary 不超过300个汉字，说明材料是什么、包含哪些明确信息。
2. points 恰好3条，每条不超过40个汉字，只写原文明确事实。
3. structured 输出 {}。
4. 若正文只有访问受限、占位或补录提示，输出 {"summary":"原文未提供可摘要的实质内容。","points":["未发现可核对正文","未发现明确事实字段","未发现可用证据"],"structured":{"skip_reason":"no_substantive_body"}}。
5. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
    (
        "ext_bibliographic", "外部题录摘要", 1, "external",
        """你是职业教育论文题录整理助手。只依据原文提取题录字段，不评价论文内容、效果或影响。
要求：
1. summary 不超过300个汉字，概括评选年度、奖项、作者、单位、论文题名等原文明确字段。
2. points 恰好3条，优先写：年度与奖项、作者与单位、本校条目与证据等级。
3. structured 字段：year, award, author, unit, paper_title, school_entry, evidence_tier；缺失写空字符串。
4. 不得推断研究结论；若正文只有重复元数据，照实概述即可。
5. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
    (
        "ext_policy_document", "外部制度文书摘要", 1, "external",
        """你是职业教育制度文书整理助手。只依据原文提取文书要素，严格区分规划目标、工作要求与实绩。
要求：
1. summary 不超过300个汉字，说明文号、发布机构、时间与主要事项；缺失字段不得补写。
2. points 恰好3条，只写原文明确的制度要点或适用范围。
3. structured 字段：doc_no, issuer, issued_at, subject, scope, target_vs_actual；缺失写空字符串。
4. 不得把目标写成已实现结果。
5. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
    (
        "ext_institution_person", "外部机构人物摘要", 1, "external",
        """你是职业教育机构与人物资料整理助手。只依据原文提取可核对信息，不合并同名人物，不推断当前职务。
要求：
1. summary 不超过300个汉字，说明机构/人物、职务或职责、时间或时期。
2. points 恰好3条，只写原文明确表述、主张或职责。
3. structured 字段：organization, person, role, period, assertion, evidence_source；缺失写空字符串。
4. 原文无法核对时按无实质内容返回。
5. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
    (
        "ext_budget_document", "外部预决算摘要", 1, "external",
        """你是事业单位预决算资料整理助手。只依据原文提取年度与口径，不得跨年度推算，不得混淆预算、决算与绩效自评。
要求：
1. summary 不超过300个汉字，说明年度、材料类型与主要收支/绩效信息。
2. points 恰好3条，只写原文明确数字或口径说明；数字须带单位和年度。
3. structured 字段：year, document_type, revenue, expenditure, project_share, caveat；缺失写空字符串。
4. 预算目标不等于实绩；支出/年初预算比例不得解释为执行失控。
5. 严格输出合法JSON：{"summary":"...","points":["...","...","..."],"structured":{}}。
标题：{title}
原文：
{text}""",
    ),
]

RULES = [
    ("gd_biblio_awards", "广东技工教育文献", "获奖论文", "ext_bibliographic", 20),
    ("gd_biblio_series", "广东技工教育文献", "系列·本校条目", "ext_bibliographic", 20),
    ("gd_policy_award", "广东技工教育文献", "评选文书", "ext_policy_document", 20),
    ("gd_policy_system", "广东技工教育文献", "制度文书", "ext_policy_document", 20),
    ("gd_policy_series", "广东技工教育文献", "系列文书", "ext_policy_document", 20),
    ("gd_tech_fallback", "广东技工教育文献", "", "external_reference", 0),
    ("jys_person", "广东省职业技术教研室", "领导与主管文献", "ext_institution_person", 20),
    ("jys_budget", "广东省职业技术教研室", "部门预决算", "ext_budget_document", 20),
    ("jys_fallback", "广东省职业技术教研室", "", "external_reference", 0),
]


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())

    if "prompt_profiles" not in existing:
        op.create_table(
        "prompt_profiles",
        sa.Column("profile_id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, default=1),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, default="active"),
        sa.Column("updated_at", sa.Text()),
        sa.Column("updated_by", sa.Text()),
        )
    if "prompt_profile_rules" not in existing:
        op.create_table(
        "prompt_profile_rules",
        sa.Column("rule_id", sa.Text(), primary_key=True),
        sa.Column("theme", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False, default=""),
        sa.Column("subcategory", sa.Text(), nullable=False, default=""),
        sa.Column("profile_id", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, default=0),
        sa.Column("enabled", sa.Integer(), nullable=False, default=1),
        )
    indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("prompt_profile_rules")} if "prompt_profile_rules" in existing else set()
    if "idx_prompt_rules_theme" not in indexes:
        op.create_index("idx_prompt_rules_theme", "prompt_profile_rules", ["theme"])
    if "summary_versions" not in existing:
        op.create_table(
        "summary_versions",
        sa.Column("version_id", sa.Text(), primary_key=True),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("profile_id", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("points", sa.Text(), nullable=False, default="[]"),
        sa.Column("structured", sa.Text(), nullable=False, default="{}"),
        sa.Column("source_sha256", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, default="archived"),
        sa.Column("run_id", sa.Text(), nullable=False, default=""),
        sa.Column("created_by", sa.Text(), nullable=False, default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
        )
    sv_indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("summary_versions")} if "summary_versions" in existing else set()
    if "idx_summary_versions_event" not in sv_indexes:
        op.create_index("idx_summary_versions_event", "summary_versions", ["event_id"])
    event_columns = {col["name"] for col in sa.inspect(bind).get_columns("events")}
    for name, column in (
        ("summary_points", sa.Column(name="summary_points", type_=sa.Text(), nullable=False, server_default="[]")),
        ("summary_prompt_profile", sa.Column(name="summary_prompt_profile", type_=sa.Text(), nullable=False, server_default="")),
        ("summary_prompt_version", sa.Column(name="summary_prompt_version", type_=sa.Integer(), nullable=False, server_default="0")),
        ("summary_active_version_id", sa.Column(name="summary_active_version_id", type_=sa.Text(), nullable=False, server_default="")),
    ):
        if name not in event_columns:
            op.add_column("events", column)

    for profile_id, name, version, domain, template in PROFILES:
        bind.execute(
            sa.text(
                "INSERT OR REPLACE INTO prompt_profiles "
                "(profile_id, name, version, domain, template, status, updated_at, updated_by) "
                "VALUES (:id, :name, :version, :domain, :template, 'active', "
                "datetime('now'), 'migration')"
            ),
            {"id": profile_id, "name": name, "version": version,
             "domain": domain, "template": template},
        )
    for rule_id, theme, category, profile_id, priority in RULES:
        bind.execute(
            sa.text(
                "INSERT OR REPLACE INTO prompt_profile_rules "
                "(rule_id, theme, category, subcategory, profile_id, priority, enabled) "
                "VALUES (:id, :theme, :category, '', :profile_id, :priority, 1)"
            ),
            {"id": rule_id, "theme": theme, "category": category,
             "profile_id": profile_id, "priority": priority},
        )


def downgrade() -> None:
    op.execute("DELETE FROM prompt_profile_rules")
    op.execute("DELETE FROM prompt_profiles")
    op.drop_index("idx_summary_versions_event", table_name="summary_versions")
    op.drop_table("summary_versions")
    op.drop_index("idx_prompt_rules_theme", table_name="prompt_profile_rules")
    op.drop_table("prompt_profile_rules")
    op.drop_table("prompt_profiles")
    for column in (
        "summary_active_version_id", "summary_prompt_version",
        "summary_prompt_profile", "summary_points",
    ):
        op.drop_column("events", column)
