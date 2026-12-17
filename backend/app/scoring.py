"""Transparent rubric. Thresholds are assumptions to tune on development data only.

Conservative timeout rule (CONSERVATIVE_PENALTY = 15):
  Per the assignment ("ask clarifying questions, and score conservatively if there is no reply"),
  an unanswered clarification applies a -15 penalty and blocks promotion to HOT.
  - Missing one core field (e.g. 80 -> 65) stays WARM (Follow-up Sent).
  - Missing both budget & timeline (e.g. Priya: 55 -> 40) moves to COLD (nurture / Closed) so
    sales capacity focuses on responsive leads; if she replies later, Closed -> Qualifying reopens.
"""
from .schemas import Extraction

RUBRIC_VERSION = "rubric-v1"
CONSERVATIVE_PENALTY = 15


def score(x: Extraction, has_contact: bool, *, conservative: bool = False) -> dict:
    b, t = x.budget_inr, x.timeline_days
    signals = {
        "need": 0 if x.service in (None, "out_of_scope") else 25,
        "budget": 0 if b is None else 25 if b >= 150_000 else 18 if b >= 50_000 else 8,
        "timeline": 0 if t is None else 20 if t <= 31 else 12 if t <= 92 else 5,
        "authority": {"owner": 20, "influencer": 14, "unknown": 5, "none": 0}[x.authority],
        "reachability": (5 if has_contact else 0) + (5 if x.company else 0),
    }
    raw_total = sum(signals.values())
    total = max(0, raw_total - CONSERVATIVE_PENALTY) if conservative else raw_total
    missing = [n for n, v in (("requirement", x.service), ("budget", b), ("timeline", t)) if v is None]
    forced_cold = x.low_intent or x.service == "out_of_scope"
    if forced_cold:
        category = "COLD"
    elif conservative:
        # Unanswered clarifications are never promoted to HOT.
        category = "WARM" if (total >= 45 and x.service is not None) else "COLD"
    elif total >= 75 and not missing:
        category = "HOT"
    else:
        category = "WARM" if total >= 45 else "COLD"

    # Heuristic confidence: penalise missing facts and scores close to a threshold.
    confidence = 0.95 - 0.15 * len(missing)
    if conservative:
        confidence -= 0.1
    if not forced_cold and min(abs(total - 75), abs(total - 45)) <= 5:
        confidence -= 0.15
    if forced_cold:
        confidence = 0.9
    reason = ", ".join(f"{k} {v}" for k, v in signals.items())
    if conservative:
        reason = f"Conservative scoring after clarification timeout (-{CONSERVATIVE_PENALTY}). " + reason
    if forced_cold:
        reason = "Forced Cold (low intent or out of scope). " + reason
    return {
        "score": total,
        "category": category,
        "confidence": round(max(confidence, 0.2), 2),
        "signals": signals,
        "missing": missing,
        "forced_cold": forced_cold,
        "conservative": conservative,
        "reason": reason,
    }
