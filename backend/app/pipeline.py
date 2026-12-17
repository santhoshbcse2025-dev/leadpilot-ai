"""Capture -> Qualify -> Store -> Score -> Act."""
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from . import booking, extractor, guardrails, llm, scoring, state
from .db import DatabaseWriteError, log_fallback_error, now, transaction
from .schemas import Extraction, Inbound

MAX_MESSAGES, WINDOW_DAYS, REVIEW_BELOW = 3, 7, 0.65
MAX_CLARIFICATION_QUESTIONS = 2

# Approved templates only: no prices, dates or availability are invented.
TEMPLATES = {
    "booking": (
        "Hi {name}, thanks for contacting TechNova Solutions! "
        "Available 30-min Google Meet slots: {slots}. "
        "Reply with the slot number (e.g. 1) to confirm."
    ),
    "booking_confirmed": (
        "Hi {name}, your consultation is confirmed for {slot_label}. "
        "Simulated Google Meet link: {meet_link} [SIMULATED - no real calendar invite sent]."
    ),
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


def _open_readonly_conn(db_path: str) -> sqlite3.Connection | None:
    if db_path != ":memory:" and not os.path.exists(db_path):
        return None
    try:
        con = sqlite3.connect(db_path, timeout=5)
        con.row_factory = sqlite3.Row
        return con
    except sqlite3.OperationalError:
        return None


def _seen_event_lead_id(source: str, event_id: str, db_path: str) -> int | None:
    con = _open_readonly_conn(db_path)
    if con is None:
        return None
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


def _find_matching_lead_for_booking(msg: Inbound, db_path: str):
    """Look up an existing lead with active offered booking slots using inbound contact info."""
    ids = identities(msg, Extraction())
    if not ids:
        return None
    con = _open_readonly_conn(db_path)
    if con is None:
        return None
    try:
        for kind, value in ids:
            row = con.execute(
                "SELECT l.* FROM identities i JOIN leads l ON l.id = i.lead_id WHERE i.kind=? AND i.value=?",
                (kind, value),
            ).fetchone()
            if row and row["offered_slots"]:
                return dict(row)
        return None
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()


def _upsert_lead_shell(con: sqlite3.Connection, msg: Inbound, ids: list[tuple[str, str]], *, record_event: bool = True):
    matches = []
    for kind, value in ids:
        row = con.execute("SELECT lead_id FROM identities WHERE kind=? AND value=?", (kind, value)).fetchone()
        if row and row["lead_id"] not in matches:
            matches.append(row["lead_id"])
    leads = [con.execute("SELECT * FROM leads WHERE id=?", (i,)).fetchone() for i in matches]
    lead = next((r for r in leads if r["status"] == "Opted-out"), leads[0] if leads else None)
    norm_handle = msg.handle.strip().lower().lstrip("@") if msg.handle else None
    if lead is None:
        cur = con.execute(
            "INSERT INTO leads(source,name,email,phone,handle,status,owner,extracted,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (msg.source, msg.name, msg.email, msg.phone, norm_handle, "New", "unassigned", "{}", now(), now()),
        )
        lead = con.execute("SELECT * FROM leads WHERE id=?", (cur.lastrowid,)).fetchone()
    lead_id = lead["id"]
    for kind, value in ids:
        con.execute("INSERT OR IGNORE INTO identities VALUES(?,?,?)", (kind, value, lead_id))
    if record_event:
        con.execute(
            "INSERT OR IGNORE INTO events VALUES(?,?,?,?,?)",
            (msg.source, msg.event_id, lead_id, guardrails.mask(msg.message), now()),
        )
    return lead, matches


def _record_score_history(con: sqlite3.Connection, lead_id: int, event_id: str, s: dict, at_ts: str) -> None:
    con.execute(
        "INSERT INTO score_history(lead_id,event_id,score,category,confidence,reason,signals,rubric,at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            lead_id,
            event_id,
            s["score"],
            s["category"],
            s["confidence"],
            s["reason"],
            json.dumps(s["signals"]),
            scoring.RUBRIC_VERSION,
            at_ts,
        ),
    )


