"""Capture -> Qualify -> Store -> Score -> Act."""
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from . import extractor, guardrails, llm, scoring, state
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


def _seen_event_lead_id(source: str, event_id: str, db_path: str) -> int | None:
    if db_path != ":memory:" and not os.path.exists(db_path):
        return None
    con = sqlite3.connect(db_path, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "SELECT lead_id FROM events WHERE source=? AND event_id=?",
            (source, event_id),
        ).fetchone()
        return row["lead_id"] if row else None
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


def _upsert_lead_shell(con: sqlite3.Connection, msg: Inbound, ids: list[tuple[str, str]]):
    matches = []
    for kind, value in ids:
        row = con.execute("SELECT lead_id FROM identities WHERE kind=? AND value=?", (kind, value)).fetchone()
        if row and row["lead_id"] not in matches:
            matches.append(row["lead_id"])
    # Prefer an opted-out record so a second identity can never bypass the opt-out.
    leads = [con.execute("SELECT * FROM leads WHERE id=?", (i,)).fetchone() for i in matches]
    lead = next((r for r in leads if r["status"] == "Opted-out"), leads[0] if leads else None)
    if lead is None:
        cur = con.execute(
            "INSERT INTO leads(source,status,owner,extracted,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (msg.source, "New", "unassigned", "{}", now(), now()),
        )
        lead = con.execute("SELECT * FROM leads WHERE id=?", (cur.lastrowid,)).fetchone()
    lead_id = lead["id"]
    for kind, value in ids:
        con.execute("INSERT OR IGNORE INTO identities VALUES(?,?,?)", (kind, value, lead_id))
    con.execute(
        "INSERT INTO events VALUES(?,?,?,?,?)",
        (msg.source, msg.event_id, lead_id, guardrails.mask(msg.message), now()),
    )
    return lead, matches


def _handle_extraction_failure(
    msg: Inbound,
    db_path: str,
    exc: llm.QualificationError,
    *,
    injected: bool,
) -> dict:
    x = Extraction(name=msg.name, email=msg.email, phone=msg.phone)
    ids = identities(msg, x)
    safe_reason = guardrails.mask(exc.reason)
    with transaction(db_path) as con:
        seen = con.execute(
            "SELECT lead_id FROM events WHERE source=? AND event_id=?",
            (msg.source, msg.event_id),
        ).fetchone()
        if seen:
            return {"lead_id": seen["lead_id"], "action": "ignored_repeat", "simulation_mode": False}
        lead, _ = _upsert_lead_shell(con, msg, ids)
        lead_id, status = lead["id"], lead["status"]

        if status == "Opted-out":
            action = "suppressed_opted_out"
        else:
            if status != "Handed Over":
                if status != "Qualifying":
                    status = state.check(status, "Qualifying")
                status = state.check(status, "Handed Over")
            con.execute("INSERT INTO reviews(lead_id,reason) VALUES(?,?)", (lead_id, "llm_extraction_failed"))
            action = "human_review"

        con.execute(
            "INSERT INTO errors(ref,stage,error,at) VALUES(?,?,?,?)",
            (f"{msg.source}:{msg.event_id}", "llm_extract", safe_reason, now()),
        )
        decision = {
            "status": status,
            "injection_detected": injected,
            "sensitive": None,
            "error": safe_reason,
            "repair_attempted": exc.repair_attempted,
        }
        con.execute(
            "UPDATE leads SET name=COALESCE(?, name), status=?, updated_at=? WHERE id=?",
            (msg.name, status, now(), lead_id),
        )
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, safe_reason, now()))
        con.execute(
            "INSERT INTO audit(event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                msg.event_id,
                guardrails.mask(msg.message),
                exc.masked_raw or "{}",
                json.dumps(decision),
                action,
                exc.model,
                exc.prompt_version,
                exc.usage.prompt_tokens,
                exc.usage.completion_tokens,
                exc.usage.total_tokens,
                exc.latency_ms,
                scoring.RUBRIC_VERSION,
                now(),
            ),
        )
    return {
        "lead_id": lead_id,
        "action": action,
        "status": status,
        "error_queued": True,
        "error_reason": safe_reason,
        "repair_attempted": exc.repair_attempted,
        "simulation_mode": False,
        "model": exc.model,
        "prompt_version": exc.prompt_version,
        "prompt_tokens": exc.usage.prompt_tokens,
        "completion_tokens": exc.usage.completion_tokens,
        "total_tokens": exc.usage.total_tokens,
        "latency_ms": exc.latency_ms,
    }


def process(
    msg: Inbound,
    db_path: str,
    *,
    mode: str | None = None,
    provider: llm.LLMProvider | None = None,
    prompt_version: str | None = None,
) -> dict:
    try:
        result = _process(msg, db_path, mode=mode, provider=provider, prompt_version=prompt_version)
    except llm.QualificationError as exc:
        return _handle_extraction_failure(
            msg,
            db_path,
            exc,
            injected=guardrails.strip_injection(msg.message)[1],
        )
    except Exception as exc:
        with transaction(db_path) as con:  # separate transaction: survives the rollback
            con.execute(
                "INSERT INTO errors(ref,stage,error,at) VALUES(?,?,?,?)",
                (f"{msg.source}:{msg.event_id}", "pipeline", type(exc).__name__, now()),
            )
        raise
    if result.get("outbound_id"):
        result["delivery"] = deliver(result["outbound_id"], db_path)
    return result


