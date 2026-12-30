"""SQLite storage. UTC everywhere in the database, India time only for display."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config

SCHEMA_VERSION = 5

SCHEMA = """
CREATE TABLE briefs (
  id INTEGER PRIMARY KEY,
  goal TEXT CHECK (goal IN ('awareness','attention','product_promotion','emotion')),
  product TEXT NOT NULL DEFAULT '',
  feeling TEXT NOT NULL DEFAULT '',
  language TEXT NOT NULL DEFAULT 'Hinglish',
  audience TEXT NOT NULL DEFAULT '',
  occasion TEXT NOT NULL DEFAULT '',
  crew TEXT NOT NULL DEFAULT '1-2 people',
  location TEXT NOT NULL DEFAULT 'One location',
  time_budget TEXT NOT NULL DEFAULT '',
  constraints TEXT NOT NULL DEFAULT '',
  truths_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE sources (
  id INTEGER PRIMARY KEY,
  brief_id INTEGER NOT NULL REFERENCES briefs(id) ON DELETE CASCADE,
  platform TEXT NOT NULL CHECK (platform IN ('instagram','youtube')),
  content_id TEXT NOT NULL,
  url TEXT NOT NULL,
  publisher TEXT NOT NULL DEFAULT '',
  published_at TEXT,
  notes TEXT NOT NULL DEFAULT '',
  jota_fit INTEGER CHECK (jota_fit BETWEEN 0 AND 5),
  added_at TEXT NOT NULL,
  UNIQUE (brief_id, platform, content_id)
);

-- Every observation is kept. NULL means unknown and is never the same as 0.
CREATE TABLE snapshots (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  captured_at TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('manual','youtube_api')),
  views INTEGER CHECK (views IS NULL OR views >= 0),
  likes INTEGER CHECK (likes IS NULL OR likes >= 0),
  comments INTEGER CHECK (comments IS NULL OR comments >= 0),
  saves INTEGER CHECK (saves IS NULL OR saves >= 0),
  shares INTEGER CHECK (shares IS NULL OR shares >= 0),
  reposts INTEGER CHECK (reposts IS NULL OR reposts >= 0),
  subscribers INTEGER CHECK (subscribers IS NULL OR subscribers >= 0),
  duration_s INTEGER CHECK (duration_s IS NULL OR duration_s >= 0)
);

CREATE TABLE packets (
  id TEXT PRIMARY KEY,
  brief_id INTEGER NOT NULL REFERENCES briefs(id),
  parent_packet_id TEXT REFERENCES packets(id),
  version INTEGER NOT NULL DEFAULT 1,
  goal TEXT NOT NULL,
  product TEXT NOT NULL,
  data_json TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL,
  result_json TEXT,
  result_saved_at TEXT
);

CREATE TABLE ideas (
  id INTEGER PRIMARY KEY,
  packet_id TEXT NOT NULL REFERENCES packets(id),
  idea_id TEXT NOT NULL,
  rank INTEGER NOT NULL,
  format_id TEXT NOT NULL,
  medium TEXT NOT NULL CHECK (medium IN ('static','video')),
  hook TEXT NOT NULL,
  title TEXT NOT NULL,
  is_recommended INTEGER NOT NULL DEFAULT 0,
  payload_json TEXT NOT NULL,
  UNIQUE (packet_id, idea_id)
);

CREATE TABLE decisions (
  id INTEGER PRIMARY KEY,
  packet_id TEXT NOT NULL REFERENCES packets(id),
  idea_row_id INTEGER NOT NULL REFERENCES ideas(id),
  verdict TEXT NOT NULL CHECK (verdict IN ('approve','revise','reject')),
  reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
  revision_packet_id TEXT REFERENCES packets(id),
  decided_at TEXT NOT NULL
);