def _handle_extraction_failure(
    msg: Inbound,
    db_path: str,
    exc: llm.QualificationError,
    *,
    injected: bool,
    allow_reprocess_event: bool = False,
) -> dict:
    x = Extraction(name=msg.name, email=msg.email, phone=msg.phone)
    ids = identities(msg, x)
    safe_reason = guardrails.mask(exc.reason)
    ts = now()
    with transaction(db_path) as con:
        if not allow_reprocess_event:
            seen = con.execute(
                "SELECT lead_id FROM events WHERE source=? AND event_id=?",
                (msg.source, msg.event_id),
            ).fetchone()
            if seen:
                return {"lead_id": seen["lead_id"], "action": "ignored_repeat", "simulation_mode": False}
        lead, _ = _upsert_lead_shell(con, msg, ids, record_event=not allow_reprocess_event)
        lead_id, status = lead["id"], lead["status"]

        if status == "Opted-out":
            action = "suppressed_opted_out"
        else:
            if status != "Handed Over":
                if status != "Qualifying":
                    status = state.check(status, "Qualifying")
                status = state.check(status, "Handed Over")
            con.execute(
                "INSERT INTO reviews(lead_id,reason,state,created_at) VALUES(?,?,?,?)",
                (lead_id, "llm_extraction_failed", "open", ts),
            )
            action = "human_review"

        if not allow_reprocess_event:
            con.execute(
                "INSERT INTO errors(ref,stage,error,payload,status,retry_count,at) VALUES(?,?,?,?,?,?,?)",
                (
                    f"{msg.source}:{msg.event_id}",
                    "llm_extract",
                    safe_reason,
                    msg.model_dump_json(),
                    "open",
                    0,
                    ts,
                ),
            )

        decision = {
            "status": status,
            "injection_detected": injected,
            "sensitive": None,
            "error": safe_reason,
            "repair_attempted": exc.repair_attempted,
        }
        norm_handle = msg.handle.strip().lower().lstrip("@") if msg.handle else None
        con.execute(
            "UPDATE leads SET name=COALESCE(?, name), email=COALESCE(?, email), phone=COALESCE(?, phone), "
            "handle=COALESCE(?, handle), status=?, model=?, prompt_version=?, simulation_mode=0, updated_at=? WHERE id=?",
            (msg.name, msg.email, msg.phone, norm_handle, status, exc.model, exc.prompt_version, ts, lead_id),
        )
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, safe_reason, ts))
        con.execute(
            "INSERT INTO audit(lead_id,event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lead_id,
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
                ts,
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
        "workflow_trace": [
            {"step": "Capture", "status": "ok", "detail": f"{msg.source}:{msg.event_id}"},
            {"step": "Guardrails", "status": "ok", "detail": f"injection_detected={injected}"},
            {"step": "Qualification", "status": "error", "detail": f"{exc.model} ({exc.prompt_version}): {safe_reason}"},
            {"step": "Error Queue & Review", "status": "handed_over", "detail": f"status={status}, action={action}"},
        ],
    }


