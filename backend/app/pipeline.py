"""Capture -> Qualify -> Store -> Score -> Act."""
import json
import re
from datetime import datetime, timedelta, timezone

from . import extractor, guardrails, scoring, state
from .db import now, transaction
from .schemas import Extraction, Inbound

MAX_MESSAGES, WINDOW_DAYS, REVIEW_BELOW = 3, 7, 0.65
# Approved templates only: no prices, dates or availability are invented.
TEMPLATES = {
    "booking": "Hi {name}, thanks for contacting TechNova Solutions! Would you like to schedule a consultation on Google Meet? Reply with a day and time that suit you.",
    "clarify": "Hi {name}, thanks for contacting TechNova Solutions! Could you share your {missing}?",
    "follow_up": "Hi {name}, thanks for your {service} enquiry. Is there anything more you can tell us about your goals?",
    "nurture": "Hi {name}, thanks for reaching out to TechNova Solutions. We're here whenever you have a project in mind.",
}
LABELS = {"website": "website", "mobile": "mobile app", "ai_ml": "AI/ML", "custom": "software"}


def identities(msg: Inbound, x: Extraction) -> list[tuple[str, str]]:
    found = []
    for email in (msg.email, x.email):
        if email:
            found.append(("email", email.strip().lower().rstrip(".")))
    for phone in (msg.phone, x.phone):
        digits = re.sub(r"\D", "", phone or "")[-10:]
        if len(digits) == 10:
            found.append(("phone", digits))
    if msg.handle:
        found.append(("handle", msg.handle.strip().lower().lstrip("@")))
    return list(dict.fromkeys(found))


def process(msg: Inbound, db_path: str) -> dict:
    try:
        result = _process(msg, db_path)
    except Exception as exc:
        with transaction(db_path) as con:  # separate transaction: survives the rollback
            con.execute("INSERT INTO errors(ref,stage,error,at) VALUES(?,?,?,?)",
                        (f"{msg.source}:{msg.event_id}", "pipeline", type(exc).__name__, now()))
        raise
    if result.get("outbound_id"):
        result["delivery"] = deliver(result["outbound_id"], db_path)
    return result


