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
  action TEXT, model TEXT, rubric TEXT, at TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def transaction(path: str):
    """All-or-nothing write; BEGIN IMMEDIATE serialises concurrent webhooks."""
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()