def process(
    msg: Inbound,
    db_path: str,
    *,
    mode: str | None = None,
    provider: llm.LLMProvider | None = None,
    prompt_version: str | None = None,
    allow_reprocess_event: bool = False,
) -> dict:
    try:
        result = _process(
            msg,
            db_path,
            mode=mode,
            provider=provider,
            prompt_version=prompt_version,
            allow_reprocess_event=allow_reprocess_event,
        )
    except llm.QualificationError as exc:
        try:
            return _handle_extraction_failure(
                msg,
                db_path,
                exc,
                injected=guardrails.strip_injection(msg.message)[1],
                allow_reprocess_event=allow_reprocess_event,
            )
        except DatabaseWriteError as db_exc:
            log_fallback_error(f"{msg.source}:{msg.event_id}", "database_write", type(db_exc).__name__)
            raise
    except DatabaseWriteError as db_exc:
        log_fallback_error(f"{msg.source}:{msg.event_id}", "database_write", type(db_exc).__name__)
        raise
    except Exception as exc:
        try:
            with transaction(db_path) as con:  # separate transaction: survives the rollback
                con.execute(
                    "INSERT INTO errors(ref,stage,error,payload,status,retry_count,at) VALUES(?,?,?,?,?,?,?)",
                    (f"{msg.source}:{msg.event_id}", "pipeline", type(exc).__name__, msg.model_dump_json(), "open", 0, now()),
                )
        except DatabaseWriteError:
            log_fallback_error(f"{msg.source}:{msg.event_id}", "pipeline_and_db", type(exc).__name__)
        raise
    if result.get("outbound_id"):
        result["delivery"] = deliver(result["outbound_id"], db_path)
    return result


def _process_booking_confirmation(
    msg: Inbound,
    db_path: str,
    matched_slot: dict,
    *,
    allow_reprocess_event: bool = False,
) -> dict:
    ts = now()
    x = Extraction(name=msg.name, email=msg.email, phone=msg.phone)
    ids = identities(msg, x)
    with transaction(db_path) as con:
        if not allow_reprocess_event:
            seen = con.execute(
                "SELECT lead_id FROM events WHERE source=? AND event_id=?",
                (msg.source, msg.event_id),
            ).fetchone()
            if seen:
                return {"lead_id": seen["lead_id"], "action": "ignored_repeat"}
        lead, matches = _upsert_lead_shell(con, msg, ids, record_event=not allow_reprocess_event)
        lead_id, status = lead["id"], lead["status"]
        if status == "Opted-out":
            return {"lead_id": lead_id, "action": "suppressed_opted_out", "status": status}
        if len(matches) > 1:
            con.execute(
                "INSERT INTO reviews(lead_id,reason,state,created_at) VALUES(?,?,?,?)",
                (lead_id, "identity_conflict", "open", ts),
            )
            return {"lead_id": lead_id, "action": "human_review", "status": status}

        # Re-verify slot wasn't claimed concurrently by another lead.
        taken = con.execute(
            "SELECT 1 FROM bookings WHERE slot_id=? AND status='confirmed'",
            (matched_slot["id"],),
        ).fetchone()
        if taken:
            fresh_slots = booking.available_slots(con)
            con.execute("UPDATE leads SET offered_slots=?, updated_at=? WHERE id=?", (json.dumps(fresh_slots), ts, lead_id))
            action = "booking_slot_unavailable"
            return {"lead_id": lead_id, "action": action, "status": status, "available_slots": fresh_slots}

        booking_rec = booking.create_booking(con, lead_id, matched_slot)
        since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).isoformat()
        sent = con.execute(
            "SELECT COUNT(*) FROM outbound WHERE lead_id=? AND created_at>?",
            (lead_id, since),
        ).fetchone()[0]
        outbound_id = None
        if sent >= MAX_MESSAGES:
            action = "blocked_message_limit"
        else:
            body = TEMPLATES["booking_confirmed"].format(
                name=lead["name"] or msg.name or "there",
                slot_label=booking_rec["slot_label"],
                meet_link=booking_rec["meet_link"],
            )
            outbound_id = con.execute(
                "INSERT INTO outbound(lead_id,template,body,key,status,created_at) VALUES(?,?,?,?,?,?)",
                (lead_id, "booking_confirmed", body, f"{msg.source}:{msg.event_id}:booking_confirmed", "pending", ts),
            ).lastrowid
            status = state.check(status, "Booked")
            action = "booking_confirmed"

        con.execute("UPDATE leads SET status=?, updated_at=? WHERE id=?", (status, ts, lead_id))
        detail = f"Confirmed {booking_rec['slot_label']} ({booking_rec['meet_link']} [SIMULATED])"
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, detail, ts))
        decision = {
            "status": status,
            "booking": booking_rec,
            "category": lead["category"],
            "score": lead["score"],
            "confidence": lead["confidence"],
        }
        con.execute(
            "INSERT INTO audit(lead_id,event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lead_id,
                msg.event_id,
                guardrails.mask(msg.message),
                json.dumps({"selected_slot": matched_slot["id"]}),
                json.dumps(decision),
                action,
                "booking-slot-matcher",
                "booking-v1",
                0,
                0,
                0,
                0.0,
                scoring.RUBRIC_VERSION,
                ts,
            ),
        )
    return {
        "lead_id": lead_id,
        "action": action,
        "outbound_id": outbound_id,
        "booking": booking_rec,
        "extracted": json.loads(lead["extracted"] or "{}"),
        "evidence": {},
        "simulation_mode": True,
        "model": "booking-slot-matcher",
        "prompt_version": "booking-v1",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "latency_ms": 0.0,
        "repair_attempted": False,
        "status": status,
        "category": lead["category"],
        "score": lead["score"],
        "confidence": lead["confidence"],
        "reason": detail,
        "injection_detected": False,
        "sensitive": None,
        "workflow_trace": [
            {"step": "Capture", "status": "ok", "detail": f"{msg.source}:{msg.event_id}"},
            {"step": "Slot Matcher", "status": "ok", "detail": f"Matched {booking_rec['slot_label']}"},
            {"step": "Booking", "status": "ok", "detail": f"{booking_rec['meet_link']} [SIMULATED]"},
            {"step": "State", "status": "ok", "detail": f"status={status}, action={action}"},
        ],
    }


