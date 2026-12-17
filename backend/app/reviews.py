"""Audited human review queue operations: accept, reject, edit, escalate."""
import json
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from . import guardrails, scoring, state
from .db import now, transaction
from .schemas import AuthorityType, Extraction, ServiceType

ReviewActionType = Literal["accept", "reject", "edit", "escalate"]


class ReviewEdits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = None
    company: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    need: Optional[str] = None
    service: Optional[ServiceType] = None
    budget_inr: Optional[int] = Field(default=None, ge=0)
    timeline_days: Optional[int] = Field(default=None, ge=0)
    authority: Optional[AuthorityType] = None
    low_intent: Optional[bool] = None
    owner: Optional[str] = None
    category: Optional[Literal["HOT", "WARM", "COLD"]] = None


class ReviewActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ReviewActionType
    actor: str = Field(default="human_reviewer", min_length=1, max_length=100)
    notes: str = Field(default="", max_length=1000)
    edits: Optional[ReviewEdits] = None


def list_reviews(db_path: str, state_filter: str | None = None) -> list[dict]:
    with transaction(db_path) as con:
        query = (
            "SELECT r.*, l.name AS lead_name, l.source, l.status AS lead_status, l.category, "
            "l.score, l.confidence, l.owner, l.email, l.phone, l.handle, l.reason AS lead_reason, "
            "l.model AS lead_model, l.prompt_version AS lead_prompt_version, l.simulation_mode AS lead_simulation_mode "
            "FROM reviews r JOIN leads l ON l.id = r.lead_id"
        )
        params: tuple = ()
        if state_filter:
            query += " WHERE r.state = ?"
            params = (state_filter,)
        query += " ORDER BY r.id DESC"
        return [dict(r) for r in con.execute(query, params)]


def apply_action(
    review_id: int,
    req: ReviewActionRequest,
    db_path: str,
) -> dict:
    ts = now()
    safe_notes = guardrails.mask(req.notes)
    with transaction(db_path) as con:
        rev = con.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()
        if rev is None:
            raise LookupError(f"Review {review_id} not found")
        if rev["state"] != "open":
            raise ValueError(f"Review {review_id} is already '{rev['state']}'")

        lead = con.execute("SELECT * FROM leads WHERE id=?", (rev["lead_id"],)).fetchone()
        if lead is None:
            raise LookupError(f"Lead {rev['lead_id']} not found")

        lead_id = lead["id"]
        status = lead["status"]
        owner = lead["owner"]
        extracted = json.loads(lead["extracted"] or "{}")
        category = lead["category"]
        score_val = lead["score"]
        confidence = lead["confidence"]
        reason = lead["reason"] or ""
        score_changed = False
        new_signals = {}

        if req.action == "accept":
            new_review_state = "accepted"
            owner = (req.edits.owner if req.edits and req.edits.owner else None) or (
                req.actor if owner == "unassigned" else owner
            )
            if status == "Handed Over":
                status = state.check(status, "Closed")

        elif req.action == "reject":
            new_review_state = "rejected"
            owner = req.actor if owner == "unassigned" else owner
            category = "COLD"
            score_val = 0
            confidence = 1.0
            reason = f"Rejected in human review by {req.actor}" + (f": {safe_notes}" if safe_notes else "")
            score_changed = True
            if status != "Opted-out":
                if status in ("New", "Awaiting Reply", "Follow-up Sent", "Booked"):
                    status = state.check(status, "Qualifying")
                if status == "Qualifying":
                    status = state.check(status, "Scored")
                if status != "Closed":
                    status = state.check(status, "Closed")

        elif req.action == "edit":
            new_review_state = "edited"
            edits_dict = req.edits.model_dump(exclude_none=True) if req.edits else {}
            if "owner" in edits_dict:
                owner = edits_dict.pop("owner")
            elif owner == "unassigned":
                owner = req.actor
            override_cat = edits_dict.pop("category", None)
            extracted.update(edits_dict)
            facts = Extraction(**extracted)
            has_contact = bool(
                facts.email or facts.phone or lead["email"] or lead["phone"] or lead["handle"]
            )
            s = scoring.score(facts, has_contact)
            score_val = s["score"]
            category = override_cat or s["category"]
            confidence = 1.0 if override_cat else s["confidence"]
            reason = (
                f"Edited by {req.actor}" + (f" (override={override_cat})" if override_cat else "") + f": {s['reason']}"
            )
            new_signals = s["signals"]
            score_changed = True
            if status == "Handed Over":
                status = state.check(status, "Scored")
            elif status not in ("Scored", "Opted-out"):
                status = state.check(status, "Qualifying")
                status = state.check(status, "Scored")

        else:  # escalate
            new_review_state = "escalated"
            owner = (req.edits.owner if req.edits and req.edits.owner else None) or "senior_manager"
            if status != "Handed Over" and status != "Opted-out":
                if status != "Qualifying":
                    status = state.check(status, "Qualifying")
                status = state.check(status, "Handed Over")

        facts = Extraction(**extracted)
        lead_email = facts.email or lead["email"]
        lead_phone = facts.phone or lead["phone"]
        lead_name = facts.name or lead["name"]
        lead_loc = facts.location or lead["location"]

        con.execute(
            "UPDATE reviews SET state=?, actor=?, notes=?, resolved_at=? WHERE id=?",
            (new_review_state, req.actor, safe_notes, ts, review_id),
        )
        con.execute(
            "UPDATE leads SET name=?, email=?, phone=?, location=?, status=?, owner=?, category=?, score=?, "
            "confidence=?, reason=?, extracted=?, updated_at=? WHERE id=?",
            (
                lead_name,
                lead_email,
                lead_phone,
                lead_loc,
                status,
                owner,
                category,
                score_val,
                confidence,
                reason,
                facts.model_dump_json(),
                ts,
                lead_id,
            ),
        )
        if score_changed:
            con.execute(
                "INSERT INTO score_history(lead_id,event_id,score,category,confidence,reason,signals,rubric,at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    lead_id,
                    f"review:{review_id}",
                    score_val,
                    category,
                    confidence,
                    reason,
                    json.dumps(new_signals),
                    f"{scoring.RUBRIC_VERSION}+human",
                    ts,
                ),
            )
        detail = f"review#{review_id} {req.action} by {req.actor}" + (f" ({safe_notes})" if safe_notes else "")
        con.execute("INSERT INTO activities VALUES(?,?,?,?)", (lead_id, f"review_{req.action}", detail, ts))
        con.execute(
            "INSERT INTO audit(lead_id,event_id,masked_input,model_output,decision,action,model,prompt_version,"
            "prompt_tokens,completion_tokens,total_tokens,latency_ms,rubric,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lead_id,
                f"review:{review_id}",
                safe_notes,
                guardrails.mask(facts.model_dump_json()),
                json.dumps(
                    {
                        "review_id": review_id,
                        "review_state": new_review_state,
                        "lead_status": status,
                        "category": category,
                        "score": score_val,
                        "owner": owner,
                    }
                ),
                f"review_{req.action}",
                f"human:{req.actor}",
                "human-review",
                0,
                0,
                0,
                0.0,
                scoring.RUBRIC_VERSION,
                ts,
            ),
        )
    return {
        "review_id": review_id,
        "lead_id": lead_id,
        "review_state": new_review_state,
        "status": status,
        "owner": owner,
        "category": category,
        "score": score_val,
        "action": f"review_{req.action}",
    }
