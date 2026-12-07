"""初始迁移：一次建全事件衍生库所有表。

依据：事件抽取与关联查询方案 v1.5 第 4.3 / 11.2—11.4 节、
详细设计说明书 v1.1 第 4.5 节。表结构一旦发布只通过后续迁移变更。

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-28
"""

from __future__ import annotations

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


DDL = [
    # ---------- 事件核心 ----------
    """
    CREATE TABLE IF NOT EXISTS events (
      event_id        TEXT PRIMARY KEY,
      canonical_title TEXT NOT NULL,
      event_type      TEXT,
      category        TEXT,
      topic_tags      TEXT,
      series_id       TEXT,
      start_date      TEXT,
      end_date        TEXT,
      date_candidates TEXT,
      date_precision  TEXT,
      date_basis      TEXT,
      location        TEXT,
      summary         TEXT,
      importance      TEXT,
      source_count    INTEGER DEFAULT 0,
      status          TEXT DEFAULT 'auto',
      created_at      TEXT,
      updated_at      TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_events_date ON events(start_date)",
    "CREATE INDEX IF NOT EXISTS idx_events_series ON events(series_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_category ON events(category)",
    """
    CREATE TABLE IF NOT EXISTS event_occurrences (
      occurrence_id   TEXT PRIMARY KEY,
      event_id        TEXT NOT NULL REFERENCES events(event_id),
      theme           TEXT NOT NULL,
      article_id      INTEGER NOT NULL,
      source_url      TEXT NOT NULL,
      doc_role        TEXT,
      evidence_quote  TEXT,
      confidence      REAL,
      status          TEXT DEFAULT 'synced',
      UNIQUE(theme, article_id, event_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_occ_article ON event_occurrences(theme, article_id)",
    # ---------- 人物 ----------
    """
    CREATE TABLE IF NOT EXISTS persons (
      person_id       TEXT PRIMARY KEY,
      canonical_name  TEXT NOT NULL,
      aliases         TEXT,
      org             TEXT,
      person_type     TEXT,
      needs_disambiguation INTEGER DEFAULT 0,
      note            TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_person_name ON persons(canonical_name)",
    """
    CREATE TABLE IF NOT EXISTS event_participants (
      event_id        TEXT NOT NULL REFERENCES events(event_id),
      person_id       TEXT NOT NULL REFERENCES persons(person_id),
      role            TEXT NOT NULL,
      role_tier       TEXT,
      evidence_quote  TEXT,
      source_url      TEXT,
      confidence      REAL,
      status          TEXT DEFAULT 'auto',
      PRIMARY KEY (event_id, person_id, role)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_part_person ON event_participants(person_id, role)",
    """
    CREATE TABLE IF NOT EXISTS event_relations (
      relation_id     TEXT PRIMARY KEY,
      from_event      TEXT NOT NULL REFERENCES events(event_id),
      to_event        TEXT NOT NULL REFERENCES events(event_id),
      relation_type   TEXT NOT NULL,
      confidence      REAL,
      evidence_quote  TEXT,
      source_url      TEXT,
      status          TEXT DEFAULT 'auto'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_rel_from ON event_relations(from_event)",
    "CREATE INDEX IF NOT EXISTS idx_rel_to ON event_relations(to_event)",
    """
    CREATE TABLE IF NOT EXISTS series (
      series_id       TEXT PRIMARY KEY,
      name            TEXT,
      first_year      INTEGER,
      last_year       INTEGER,
      event_count     INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS aliases (
      alias           TEXT NOT NULL,
      canonical_id    TEXT NOT NULL,
      alias_type      TEXT,
      context         TEXT,
      PRIMARY KEY (alias, canonical_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS role_assertions (
      assertion_id     TEXT PRIMARY KEY,
      person_id        TEXT NOT NULL REFERENCES persons(person_id),
      role             TEXT,
      org              TEXT,
      valid_from       TEXT,
      valid_to         TEXT,
      evidence_tier    TEXT,
      source_url       TEXT,
      evidence_quote   TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_role_person ON role_assertions(person_id, valid_from)",
    # ---------- 名册 ----------
    """
    CREATE TABLE IF NOT EXISTS roster_snapshots (
      snapshot_id      TEXT PRIMARY KEY,
      source_file      TEXT,
      source_sha256    TEXT,
      observed_period  TEXT,
      date_precision   TEXT DEFAULT 'era',
      row_count        INTEGER,
      dept_count       INTEGER,
      parsed_at        TEXT,
      note             TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS roster_entries (
      entry_id         TEXT PRIMARY KEY,
      snapshot_id      TEXT NOT NULL REFERENCES roster_snapshots(snapshot_id),
      staff_id         TEXT,
      name             TEXT NOT NULL,
      dept             TEXT,
      observed_period  TEXT,
      raw_row          TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_roster_entry_name ON roster_entries(name)",
    """
    CREATE TABLE IF NOT EXISTS person_roster_link (
      person_id        TEXT NOT NULL REFERENCES persons(person_id),
      entry_id         TEXT NOT NULL REFERENCES roster_entries(entry_id),
      match_method     TEXT,
      confidence       REAL,
      PRIMARY KEY (person_id, entry_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS dept_change_events (
      change_id        TEXT PRIMARY KEY,
      person_id        TEXT NOT NULL REFERENCES persons(person_id),
      from_dept        TEXT,
      to_dept          TEXT,
      evidence_snapshots TEXT,
      inferred_period  TEXT,
      status           TEXT DEFAULT 'pending',
      decided_by       TEXT
    )
    """,
    # ---------- 抽取运维 ----------
    """
    CREATE TABLE IF NOT EXISTS extraction_runs (
      run_id           TEXT PRIMARY KEY,
      rule_version     TEXT,
      model_version    TEXT,
      started_at       TEXT,
      finished_at      TEXT,
      counts           TEXT,
      notes            TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS review_queue (
      item_id          TEXT PRIMARY KEY,
      item_type        TEXT,
      ref_id           TEXT,
      reason           TEXT,
      confidence       REAL,
      evidence_quote   TEXT,
      source_url       TEXT,
      decision         TEXT DEFAULT 'pending',
      decided_by       TEXT,
      decided_at       TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_aliases (
      old_event_id     TEXT NOT NULL,
      new_event_id     TEXT NOT NULL,
      reason           TEXT,
      run_id           TEXT,
      PRIMARY KEY (old_event_id, new_event_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_merges (
      merge_id         TEXT PRIMARY KEY,
      survivor_id      TEXT NOT NULL,
      absorbed_id      TEXT NOT NULL,
      evidence         TEXT,
      run_id           TEXT,
      decided_by       TEXT
    )
    """,
    # ---------- 增量与主题 ----------
    """
    CREATE TABLE IF NOT EXISTS source_state (
      theme            TEXT NOT NULL,
      doc_key          TEXT NOT NULL,
      content_sha256   TEXT NOT NULL,
      crawled_at       TEXT,
      last_run_id      TEXT,
      status           TEXT DEFAULT 'synced',
      PRIMARY KEY (theme, doc_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_meta (
      theme                    TEXT PRIMARY KEY,
      last_synced_crawled_at   TEXT,
      last_full_run_id         TEXT,
      last_incremental_run_id  TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS source_themes (
      theme              TEXT PRIMARY KEY,
      name               TEXT,
      db_path            TEXT,
      manifest_sha256    TEXT,
      adapter            TEXT,
      field_map_version  TEXT,
      evidence_tier      TEXT DEFAULT 'S',
      rule_pack          TEXT,
      enabled            INTEGER DEFAULT 0,
      first_run_id       TEXT,
      last_run_id        TEXT,
      note               TEXT
    )
    """,
    # ---------- 系统 ----------
    """
    CREATE TABLE IF NOT EXISTS users (
      user_id           TEXT PRIMARY KEY,
      username          TEXT NOT NULL UNIQUE,
      password_hash     TEXT NOT NULL,
      role              TEXT NOT NULL,
      disabled          INTEGER DEFAULT 0,
      created_at        TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
      log_id            TEXT PRIMARY KEY,
      user_id           TEXT,
      action            TEXT,
      target            TEXT,
      detail            TEXT,
      created_at        TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_audit_user_time ON audit_logs(user_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS revoked_tokens (
      jti               TEXT PRIMARY KEY,
      user_id           TEXT,
      expires_at        TEXT,
      revoked_at        TEXT
    )
    """,
]


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "revoked_tokens", "audit_logs", "users", "source_themes", "source_meta",
        "source_state", "event_merges", "event_aliases", "review_queue",
        "extraction_runs", "dept_change_events", "person_roster_link",
        "roster_entries", "roster_snapshots", "role_assertions", "aliases",
        "series", "event_relations", "event_participants", "persons",
        "event_occurrences", "events",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table}")