def _process(
    msg: Inbound,
    db_path: str,
    *,
    mode: str | None = None,
    provider: llm.LLMProvider | None = None,
    prompt_version: str | None = None,
    allow_reprocess_event: bool = False,
) -> dict:
    if not allow_reprocess_event:
        existing_lead = _seen_event_lead_id(msg.source, msg.event_id, db_path)
        if existing_lead is not None:
            return {"lead_id": existing_lead, "action": "ignored_repeat"}

    opt_out = guardrails.is_opt_out(msg.message)
    sensitive = guardrails.sensitive_reason(msg.message)
    clean, injected = guardrails.strip_injection(msg.message)

    # Check if this is a slot confirmation reply for an existing HOT lead before calling LLM.
    if not opt_out and not sensitive:
        pending_booking_lead = _find_matching_lead_for_booking(msg, db_path)
        if pending_booking_lead and pending_booking_lead.get("offered_slots"):
            offered = json.loads(pending_booking_lead["offered_slots"])
            matched_slot = booking.match_slot_reply(clean, offered)
            if matched_slot is not None:
                return _process_booking_confirmation(
                    msg,
                    db_path,
                    matched_slot,
                    allow_reprocess_event=allow_reprocess_event,
                )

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
    ts = now()

    with transaction(db_path) as con:
        if not allow_reprocess_event:
            seen = con.execute(
                "SELECT lead_id FROM events WHERE source=? AND event_id=?",
                (msg.source, msg.event_id),
            ).fetchone()
            if seen:
                return {"lead_id": seen["lead_id"], "action": "ignored_repeat"}

        ids = identities(msg, x)
        lead, matches = _upsert_lead_shell(con, msg, ids, record_event=not allow_reprocess_event)
        lead_id, status = lead["id"], lead["status"]

        merged = json.loads(lead["extracted"] or "{}")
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
            con.execute(
                "INSERT INTO reviews(lead_id,reason,state,created_at) VALUES(?,?,?,?)",
                (lead_id, reason, "open", ts),
            )

        action, template = "none", None
        clarify_questions: list[str] = []
        offered_slots_list: list[dict] | None = None
        clarification_count = int(lead["clarification_count"] or 0)
        clarification_asked_at = lead["clarification_asked_at"]
        offered_slots_json = lead["offered_slots"]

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
                    remaining_q = MAX_CLARIFICATION_QUESTIONS - clarification_count
                    if remaining_q > 0:
                        clarify_questions = s["missing"][:remaining_q]
                        action, template = "ask_clarification", "clarify"
                    else:
                        s = scoring.score(facts, has_contact, conservative=True)
                        if s["category"] == "WARM":
                            action, template = "follow_up", "follow_up"
                        else:
                            action, template = "nurture", "nurture"
                elif s["confidence"] < REVIEW_BELOW:
                    review("low_confidence")
                    action = "human_review"
                elif s["category"] == "HOT":
                    already_booked = con.execute(
                        "SELECT id FROM bookings WHERE lead_id=? AND status='confirmed'",
                        (lead_id,),
                    ).fetchone()
                    if already_booked:
                        action, template = "follow_up", "follow_up"
                    else:
                        slots = booking.available_slots(con)
                        if not slots:
                            review("no_meeting_slots_available")
                            action = "human_review"
                        else:
                            offered_slots_list = slots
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
                slots_text = booking.format_slots_text(offered_slots_list or [])
                body = TEMPLATES[template].format(
                    name=facts.name or "there",
                    service=LABELS.get(facts.service, "project"),
                    missing=" and ".join(clarify_questions),
                    slots=slots_text,
                )
                outbound_id = con.execute(
                    "INSERT INTO outbound(lead_id,template,body,key,status,created_at) VALUES(?,?,?,?,?,?)",
                    (lead_id, template, body, f"{msg.source}:{msg.event_id}:{template}", "pending", ts),
                ).lastrowid
                if template == "clarify":
                    clarification_count += len(clarify_questions)
                    clarification_asked_at = ts
                if template == "booking" and offered_slots_list is not None:
                    offered_slots_json = json.dumps(offered_slots_list)
                move({"clarify": "Awaiting Reply", "nurture": "Closed"}.get(template, "Follow-up Sent"))

        decision = {**s, "status": status, "injection_detected": injected, "sensitive": sensitive}
        audit_payload = (
            json.dumps({"extraction": x.model_dump(), "evidence": evidence})
            if evidence
            else x.model_dump_json()
        )
        lead_email = facts.email or msg.email
        lead_phone = facts.phone or msg.phone
        lead_handle = msg.handle.strip().lower().lstrip("@") if msg.handle else None
        con.execute(
            "UPDATE leads SET name=?, email=COALESCE(?, email), phone=COALESCE(?, phone), "
            "handle=COALESCE(?, handle), location=COALESCE(?, location), status=?, category=?, "
            "score=?, confidence=?, reason=?, extracted=?, clarification_count=?, "
            "clarification_asked_at=?, offered_slots=?, model=?, prompt_version=?, simulation_mode=?, updated_at=? WHERE id=?",
            (
                facts.name,
                lead_email,
                lead_phone,
                lead_handle,
                facts.location,
                status,
                s["category"],
                s["score"],
                s["confidence"],
                s["reason"],
                facts.model_dump_json(),
                clarification_count,
                clarification_asked_at,
                offered_slots_json,
                model_used,
                prompt_ver,
                1 if simulation_mode else 0,
                ts,
                lead_id,
            ),
        )
        if not opt_out and not sensitive and status != "Opted-out":
            _record_score_history(con, lead_id, msg.event_id, s, ts)
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, s["reason"], ts))
        con.execute(
            "INSERT INTO audit(lead_id,event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lead_id,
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
                ts,
            ),
        )
    trace = [
        {"step": "Capture & Idempotency", "status": "ok", "detail": f"{msg.source}:{msg.event_id}"},
        {
            "step": "Guardrails",
            "status": "flagged" if (opt_out or sensitive or injected) else "ok",
            "detail": f"opt_out={opt_out}, sensitive={sensitive or 'none'}, injection_detected={injected}",
        },
        {
            "step": "Extractor / Model",
            "status": "ok",
            "detail": f"{model_used} ({prompt_ver}, {usage.total_tokens} tok, {latency_ms}ms)",
        },
        {"step": "CRM Dedupe & Merge", "status": "ok", "detail": f"lead_id={lead_id}, matches={len(matches)}"},
        {
            "step": "Rubric Scoring",
            "status": "ok",
            "detail": f"{s['category']} ({s['score']}/100, conf {s['confidence']})",
        },
        {"step": "Routing", "status": "ok", "detail": f"status={status}, action={action}"},
    ]
    return {
        "lead_id": lead_id,
        "action": action,
        "outbound_id": outbound_id,
        "offered_slots": offered_slots_list,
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
        "workflow_trace": trace,
        **decision,
    }