CREATE INDEX idx_sources_brief ON sources(brief_id);
CREATE INDEX idx_snapshots_source ON snapshots(source_id, captured_at);
CREATE INDEX idx_decisions_idea ON decisions(idea_row_id, decided_at);
"""


# v2 (release 1.2): Explore -> Learn -> Create. Additive only. Old rows are untouched.
MIGRATION_V2 = [
    """CREATE TABLE lib_refs (
      id INTEGER PRIMARY KEY,
      platform TEXT NOT NULL CHECK (platform IN ('instagram','youtube')),
      content_id TEXT NOT NULL,
      url TEXT NOT NULL,
      origin TEXT NOT NULL CHECK (origin IN ('manual','discover','imported')),
      saved_at TEXT NOT NULL,
      UNIQUE (platform, content_id)
    )""",
    """CREATE TABLE learn_sessions (
      id TEXT PRIMARY KEY,
      ref_id INTEGER NOT NULL REFERENCES lib_refs(id) ON DELETE CASCADE,
      parent_session_id TEXT REFERENCES learn_sessions(id) ON DELETE SET NULL,
      reactions_json TEXT NOT NULL DEFAULT '[]',
      answers_json TEXT NOT NULL DEFAULT '{}',
      skipped_json TEXT NOT NULL DEFAULT '[]',
      materials TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      exported_at TEXT,
      packet_sha256 TEXT
    )""",
    """CREATE TABLE lessons (
      id INTEGER PRIMARY KEY,
      session_id TEXT NOT NULL REFERENCES learn_sessions(id) ON DELETE CASCADE,
      ref_id INTEGER NOT NULL REFERENCES lib_refs(id) ON DELETE CASCADE,
      parent_lesson_id INTEGER REFERENCES lessons(id) ON DELETE SET NULL,
      status TEXT NOT NULL CHECK (status IN ('needs_observation','lesson')),
      payload_json TEXT NOT NULL,
      verdict TEXT NOT NULL CHECK (verdict IN ('pending','agreed','corrected','rejected','saved')),
      corrected_lesson TEXT,
      tags_json TEXT NOT NULL DEFAULT '[]',
      created_at TEXT NOT NULL,
      decided_at TEXT
    )""",
    "CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)",
    "ALTER TABLE briefs ADD COLUMN lesson_id INTEGER REFERENCES lessons(id) ON DELETE SET NULL",
    "CREATE INDEX idx_sessions_ref ON learn_sessions(ref_id)",
    "CREATE INDEX idx_lessons_ref ON lessons(ref_id)",
]


# v3 (release 1.3): creative breakdowns and published-result logging. Additive only.
MIGRATION_V3 = [
    "ALTER TABLE learn_sessions ADD COLUMN breakdown_exported_at TEXT",
    """CREATE TABLE breakdowns (
      id INTEGER PRIMARY KEY,
      session_id TEXT NOT NULL UNIQUE REFERENCES learn_sessions(id) ON DELETE CASCADE,
      ref_id INTEGER NOT NULL REFERENCES lib_refs(id) ON DELETE CASCADE,
      status TEXT NOT NULL CHECK (status IN ('needs_observation','breakdown')),
      payload_json TEXT NOT NULL,
      created_at TEXT NOT NULL
    )""",
    """CREATE TABLE post_results (
      id INTEGER PRIMARY KEY,
      packet_id TEXT NOT NULL REFERENCES packets(id),
      idea_row_id INTEGER NOT NULL REFERENCES ideas(id),
      posted_on TEXT NOT NULL,
      platform TEXT NOT NULL CHECK (platform IN ('instagram','youtube','other')),
      post_url TEXT,
      metric TEXT NOT NULL CHECK (length(trim(metric)) > 0),
      value REAL NOT NULL CHECK (value >= 0),
      denominator_label TEXT,
      denominator_value REAL CHECK (denominator_value IS NULL OR denominator_value > 0),
      window_hours INTEGER NOT NULL CHECK (window_hours > 0),
      note TEXT NOT NULL DEFAULT '',
      recorded_at TEXT NOT NULL
    )""",
    "CREATE INDEX idx_results_idea ON post_results(idea_row_id)",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_display(iso_utc: str | None) -> str:
    if not iso_utc:
        return "unknown"
    dt = datetime.fromisoformat(iso_utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(config.DISPLAY_TZ)).strftime("%d %b %Y, %I:%M %p IST")


def _backup(path: Path, version: int) -> Path:
    """Copy the database before any schema change. Uses SQLite's backup API, safe while open."""
    folder = path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = folder / f"jota-v{version}-{stamp}.db"
    src = sqlite3.connect(path)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return target


MIGRATION_V4 = [
    """CREATE TABLE analyses (
      id INTEGER PRIMARY KEY,
      ref_id INTEGER NOT NULL REFERENCES lib_refs(id) ON DELETE CASCADE,
      content_id TEXT NOT NULL,
      model TEXT NOT NULL,
      prompt_hash TEXT NOT NULL,
      comments_hash TEXT NOT NULL,
      comments_count INTEGER NOT NULL CHECK (comments_count >= 0),
      payload_json TEXT NOT NULL,
      usage_json TEXT NOT NULL DEFAULT '{}',
      created_at TEXT NOT NULL
    )""",
    "CREATE INDEX idx_analyses_key ON analyses(content_id, prompt_hash, comments_hash)",
    """CREATE TABLE analysis_lessons (
      id INTEGER PRIMARY KEY,
      analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
      lesson_no INTEGER NOT NULL CHECK (lesson_no BETWEEN 1 AND 3),
      payload_json TEXT NOT NULL,
      note TEXT NOT NULL DEFAULT '',
      saved_at TEXT NOT NULL,
      UNIQUE (analysis_id, lesson_no)
    )""",
    """CREATE TABLE analysis_adaptations (
      id INTEGER PRIMARY KEY,
      analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
      goal TEXT NOT NULL,
      product TEXT NOT NULL,
      language TEXT NOT NULL DEFAULT '',
      model TEXT NOT NULL,
      prompt_hash TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      created_at TEXT NOT NULL
    )""",
]


