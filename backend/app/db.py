import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads(
  id INTEGER PRIMARY KEY,
  source TEXT,
  name TEXT,
  email TEXT,
  phone TEXT,
  handle TEXT,
  location TEXT,
  status TEXT,
  owner TEXT,
  category TEXT,
  score INTEGER,
  confidence REAL,
  reason TEXT,
  extracted TEXT,
  clarification_count INTEGER DEFAULT 0,
  clarification_asked_at TEXT,
  offered_slots TEXT,
  model TEXT DEFAULT 'none',
  prompt_version TEXT DEFAULT 'none',
  simulation_mode INTEGER DEFAULT 0,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS identities(kind TEXT, value TEXT, lead_id INTEGER, UNIQUE(kind, value));
CREATE TABLE IF NOT EXISTS events(source TEXT, event_id TEXT, lead_id INTEGER, masked_text TEXT,
  received_at TEXT, UNIQUE(source, event_id));
CREATE TABLE IF NOT EXISTS outbound(id INTEGER PRIMARY KEY, lead_id INTEGER, template TEXT, body TEXT,
  key TEXT UNIQUE, status TEXT, attempts INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY,
  lead_id INTEGER,
  reason TEXT,
  state TEXT DEFAULT 'open',
  actor TEXT,
  notes TEXT,
  created_at TEXT,
  resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS activities(lead_id INTEGER, type TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS score_history(
  id INTEGER PRIMARY KEY,
  lead_id INTEGER,
  event_id TEXT,
  score INTEGER,
  category TEXT,
  confidence REAL,
  reason TEXT,
  signals TEXT,
  rubric TEXT,
  at TEXT
);
CREATE TABLE IF NOT EXISTS bookings(
  id INTEGER PRIMARY KEY,
  lead_id INTEGER,
  slot_id TEXT,
  slot_label TEXT,
  meet_link TEXT,
  simulated INTEGER DEFAULT 1,
  status TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS errors(
  id INTEGER PRIMARY KEY,
  ref TEXT,
  stage TEXT,
  error TEXT,
  payload TEXT,
  status TEXT DEFAULT 'open',
  retry_count INTEGER DEFAULT 0,
  at TEXT,
  resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS audit(
  lead_id INTEGER,
  event_id TEXT,
  masked_input TEXT,
  model_output TEXT,
  decision TEXT,
  action TEXT,
  model TEXT,
  prompt_version TEXT DEFAULT 'none',
  prompt_tokens INTEGER DEFAULT 0,
  completion_tokens INTEGER DEFAULT 0,
  total_tokens INTEGER DEFAULT 0,
  latency_ms REAL DEFAULT 0.0,
  rubric TEXT,
  at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  email TEXT UNIQUE,
  name TEXT,
  role TEXT DEFAULT 'reviewer',
  password_hash TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  user_id INTEGER,
  created_at TEXT,
  expires_at TEXT
);
"""

MIGRATIONS = {
    "leads": {
        "email": "TEXT",
        "phone": "TEXT",
        "handle": "TEXT",
        "location": "TEXT",
        "clarification_count": "INTEGER DEFAULT 0",
        "clarification_asked_at": "TEXT",
        "offered_slots": "TEXT",
        "model": "TEXT DEFAULT 'none'",
        "prompt_version": "TEXT DEFAULT 'none'",
        "simulation_mode": "INTEGER DEFAULT 0",
    },
    "reviews": {
        "actor": "TEXT",
        "notes": "TEXT",
        "created_at": "TEXT",
        "resolved_at": "TEXT",
    },
    "errors": {
        "payload": "TEXT",
        "status": "TEXT DEFAULT 'open'",
        "retry_count": "INTEGER DEFAULT 0",
        "resolved_at": "TEXT",
    },
    "audit": {
        "lead_id": "INTEGER",
        "prompt_version": "TEXT DEFAULT 'none'",
        "prompt_tokens": "INTEGER DEFAULT 0",
        "completion_tokens": "INTEGER DEFAULT 0",
        "total_tokens": "INTEGER DEFAULT 0",
        "latency_ms": "REAL DEFAULT 0.0",
    },
}


class DatabaseWriteError(RuntimeError):
    """Raised when SQLite write fails after bounded lock retries."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _migrate(con: sqlite3.Connection) -> None:
    for table, columns in MIGRATIONS.items():
        existing = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for col, ddl in columns.items():
            if col not in existing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def log_fallback_error(ref: str, stage: str, error: str) -> None:
    """Write masked dead-letter record when SQLite itself cannot be written."""
    path = os.getenv("LEADPILOT_FALLBACK_LOG", "leadpilot_errors.jsonl")
    entry = {"ref": ref, "stage": stage, "error": error, "at": now()}
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass


@contextmanager
def transaction(path: str, *, retries: int = 3):
    """All-or-nothing write; BEGIN IMMEDIATE serialises concurrent webhooks with lock retries."""
    con = None
    for attempt in range(retries):
        try:
            con = sqlite3.connect(path, timeout=10, isolation_level=None)
            con.row_factory = sqlite3.Row
            con.executescript(SCHEMA)
            _migrate(con)
            con.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as exc:
            if con is not None:
                con.close()
                con = None
            if attempt < retries - 1 and ("locked" in str(exc).lower() or "busy" in str(exc).lower()):
                time.sleep(0.05 * (attempt + 1))
                continue
            raise DatabaseWriteError(f"SQLite write failure: {type(exc).__name__}: {exc}") from exc
        except sqlite3.Error as exc:
            if con is not None:
                con.close()
            raise DatabaseWriteError(f"SQLite write failure: {type(exc).__name__}: {exc}") from exc

    try:
        yield con
        con.execute("COMMIT")
    except sqlite3.Error as exc:
        if con.in_transaction:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        raise DatabaseWriteError(f"SQLite commit failure: {type(exc).__name__}: {exc}") from exc
    except Exception:
        if con.in_transaction:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        raise
    finally:
        con.close()