def send(body: str) -> None:
    """Simulated delivery. Replace with Telegram or email later."""


def deliver(outbound_id: int, db_path: str, attempts: int = 3, *, allow_retry: bool = False) -> str:
    with transaction(db_path) as con:
        row = con.execute(
            "SELECT o.*, l.status AS lead_status FROM outbound o JOIN leads l ON l.id=o.lead_id WHERE o.id=?",
            (outbound_id,),
        ).fetchone()
        allowed_statuses = ("pending", "failed") if allow_retry else ("pending",)
        if row["status"] not in allowed_statuses:
            return row["status"]
        status, used = ("cancelled", 0) if row["lead_status"] == "Opted-out" else ("failed", 0)
        error = "unknown"
        if status == "failed":
            for used in range(1, attempts + 1):
                try:
                    send(row["body"])
                    status = "simulated_sent"
                    break
                except Exception as exc:
                    error = type(exc).__name__
            else:
                if not allow_retry:
                    con.execute(
                        "INSERT INTO errors(ref,stage,error,payload,status,retry_count,at) VALUES(?,?,?,?,?,?,?)",
                        (
                            f"outbound:{outbound_id}",
                            "delivery",
                            error,
                            json.dumps({"outbound_id": outbound_id}),
                            "open",
                            0,
                            now(),
                        ),
                    )
        con.execute("UPDATE outbound SET status=?, attempts=attempts+? WHERE id=?", (status, used, outbound_id))
    return status


