"""SIMULATION MODE: rule-based extraction, not an LLM. Never report its results as model results."""
import re
from .schemas import Extraction

VERSION = "rules-sim-v1"
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
SERVICES = [
    ("out_of_scope", r"\b(internship|job|vacancy|logo|seo|video editing|college project|assignment)\b"),
    ("mobile", r"\b(mobile app|android|ios app|app)\b"),
    ("website", r"\b(web ?site|web page|e-?commerce|landing page)\b"),
    ("ai_ml", r"\b(ai|ml|machine learning|chat ?bot)\b"),
    ("custom", r"\b(software|crm|erp|dashboard|portal)\b"),
]


def _find(pattern: str, text: str, flags=re.I):
    m = re.search(pattern, text, flags)
    return m.group(1).strip(" .,") if m else None


def _budget(t: str) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?)\b", t, re.I)
    if m:
        return int(float(m[1]) * 100_000)
    m = re.search(r"(?:₹|\brs\.?|\binr)\s*([\d,]+)\s*(k\b)?", t, re.I)
    if m and m[1].replace(",", ""):
        return int(m[1].replace(",", "")) * (1000 if m[2] else 1)
    m = re.search(r"\b(\d+)\s*k\b", t, re.I)
    return int(m[1]) * 1000 if m else None


def _timeline(t: str) -> int | None:
    if re.search(r"\b(asap|urgent(ly)?|immediately)\b", t, re.I):
        return 14
    m = re.search(r"\b(\d+|a|one|two|three|four|five|six)\s*(day|week|month)s?\b", t, re.I)
    if not m:
        return None
    n = NUMBERS.get(m[1].lower()) or int(m[1])
    return n * {"day": 1, "week": 7, "month": 30}[m[2].lower()]


def extract(text: str) -> Extraction:
    authority = "unknown"
    if re.search(r"\b(founder|owner|ceo|cto|director|i decide)\b", text, re.I):
        authority = "owner"
    elif re.search(r"\b(manager|team lead)\b", text, re.I):
        authority = "influencer"
    elif re.search(r"\bstudent\b", text, re.I):
        authority = "none"
    return Extraction(
        name=_find(r"(?:\b[Ii]['’]?m|\b[Ii] am|[Mm]y name is|[Tt]his is)\s+([A-Z][a-z]+)", text, 0),
        company=_find(r"\b(?:from|at|of)\s+([A-Z][\w&]*(?:\s+[A-Z][\w&]*){0,3})", text, 0),
        email=_find(r"([\w.+-]+@[\w-]+\.[\w.]+)", text),
        phone=_find(r"(?<!\d)((?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5})(?!\d)", text),
        location=_find(r"\b(?:based in|located in)\s+([A-Z][a-z]+)", text, 0),
        service=next((s for s, p in SERVICES if re.search(p, text, re.I)), None),
        budget_inr=_budget(text),
        timeline_days=_timeline(text),
        authority=authority,
        low_intent=bool(re.search(r"just (browsing|looking|checking)|no hurry|student|lottery|click here", text, re.I)),
    )