# v5 (release 1.6): autonomous analysis queue, governance log, creative memory. Additive only.
MIGRATION_V5 = [
    "ALTER TABLE analyses ADD COLUMN schema_version INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE analyses ADD COLUMN status TEXT NOT NULL DEFAULT 'ready'",
    "ALTER TABLE analyses ADD COLUMN issues_json TEXT NOT NULL DEFAULT '[]'",
    "ALTER TABLE lib_refs ADD COLUMN kept INTEGER NOT NULL DEFAULT 1",
    """CREATE TABLE analysis_jobs (
      id INTEGER PRIMARY KEY,
      content_id TEXT NOT NULL,
      ref_id INTEGER REFERENCES lib_refs(id) ON DELETE CASCADE,
      status TEXT NOT NULL CHECK (status IN ('queued','analysing','validating','ready','partial','failed','quota_reached','skipped')),
      source TEXT NOT NULL DEFAULT 'auto' CHECK (source IN ('auto','manual')),
      attempts INTEGER NOT NULL DEFAULT 0,
      calls INTEGER NOT NULL DEFAULT 0,
      reason TEXT NOT NULL DEFAULT '',
      analysis_id INTEGER REFERENCES analyses(id) ON DELETE SET NULL,
      queued_at TEXT NOT NULL,
      started_at TEXT,
      called_on TEXT,
      finished_at TEXT,
      next_attempt_at TEXT
    )""",
    "CREATE UNIQUE INDEX idx_jobs_active ON analysis_jobs(content_id) WHERE status IN ('queued','analysing','validating')",
    "CREATE INDEX idx_jobs_status ON analysis_jobs(status, queued_at)",
    """CREATE TABLE governance_log (
      id INTEGER PRIMARY KEY,
      job_id INTEGER REFERENCES analysis_jobs(id) ON DELETE CASCADE,
      stage TEXT NOT NULL CHECK (stage IN ('pre','call','post')),
      check_name TEXT NOT NULL,
      outcome TEXT NOT NULL CHECK (outcome IN ('pass','warn','fail')),
      detail TEXT NOT NULL DEFAULT '',
      at TEXT NOT NULL
    )""",
    """CREATE TABLE memory_items (
      id INTEGER PRIMARY KEY,
      kind TEXT NOT NULL CHECK (kind IN ('observed_technique','psychological_hypothesis','storytelling_pattern','rejected_recommendation')),
      text TEXT NOT NULL,
      classification TEXT NOT NULL DEFAULT '',
      confidence TEXT NOT NULL DEFAULT '',
      section TEXT NOT NULL DEFAULT '',
      analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
      ref_id INTEGER REFERENCES lib_refs(id) ON DELETE CASCADE,
      status TEXT NOT NULL DEFAULT 'ai' CHECK (status IN ('ai','approved','rejected')),
      note TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      decided_at TEXT,
      UNIQUE (analysis_id, section, text)
    )""",
]


def _run(conn: sqlite3.Connection, statements: list[str], new_version: int) -> None:
    """All statements and the version bump commit together, or none do."""
    previous = conn.isolation_level
    conn.isolation_level = None  # explicit BEGIN/COMMIT for the migration only
    try:
        conn.execute("BEGIN")
        try:
            for stmt in statements:
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {new_version}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.isolation_level = previous


def _v1_statements() -> list[str]:
    return [s.strip() for s in SCHEMA.split(";") if s.strip()]


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists() and path.stat().st_size > 0
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        conn.close()
        raise RuntimeError(f"Database schema version {version} is newer than this build supports.")
    chain = [(1, MIGRATION_V2), (2, MIGRATION_V3), (3, MIGRATION_V4), (4, MIGRATION_V5)]
    if version == 0 and not existed:
        _run(conn, _v1_statements() + MIGRATION_V2 + MIGRATION_V3 + MIGRATION_V4 + MIGRATION_V5, SCHEMA_VERSION)  # fresh install, nothing to back up
    elif 1 <= version < SCHEMA_VERSION:
        _backup(path, version)
        _run(conn, [x for v, m in chain if v >= version for x in m], SCHEMA_VERSION)
    elif version == 0:
        conn.close()
        raise RuntimeError("Database file exists but has no schema version. Refusing to touch it.")
    return conn