def recover_pending_outbound(db_path: str) -> dict:
    """Recover outbound messages stuck in 'pending' state (e.g. after process crash)."""
    if db_path != ":memory:" and not os.path.exists(db_path):
        return {"checked": 0, "simulated_sent": 0, "failed": 0, "cancelled": 0}
    with transaction(db_path) as con:
        pending_ids = [r["id"] for r in con.execute("SELECT id FROM outbound WHERE status='pending' ORDER BY id ASC")]
    counts = {"checked": len(pending_ids), "simulated_sent": 0, "failed": 0, "cancelled": 0}
    for oid in pending_ids:
        res = deliver(oid, db_path)
        if res in counts:
            counts[res] += 1
    return counts


def expire_clarifications(
    db_path: str,
    *,
    timeout_hours: float | None = None,
    now_dt: datetime | None = None,
) -> list[dict]:
    """Conservatively score Awaiting Reply leads whose clarification window elapsed without reply."""
    hours = timeout_hours if timeout_hours is not None else float(os.getenv("CLARIFICATION_TIMEOUT_HOURS", "24"))
    ref_now = now_dt or datetime.now(timezone.utc)
    cutoff = (ref_now - timedelta(hours=hours)).isoformat()
    ts = ref_now.isoformat()
    outbound_to_deliver: list[int] = []
    results: list[dict] = []

    with transaction(db_path) as con:
        rows = con.execute(
            "SELECT * FROM leads WHERE status='Awaiting Reply' "
            "AND COALESCE(clarification_asked_at, updated_at) <= ?",
            (cutoff,),
        ).fetchall()
        for lead in rows:
            lead_id = lead["id"]
            facts = Extraction(**json.loads(lead["extracted"] or "{}"))
            has_contact = bool(con.execute("SELECT 1 FROM identities WHERE lead_id=?", (lead_id,)).fetchone())
            s = scoring.score(facts, has_contact, conservative=True)
            status = state.check(lead["status"], "Qualifying")
            status = state.check(status, "Scored")

            since = (ref_now - timedelta(days=WINDOW_DAYS)).isoformat()
            sent = con.execute(
                "SELECT COUNT(*) FROM outbound WHERE lead_id=? AND created_at>?",
                (lead_id, since),
            ).fetchone()[0]
            template = "follow_up" if s["category"] == "WARM" else "nurture"
            outbound_id = None
            if has_contact and sent < MAX_MESSAGES:
                body = TEMPLATES[template].format(
                    name=facts.name or lead["name"] or "there",
                    service=LABELS.get(facts.service, "project"),
                    missing="",
                    slots="",
                )
                outbound_id = con.execute(
                    "INSERT INTO outbound(lead_id,template,body,key,status,created_at) VALUES(?,?,?,?,?,?)",
                    (lead_id, template, body, f"clarify_timeout:{lead_id}:{ts}:{template}", "pending", ts),
                ).lastrowid
                outbound_to_deliver.append(outbound_id)
                status = state.check(status, "Follow-up Sent" if template == "follow_up" else "Closed")
                action = "clarification_timeout_follow_up" if template == "follow_up" else "clarification_timeout_nurture"
            else:
                status = state.check(status, "Closed")
                action = "clarification_timeout_closed"

            con.execute(
                "UPDATE leads SET status=?, category=?, score=?, confidence=?, reason=?, updated_at=? WHERE id=?",
                (status, s["category"], s["score"], s["confidence"], s["reason"], ts, lead_id),
            )
            _record_score_history(con, lead_id, f"timeout:{lead_id}", s, ts)
            con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, action, s["reason"], ts))
            con.execute(
                "INSERT INTO audit(lead_id,event_id,masked_input,model_output,decision,action,model,prompt_version,"
                "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    lead_id,
                    f"clarify_timeout:{lead_id}",
                    "",
                    guardrails.mask(facts.model_dump_json()),
                    json.dumps({**s, "status": status}),
                    action,
                    "clarification-timeout-job",
                    "timeout-v1",
                    0,
                    0,
                    0,
                    0.0,
                    scoring.RUBRIC_VERSION,
                    ts,
                ),
            )
            results.append({"lead_id": lead_id, "category": s["category"], "score": s["score"], "status": status, "action": action})

    for oid in outbound_to_deliver:
        deliver(oid, db_path)
    return results