def _process(msg: Inbound, db_path: str) -> dict:
    opt_out = guardrails.is_opt_out(msg.message)
    sensitive = guardrails.sensitive_reason(msg.message)
    clean, injected = guardrails.strip_injection(msg.message)
    x = extractor.extract(clean)
    x.name = x.name or msg.name

    with transaction(db_path) as con:
        seen = con.execute("SELECT lead_id FROM events WHERE source=? AND event_id=?",
                           (msg.source, msg.event_id)).fetchone()
        if seen:
            return {"lead_id": seen["lead_id"], "action": "ignored_repeat"}

        ids = identities(msg, x)
        matches = []
        for kind, value in ids:
            row = con.execute("SELECT lead_id FROM identities WHERE kind=? AND value=?", (kind, value)).fetchone()
            if row and row["lead_id"] not in matches:
                matches.append(row["lead_id"])
        # Prefer an opted-out record so a second identity can never bypass the opt-out.
        leads = [con.execute("SELECT * FROM leads WHERE id=?", (i,)).fetchone() for i in matches]
        lead = next((r for r in leads if r["status"] == "Opted-out"), leads[0] if leads else None)
        if lead is None:
            cur = con.execute("INSERT INTO leads(source,status,owner,extracted,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                              (msg.source, "New", "unassigned", "{}", now(), now()))
            lead = con.execute("SELECT * FROM leads WHERE id=?", (cur.lastrowid,)).fetchone()
        lead_id, status = lead["id"], lead["status"]
        for kind, value in ids:
            con.execute("INSERT OR IGNORE INTO identities VALUES(?,?,?)", (kind, value, lead_id))
        con.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                    (msg.source, msg.event_id, lead_id, guardrails.mask(msg.message), now()))

        # Merge: newer facts win, silence never erases what we already know.
        merged = json.loads(lead["extracted"])
        fresh = x.model_dump(exclude_none=True)
        if x.authority == "unknown":
            fresh.pop("authority")
        if not x.low_intent and (x.budget_inr is not None or x.timeline_days is not None):
            merged["low_intent"] = False
        else:
            fresh["low_intent"] = x.low_intent or merged.get("low_intent", False)
        merged.update(fresh)
        facts = Extraction(**merged)
        has_contact = bool(con.execute("SELECT 1 FROM identities WHERE lead_id=?", (lead_id,)).fetchone())
        s = scoring.score(facts, has_contact)

        def move(new):
            nonlocal status
            status = state.check(status, new)

        def review(reason):
            con.execute("INSERT INTO reviews(lead_id,reason) VALUES(?,?)", (lead_id, reason))

        action, template = "none", None
        if status == "Opted-out":
            action = "suppressed_opted_out"
        elif opt_out:
            move("Opted-out")
            action = "opted_out"
        elif len(matches) > 1:
            review("identity_conflict")
            action = "human_review"
        elif status == "Handed Over":
            review(sensitive or "new_message_on_handed_over_lead")
            action = "human_review"
        else:
            if status != "New" and status != "Qualifying":
                move("Qualifying")
            elif status == "New":
                move("Qualifying")
            if sensitive:
                move("Handed Over")
                review(sensitive)
                action = "human_handover"
            else:
                move("Scored")
                if s["forced_cold"]:
                    action, template = "nurture", "nurture"
                elif s["category"] != "HOT" and s["missing"]:
                    action, template = "ask_clarification", "clarify"
                elif s["confidence"] < REVIEW_BELOW:
                    review("low_confidence")
                    action = "human_review"
                elif s["category"] == "HOT":
                    action, template = "start_booking", "booking"
                elif s["category"] == "WARM":
                    action, template = "follow_up", "follow_up"
                else:
                    action, template = "nurture", "nurture"

        outbound_id = None
        if template:
            since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).isoformat()
            sent = con.execute("SELECT COUNT(*) FROM outbound WHERE lead_id=? AND created_at>?",
                               (lead_id, since)).fetchone()[0]
            if not has_contact:
                review("no_contact_route")
                action = "human_review"
            elif sent >= MAX_MESSAGES:
                action = "blocked_message_limit"
            else:
                body = TEMPLATES[template].format(
                    name=facts.name or "there", service=LABELS.get(facts.service, "project"),
                    missing=" and ".join(s["missing"][:2]))
                outbound_id = con.execute(
                    "INSERT INTO outbound(lead_id,template,body,key,status,created_at) VALUES(?,?,?,?,?,?)",
                    (lead_id, template, body, f"{msg.source}:{msg.event_id}:{template}", "pending", now())).lastrowid
                move({"clarify": "Awaiting Reply", "nurture": "Closed"}.get(template, "Follow-up Sent"))

        decision = {**s, "status": status, "injection_detected": injected, "sensitive": sensitive}
        con.execute("UPDATE leads SET name=?,status=?,category=?,score=?,confidence=?,reason=?,extracted=?,updated_at=? WHERE id=?",
                    (facts.name, status, s["category"], s["score"], s["confidence"], s["reason"],
                     facts.model_dump_json(), now(), lead_id))
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, s["reason"], now()))
        con.execute("INSERT INTO audit VALUES(?,?,?,?,?,?,?,?)",
                    (msg.event_id, guardrails.mask(msg.message), guardrails.mask(x.model_dump_json()),
                     json.dumps(decision), action, extractor.VERSION, scoring.RUBRIC_VERSION, now()))
    return {"lead_id": lead_id, "action": action, "outbound_id": outbound_id,
            "extracted": facts.model_dump(), **decision}


def send(body: str) -> None:
    """Simulated delivery. Replace with Telegram or email later."""


def deliver(outbound_id: int, db_path: str, attempts: int = 3) -> str:
    with transaction(db_path) as con:
        row = con.execute("SELECT o.*, l.status AS lead_status FROM outbound o JOIN leads l ON l.id=o.lead_id WHERE o.id=?",
                          (outbound_id,)).fetchone()
        if row["status"] != "pending":
            return row["status"]
        status, used = ("cancelled", 0) if row["lead_status"] == "Opted-out" else ("failed", 0)
        if status == "failed":
            for used in range(1, attempts + 1):
                try:
                    send(row["body"])
                    status = "simulated_sent"
                    break
                except Exception as exc:
                    error = type(exc).__name__
            else:
                con.execute("INSERT INTO errors(ref,stage,error,at) VALUES(?,?,?,?)",
                            (f"outbound:{outbound_id}", "delivery", error, now()))
        con.execute("UPDATE outbound SET status=?, attempts=? WHERE id=?", (status, used, outbound_id))
    return status
