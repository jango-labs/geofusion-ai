"""SQLite persistence. Separate tables for reusable definitions vs. execution records vs. cases (spec K)."""
from __future__ import annotations
import json, sqlite3, threading
from contextlib import contextmanager
from . import config

SCHEMA = """
PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS query_templates(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT DEFAULT '', category TEXT DEFAULT 'custom',
  prompt TEXT NOT NULL, geography TEXT DEFAULT '{}', time_window TEXT DEFAULT '{}', sources TEXT DEFAULT '[]',
  layer_settings TEXT DEFAULT '{}', plan TEXT DEFAULT '{}', is_system INTEGER DEFAULT 0, featured_key TEXT,
  capabilities TEXT DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS query_executions(
  id TEXT PRIMARY KEY, template_id TEXT REFERENCES query_templates(id) ON DELETE SET NULL,
  prompt TEXT, params TEXT, status TEXT, mode TEXT, started_at TEXT, finished_at TEXT,
  result TEXT, provenance TEXT, tool_calls TEXT, warnings TEXT, narrative TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS source_status(
  source_id TEXT PRIMARY KEY, last_ok_at TEXT, last_attempt_at TEXT, last_error TEXT, last_count INTEGER, last_state TEXT);
CREATE TABLE IF NOT EXISTS observations_retained(
  id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL, external_id TEXT, observed_at TEXT, retrieved_at TEXT NOT NULL,
  lon REAL, lat REAL, props TEXT, UNIQUE(source_id, external_id, observed_at));
CREATE INDEX IF NOT EXISTS ix_obs_src_time ON observations_retained(source_id, observed_at);
CREATE TABLE IF NOT EXISTS ac_obs(
  hex TEXT NOT NULL, t INTEGER NOT NULL, lon REAL, lat REAL, alt_ft REAL, gs_kt REAL, trk REAL, vr_fpm REAL, src TEXT, gnd INTEGER DEFAULT 0, PRIMARY KEY(hex, t)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_acobs_t ON ac_obs(t);
CREATE TABLE IF NOT EXISTS cases(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT DEFAULT '', tags TEXT DEFAULT '[]', notes TEXT DEFAULT '',
  bookmarks TEXT DEFAULT '[]', map_state TEXT DEFAULT '{}', timeline_range TEXT DEFAULT '{}', linked_executions TEXT DEFAULT '[]',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entities(
  id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases(id) ON DELETE CASCADE, type TEXT NOT NULL, label TEXT NOT NULL,
  source_id TEXT, external_id TEXT, geometry TEXT, props TEXT DEFAULT '{}', observed_at TEXT, state TEXT, record_url TEXT,
  UNIQUE(case_id, source_id, external_id, type));
CREATE TABLE IF NOT EXISTS relationships(
  id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases(id) ON DELETE CASCADE,
  from_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE, to_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  relation TEXT NOT NULL, basis TEXT NOT NULL CHECK(basis IN ('observed','derived','inferred','analyst')),
  method TEXT NOT NULL, params TEXT DEFAULT '{}', result TEXT DEFAULT '{}', evidence_ids TEXT DEFAULT '[]', status TEXT DEFAULT 'verified',
  created_at TEXT NOT NULL, UNIQUE(case_id, from_id, to_id, relation));
CREATE TABLE IF NOT EXISTS case_items(
  id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases(id) ON DELETE CASCADE, kind TEXT NOT NULL, ref_id TEXT, payload TEXT, added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence_links(
  id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases(id) ON DELETE CASCADE, entity_id TEXT REFERENCES entities(id) ON DELETE CASCADE,
  source_id TEXT, record_url TEXT, excerpt TEXT, observed_at TEXT, retrieved_at TEXT, execution_id TEXT);
CREATE TABLE IF NOT EXISTS hypotheses(
  id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases(id) ON DELETE CASCADE, text TEXT NOT NULL, model TEXT,
  status TEXT DEFAULT 'proposed', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reports(
  id TEXT PRIMARY KEY, title TEXT, execution_id TEXT, case_id TEXT, path TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.ensure_dirs()
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
    return _conn


def reset_for_tests(path) -> None:
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = sqlite3.connect(path, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.executescript(SCHEMA)


@contextmanager
def tx():
    with _lock:
        c = conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def rows(sql: str, args: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql: str, args: tuple = ()) -> dict | None:
    r = rows(sql, args)
    return r[0] if r else None


def jd(v) -> str:
    return json.dumps(v, default=str, separators=(",", ":"))


def jl(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except Exception:
        return default
