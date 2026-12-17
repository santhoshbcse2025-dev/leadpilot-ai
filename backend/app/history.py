"""Unified SQLite history timeline and sanitized table inspector."""
from typing import Optional

from .db import transaction

ALL_TABLES = (
    "leads",
    "events",
    "identities",
    "outbound",
    "reviews",
    "activities",
    "score_history",
    "bookings",
    "errors",
    "audit",
    "users",
    "sessions",
)


def _fetch_dicts(con, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in con.execute(sql, params).fetchall()]


def get_database_history(
    db_path: str,
    *,
    limit: int = 100,
    event_type: Optional[str] = None,
    search: Optional[str] = None,
) -> dict:
    """Return SQLite table counts, chronological timeline, and sanitized table snapshots."""
    safe_limit = max(1, min(limit, 500))
    needle = (search or "").strip().lower()
    kind_filter = (event_type or "").strip().lower()

    with transaction(db_path) as con:
        table_counts = {
            tbl: int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            for tbl in ALL_TABLES
        }

        all_leads = _fetch_dicts(
            con,
            "SELECT id, source, name, email, phone, handle, location, status, owner, category, score, confidence, reason, model, prompt_version, simulation_mode, created_at, updated_at FROM leads ORDER BY id DESC",
        )
        leads_map = {row["id"]: row for row in all_leads}

        def enrich(row: dict, kind: str, title: str, detail: str, at: str) -> dict:
            lead = leads_map.get(row.get("lead_id")) or {}
            return {
                "kind": kind,
                "lead_id": row.get("lead_id"),
                "lead_name": lead.get("name") or lead.get("handle") or lead.get("email") or "Anonymous",
                "lead_category": lead.get("category"),
                "lead_status": lead.get("status"),
                "title": title,
                "detail": detail,
                "at": at or "",
            }

        activities = _fetch_dicts(con, "SELECT lead_id, type, detail, at FROM activities ORDER BY rowid DESC LIMIT ?", (safe_limit,))
        scores = _fetch_dicts(con, "SELECT id, lead_id, event_id, score, category, confidence, reason, signals, rubric, at FROM score_history ORDER BY id DESC LIMIT ?", (safe_limit,))
        audits = _fetch_dicts(con, "SELECT lead_id, event_id, masked_input, decision, action, model, prompt_version, prompt_tokens, completion_tokens, total_tokens, latency_ms, rubric, at FROM audit ORDER BY rowid DESC LIMIT ?", (safe_limit,))
        bookings = _fetch_dicts(con, "SELECT id, lead_id, slot_id, slot_label, meet_link, simulated, status, created_at FROM bookings ORDER BY id DESC LIMIT ?", (safe_limit,))
        reviews_rows = _fetch_dicts(con, "SELECT id, lead_id, reason, state, actor, notes, created_at, resolved_at FROM reviews ORDER BY id DESC LIMIT ?", (safe_limit,))
        events_rows = _fetch_dicts(con, "SELECT source, event_id, lead_id, masked_text, received_at FROM events ORDER BY rowid DESC LIMIT ?", (safe_limit,))
        errors_rows = _fetch_dicts(con, "SELECT id, ref, stage, error, status, retry_count, at, resolved_at FROM errors ORDER BY id DESC LIMIT ?", (safe_limit,))
        outbound_rows = _fetch_dicts(con, "SELECT id, lead_id, template, body, status, attempts, created_at FROM outbound ORDER BY id DESC LIMIT ?", (safe_limit,))
        identities_rows = _fetch_dicts(con, "SELECT kind, value, lead_id FROM identities ORDER BY rowid DESC LIMIT ?", (safe_limit,))
        users_rows = _fetch_dicts(con, "SELECT id, email, name, role, created_at FROM users ORDER BY id DESC LIMIT ?", (safe_limit,))

    timeline: list[dict] = []
    for r in activities:
        timeline.append(enrich(r, "activity", r["type"], r["detail"], r["at"]))
    for r in scores:
        timeline.append(enrich(r, "score", f"{r['category']} ({r['score']}/100)", r["reason"], r["at"]))
    for r in audits:
        timeline.append(
            enrich(
                r,
                "audit",
                f"{r['action']} [{r['model']}]",
                f"decision={r['decision']}, tokens={r['total_tokens']}, latency={round(float(r['latency_ms'] or 0), 1)}ms",
                r["at"],
            )
        )
    for r in bookings:
        timeline.append(enrich(r, "booking", f"Booking {r['status']}: {r['slot_label']}", r["meet_link"], r["created_at"]))
    for r in reviews_rows:
        timeline.append(
            enrich(
                r,
                "review",
                f"Review {r['state']}: {r['reason']}",
                r.get("notes") or (f"actor={r['actor']}" if r.get("actor") else "Pending human triage"),
                r.get("resolved_at") or r["created_at"],
            )
        )
    for r in events_rows:
        timeline.append(enrich(r, "inbound", f"Inbound {r['source']} ({r['event_id']})", r["masked_text"], r["received_at"]))

    if kind_filter and kind_filter != "all":
        timeline = [item for item in timeline if item["kind"] == kind_filter]
    if needle:
        timeline = [
            item
            for item in timeline
            if needle in f"{item['lead_name']} {item['title']} {item['detail']} {item['kind']}".lower()
        ]
    timeline.sort(key=lambda x: x["at"], reverse=True)

    return {
        "db_path": db_path,
        "table_counts": table_counts,
        "timeline": timeline[:safe_limit],
        "tables": {
            "leads": all_leads[:safe_limit],
            "score_history": scores,
            "activities": activities,
            "audit": audits,
            "bookings": bookings,
            "reviews": reviews_rows,
            "events": events_rows,
            "outbound": outbound_rows,
            "errors": errors_rows,
            "identities": identities_rows,
            "users": users_rows,
        },
    }
