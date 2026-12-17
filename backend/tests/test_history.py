"""Tests for SQLite database history endpoint and table sanitization."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import auth, history, main, pipeline
from app.schemas import Inbound


def test_history_timeline_tables_and_sanitization(tmp_path, monkeypatch):
    db_file = tmp_path / "hist.db"
    monkeypatch.setenv("LEADPILOT_DB", str(db_file))
    monkeypatch.setenv("LEADPILOT_MODE", "offline")

    auth.ensure_default_admin(str(db_file))
    pipeline.process(
        Inbound(
            source="website",
            event_id="hist-ev-1",
            name="Rohan",
            email="rohan@example.com",
            message="Hi, I'm Rohan founder of PeakApps. Need a mobile app, budget Rs 3 lakh, launch in 2 weeks.",
        ),
        str(db_file),
    )

    out = main.database_history(limit=50, event_type=None, search=None)
    assert out["table_counts"]["leads"] == 1
    assert out["table_counts"]["events"] == 1
    assert out["table_counts"]["score_history"] == 1
    assert out["table_counts"]["audit"] == 1
    assert out["table_counts"]["users"] == 1

    kinds = {item["kind"] for item in out["timeline"]}
    assert {"score", "audit", "inbound", "activity"}.issubset(kinds)

    # Sanitization check: never leak password hashes or session tokens
    user_row = out["tables"]["users"][0]
    assert "password_hash" not in user_row
    assert "sessions" not in out["tables"]

    score_only = history.get_database_history(str(db_file), event_type="score", search="Rohan")
    assert len(score_only["timeline"]) == 1
    assert score_only["timeline"][0]["kind"] == "score"