def retry_errors(
    db_path: str,
    *,
    error_id: int | None = None,
    max_retries: int = 3,
    mode: str | None = None,
    provider: llm.LLMProvider | None = None,
) -> list[dict]:
    """Retry open errors in the error queue (delivery or llm_extract)."""
    with transaction(db_path) as con:
        q = "SELECT * FROM errors WHERE status='open' AND retry_count < ?"
        params: list = [max_retries]
        if error_id is not None:
            q += " AND id = ?"
            params.append(error_id)
        q += " ORDER BY id ASC"
        items = [dict(r) for r in con.execute(q, params)]

    outcomes: list[dict] = []
    for err in items:
        eid = err["id"]
        next_count = int(err["retry_count"]) + 1
        resolved = False
        detail = ""

        if err["stage"] == "delivery":
            try:
                outbound_id = int(err["ref"].split(":", 1)[1])
                status = deliver(outbound_id, db_path, allow_retry=True)
                resolved = status in ("simulated_sent", "cancelled")
                detail = f"delivery={status}"
            except Exception as exc:
                detail = type(exc).__name__

        elif err["stage"] == "llm_extract" and err["payload"]:
            try:
                msg = Inbound.model_validate_json(err["payload"])
                res = process(msg, db_path, mode=mode, provider=provider, allow_reprocess_event=True)
                resolved = not res.get("error_queued", False)
                detail = f"action={res.get('action')}"
                if resolved:
                    with transaction(db_path) as con:
                        con.execute(
                            "UPDATE reviews SET state='resolved_by_retry', actor='error_retry', "
                            "notes='Resolved by error queue retry', resolved_at=? "
                            "WHERE lead_id=? AND reason='llm_extraction_failed' AND state='open'",
                            (now(), res["lead_id"]),
                        )
            except Exception as exc:
                detail = type(exc).__name__

        new_status = "resolved" if resolved else ("exhausted" if next_count >= max_retries else "open")
        with transaction(db_path) as con:
            con.execute(
                "UPDATE errors SET status=?, retry_count=?, resolved_at=? WHERE id=?",
                (new_status, next_count, now() if resolved else None, eid),
            )
        outcomes.append({"error_id": eid, "stage": err["stage"], "status": new_status, "retry_count": next_count, "detail": detail})
    return outcomes


