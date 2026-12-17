"""Meeting slot configuration and simulated Google Meet booking helpers."""
import json
import os
import re
import sqlite3
from pathlib import Path

from .db import now


def _default_config_path() -> Path:
    env_path = os.getenv("LEADPILOT_SLOTS_CONFIG")
    if env_path:
        return Path(env_path)
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "config" / "meeting_slots.json").is_file():
        return repo_root / "config" / "meeting_slots.json"
    return Path.cwd() / "config" / "meeting_slots.json"


def load_slots_config(config_path: str | Path | None = None) -> dict:
    path = Path(config_path) if config_path else _default_config_path()
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def available_slots(con: sqlite3.Connection, config_path: str | Path | None = None, limit: int = 3) -> list[dict]:
    cfg = load_slots_config(config_path)
    booked_ids = {
        r["slot_id"]
        for r in con.execute("SELECT slot_id FROM bookings WHERE status='confirmed'")
    }
    free = [s for s in cfg.get("slots", []) if s["id"] not in booked_ids]
    return free[:limit]


def format_slots_text(slots: list[dict]) -> str:
    return ", ".join(f"[{idx}] {slot['label']}" for idx, slot in enumerate(slots, start=1))


def match_slot_reply(message: str, offered_slots: list[dict]) -> dict | None:
    """Match a user's reply to one of the offered slots without inventing availability."""
    text = message.strip().lower()
    if not text or not offered_slots:
        return None

    # Explicit numeric or ordinal selection: "1", "option 2", "slot 3", "first", "second"
    ordinals = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
    for word, idx in ordinals.items():
        if re.search(rf"\b{word}\b", text) and 1 <= idx <= len(offered_slots):
            return offered_slots[idx - 1]

    m = re.search(r"^(?:option|slot|#)?\s*([1-9])\s*[.)]?\s*$|\b(?:option|slot|#)\s*([1-9])\b", text)
    if m:
        idx = int(m.group(1) or m.group(2))
        if 1 <= idx <= len(offered_slots):
            return offered_slots[idx - 1]

    # Match by slot id or day + hour/time token
    for slot in offered_slots:
        if slot["id"].lower() in text or slot["label"].lower() in text:
            return slot
        day = slot.get("day", "").lower()
        short_day = day[:3]
        time_24 = slot.get("time", "")
        hour_24 = int(time_24.split(":")[0]) if ":" in time_24 else None
        hour_12 = (hour_24 - 12) if (hour_24 and hour_24 > 12) else hour_24
        day_match = bool(day and (day in text or re.search(rf"\b{short_day}\b", text)))
        time_tokens = [time_24]
        if hour_12 is not None:
            time_tokens.extend([f"{hour_12}:", f"{hour_12} ", f"{hour_12}am", f"{hour_12}pm"])
        time_match = any(tok and tok in text for tok in time_tokens)
        if day_match and time_match:
            return slot
    return None


def simulated_meet_link(lead_id: int, slot_id: str) -> str:
    clean_slot = re.sub(r"[^a-z0-9]", "", slot_id.lower()) or "slot"
    return f"https://meet.google.com/sim-lead{lead_id:03d}-{clean_slot}"


def create_booking(con: sqlite3.Connection, lead_id: int, slot: dict) -> dict:
    link = simulated_meet_link(lead_id, slot["id"])
    created = now()
    cur = con.execute(
        "INSERT INTO bookings(lead_id, slot_id, slot_label, meet_link, simulated, status, created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (lead_id, slot["id"], slot["label"], link, 1, "confirmed", created),
    )
    con.execute("UPDATE leads SET offered_slots=NULL WHERE id=?", (lead_id,))
    return {
        "id": cur.lastrowid,
        "lead_id": lead_id,
        "slot_id": slot["id"],
        "slot_label": slot["label"],
        "meet_link": link,
        "simulated": True,
        "status": "confirmed",
        "created_at": created,
    }
