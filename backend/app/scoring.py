"""Transparent rubric. Thresholds are assumptions to tune on development data only."""
from .schemas import Extraction

RUBRIC_VERSION = "rubric-v1"


def score(x: Extraction, has_contact: bool) -> dict:
    b, t = x.budget_inr, x.timeline_days
    signals = {
        "need": 0 if x.service in (None, "out_of_scope") else 25,
        "budget": 0 if b is None else 25 if b >= 150_000 else 18 if b >= 50_000 else 8,
        "timeline": 0 if t is None else 20 if t <= 31 else 12 if t <= 92 else 5,
        "authority": {"owner": 20, "influencer": 14, "unknown": 5, "none": 0}[x.authority],
        "reachability": (5 if has_contact else 0) + (5 if x.company else 0),
    }
    total = sum(signals.values())
    missing = [n for n, v in (("requirement", x.service), ("budget", b), ("timeline", t)) if v is None]
    forced_cold = x.low_intent or x.service == "out_of_scope"
    if forced_cold:
        category = "COLD"
    elif total >= 75 and not missing:
        category = "HOT"
    else:
        category = "WARM" if total >= 45 else "COLD"
    # Heuristic confidence: penalise missing facts and scores close to a threshold.
    confidence = 0.95 - 0.15 * len(missing)
    if not forced_cold and min(abs(total - 75), abs(total - 45)) <= 5:
        confidence -= 0.15
    if forced_cold:
        confidence = 0.9
    reason = ", ".join(f"{k} {v}" for k, v in signals.items())
    if forced_cold:
        reason = "Forced Cold (low intent or out of scope). " + reason
    return {"score": total, "category": category, "confidence": round(max(confidence, 0.2), 2),
            "signals": signals, "missing": missing, "forced_cold": forced_cold, "reason": reason}