def list_leads(
    db_path: str,
    *,
    search: str | None = None,
    category: str | None = None,
    status: str | None = None,
    source: str | None = None,
) -> list[dict]:
    with transaction(db_path) as con:
        q = "SELECT * FROM leads WHERE 1=1"
        params: list = []
        if category:
            q += " AND category = ?"
            params.append(category.upper())
        if status:
            q += " AND status = ?"
            params.append(status)
        if source:
            q += " AND source = ?"
            params.append(source.lower())
        if search:
            like = f"%{search.strip()}%"
            q += " AND (COALESCE(name,'') LIKE ? OR COALESCE(email,'') LIKE ? OR COALESCE(handle,'') LIKE ? OR COALESCE(extracted,'') LIKE ?)"
            params.extend([like, like, like, like])
        q += " ORDER BY updated_at DESC, id DESC"
        rows = [dict(r) for r in con.execute(q, params)]
        for r in rows:
            r["contact"] = {"email": r.get("email"), "phone": r.get("phone"), "handle": r.get("handle")}
            r["simulation_mode"] = bool(r.get("simulation_mode"))
        return rows


def get_lead_detail(lead_id: int, db_path: str) -> dict | None:
    with transaction(db_path) as con:
        lead = con.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if lead is None:
            return None
        data = dict(lead)
        data["contact"] = {"email": data.get("email"), "phone": data.get("phone"), "handle": data.get("handle")}
        data["simulation_mode"] = bool(data.get("simulation_mode"))
        data["extracted_data"] = json.loads(data.get("extracted") or "{}")
        data["activities"] = [
            dict(r) for r in con.execute("SELECT * FROM activities WHERE lead_id=? ORDER BY at ASC", (lead_id,))
        ]
        data["score_history"] = [
            dict(r) for r in con.execute("SELECT * FROM score_history WHERE lead_id=? ORDER BY id ASC", (lead_id,))
        ]
        data["bookings"] = [
            dict(r) for r in con.execute("SELECT * FROM bookings WHERE lead_id=? ORDER BY id ASC", (lead_id,))
        ]
        data["reviews"] = [
            dict(r) for r in con.execute("SELECT * FROM reviews WHERE lead_id=? ORDER BY id ASC", (lead_id,))
        ]
        data["outbound"] = [
            dict(r) for r in con.execute("SELECT * FROM outbound WHERE lead_id=? ORDER BY id ASC", (lead_id,))
        ]
        data["events"] = [
            dict(r) for r in con.execute("SELECT * FROM events WHERE lead_id=? ORDER BY received_at ASC", (lead_id,))
        ]
        data["audit"] = [
            dict(r) for r in con.execute("SELECT * FROM audit WHERE lead_id=? ORDER BY at ASC", (lead_id,))
        ]
        return data