def _process(
    msg: Inbound,
    db_path: str,
    *,
    mode: str | None = None,
    provider: llm.LLMProvider | None = None,
    prompt_version: str | None = None,
) -> dict:
    existing_lead = _seen_event_lead_id(msg.source, msg.event_id, db_path)
    if existing_lead is not None:
        return {"lead_id": existing_lead, "action": "ignored_repeat"}

    opt_out = guardrails.is_opt_out(msg.message)
    sensitive = guardrails.sensitive_reason(msg.message)
    clean, injected = guardrails.strip_injection(msg.message)

    evidence: dict[str, str] = {}
    repair_attempted = False
    usage = llm.TokenUsage()
    latency_ms = 0.0
    simulation_mode = False

    if opt_out or sensitive:
        x = Extraction(name=msg.name, email=msg.email, phone=msg.phone)
        model_used = "guardrail-deterministic"
        prompt_ver = "guardrails-v1"
    else:
        active_provider = provider
        if active_provider is None and mode != "offline":
            active_provider = llm.provider_from_env()
            if mode == "llm" and active_provider is None:
                raise llm.LLMConfigError("mode='llm' requested, but no LLM provider is configured.")

        if active_provider is not None:
            q = llm.qualify(
                clean,
                msg.source,
                active_provider,
                prompt_version=prompt_version,
                sender_name=msg.name,
                sender_handle=msg.handle,
            )
            x = q.output.to_extraction()
            evidence = q.output.evidence
            model_used = q.model
            prompt_ver = q.prompt_version
            usage = q.usage
            latency_ms = q.latency_ms
            repair_attempted = q.repair_attempted
        else:
            t0 = time.perf_counter()
            x = extractor.extract(clean)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            simulation_mode = True
            model_used = f"{extractor.VERSION} (offline simulation)"
            prompt_ver = extractor.VERSION

    x.name = x.name or msg.name

    with transaction(db_path) as con:
        seen = con.execute(
            "SELECT lead_id FROM events WHERE source=? AND event_id=?",
            (msg.source, msg.event_id),
        ).fetchone()
        if seen:
            return {"lead_id": seen["lead_id"], "action": "ignored_repeat"}

        ids = identities(msg, x)
        lead, matches = _upsert_lead_shell(con, msg, ids)
        lead_id, status = lead["id"], lead["status"]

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
            sent = con.execute(
                "SELECT COUNT(*) FROM outbound WHERE lead_id=? AND created_at>?",
                (lead_id, since),
            ).fetchone()[0]
            if not has_contact:
                review("no_contact_route")
                action = "human_review"
            elif sent >= MAX_MESSAGES:
                action = "blocked_message_limit"
            else:
                body = TEMPLATES[template].format(
                    name=facts.name or "there",
                    service=LABELS.get(facts.service, "project"),
                    missing=" and ".join(s["missing"][:2]),
                )
                outbound_id = con.execute(
                    "INSERT INTO outbound(lead_id,template,body,key,status,created_at) VALUES(?,?,?,?,?,?)",
                    (lead_id, template, body, f"{msg.source}:{msg.event_id}:{template}", "pending", now()),
                ).lastrowid
                move({"clarify": "Awaiting Reply", "nurture": "Closed"}.get(template, "Follow-up Sent"))

        decision = {**s, "status": status, "injection_detected": injected, "sensitive": sensitive}
        audit_payload = (
            json.dumps({"extraction": x.model_dump(), "evidence": evidence})
            if evidence
            else x.model_dump_json()
        )
        con.execute(
            "UPDATE leads SET name=?,status=?,category=?,score=?,confidence=?,reason=?,extracted=?,updated_at=? WHERE id=?",
            (
                facts.name,
                status,
                s["category"],
                s["score"],
                s["confidence"],
                s["reason"],
                facts.model_dump_json(),
                now(),
                lead_id,
            ),
        )
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, s["reason"], now()))
        con.execute(
            "INSERT INTO audit(event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                msg.event_id,
                guardrails.mask(msg.message),
                guardrails.mask(audit_payload),
                json.dumps(decision),
                action,
                model_used,
                prompt_ver,
                usage.prompt_tokens,
                usage.completion_tokens,
                usage.total_tokens,
                latency_ms,
                scoring.RUBRIC_VERSION,
                now(),
            ),
        )
    return {
        "lead_id": lead_id,
        "action": action,
        "outbound_id": outbound_id,
        "extracted": facts.model_dump(),
        "evidence": evidence,
        "simulation_mode": simulation_mode,
        "model": model_used,
        "prompt_version": prompt_ver,
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
        "latency_ms": latency_ms,
        "repair_attempted": repair_attempted,
        **decision,
    }


def send(body: str) -> None:
    """Simulated delivery. Replace with Telegram or email later."""


def deliver(outbound_id: int, db_path: str, attempts: int = 3) -> str:
    with transaction(db_path) as con:
        row = con.execute(
            "SELECT o.*, l.status AS lead_status FROM outbound o JOIN leads l ON l.id=o.lead_id WHERE o.id=?",
            (outbound_id,),
        ).fetchone()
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
                con.execute(
                    "INSERT INTO errors(ref,stage,error,at) VALUES(?,?,?,?)",
                    (f"outbound:{outbound_id}", "delivery", error, now()),
                )
        con.execute("UPDATE outbound SET status=?, attempts=? WHERE id=?", (status, used, outbound_id))
    return status
