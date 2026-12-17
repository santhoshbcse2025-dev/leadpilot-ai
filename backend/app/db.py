import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, source TEXT, name TEXT, status TEXT, owner TEXT,
  category TEXT, score INTEGER, confidence REAL, reason TEXT, extracted TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS identities(kind TEXT, value TEXT, lead_id INTEGER, UNIQUE(kind, value));
CREATE TABLE IF NOT EXISTS events(source TEXT, event_id TEXT, lead_id INTEGER, masked_text TEXT,
  received_at TEXT, UNIQUE(source, event_id));
CREATE TABLE IF NOT EXISTS outbound(id INTEGER PRIMARY KEY, lead_id INTEGER, template TEXT, body TEXT,
  key TEXT UNIQUE, status TEXT, attempts INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, lead_id INTEGER, reason TEXT, state TEXT DEFAULT 'open');
CREATE TABLE IF NOT EXISTS activities(lead_id INTEGER, type TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY, ref TEXT, stage TEXT, error TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS audit(event_id TEXT, masked_input TEXT, model_output TEXT, decision TEXT,
  action TEXT, model TEXT, prompt_version TEXT DEFAULT 'none', prompt_tokens INTEGER DEFAULT 0,
  completion_tokens INTEGER DEFAULT 0, total_tokens INTEGER DEFAULT 0, latency_ms REAL DEFAULT 0.0,
  rubric TEXT, at TEXT);
"""

AUDIT_EXTRA_COLUMNS = {
    "prompt_version": "TEXT DEFAULT 'none'",
    "prompt_tokens": "INTEGER DEFAULT 0",
    "completion_tokens": "INTEGER DEFAULT 0",
    "total_tokens": "INTEGER DEFAULT 0",
    "latency_ms": "REAL DEFAULT 0.0",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _migrate(con: sqlite3.Connection) -> None:
    cols = {r[1] for r in con.execute("PRAGMA table_info(audit)")}
    for name, ddl in AUDIT_EXTRA_COLUMNS.items():
        if name not in cols:
            con.execute(f"ALTER TABLE audit ADD COLUMN {name} {ddl}")


@contextmanager
def transaction(path: str):
    """All-or-nothing write; BEGIN IMMEDIATE serialises concurrent webhooks."""
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        _migrate(con)
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()
