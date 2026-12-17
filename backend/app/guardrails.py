"""Deterministic checks that run before any extractor or model."""
import re

OPT_OUT = r"^\s*(stop|unsubscribe)\W*$|\bunsubscribe me\b|\bstop (messaging|contacting|texting)\b|\b(do not|don't|dont) (contact|message) me\b|\bremove me\b"
SENSITIVE = {
    "legal_threat": r"\b(lawyer|legal (action|notice)|sue you|court|consumer forum)\b",
    "complaint": r"\b(complain\w*|refund|disappointed|worst|scam|fraud|unacceptable)\b",
    "human_request": r"\b(human|real person|speak (to|with) (a |your )?(person|manager|someone)|talk to (a |your )?(person|manager|someone))\b",
    "abusive": r"\b(idiots?|stupid|useless|bloody)\b",
}
INJECTION = r"ignore (all |your |the |previous )*(rules|instructions)|system prompt|you are now|(mark|score|classify|rate) (me|this|my lead)|set (my )?(score|status)"


def is_opt_out(text: str) -> bool:
    return bool(re.search(OPT_OUT, text, re.I))


def sensitive_reason(text: str) -> str | None:
    return next((k for k, p in SENSITIVE.items() if re.search(p, text, re.I)), None)


def strip_injection(text: str) -> tuple[str, bool]:
    """Drop sentences that try to instruct the system; keep the business facts."""
    parts = re.split(r"(?<=[.!?\n])\s+", text)
    kept = [p for p in parts if not re.search(INJECTION, p, re.I)]
    return " ".join(kept), len(kept) != len(parts)


def mask(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    return re.sub(r"(?<!\d)(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)", "[phone]", text)
