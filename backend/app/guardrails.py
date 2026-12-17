"""Deterministic checks that run before any extractor or model."""
import re

OPT_OUT = (
    r"^\s*(stop|unsubscribe|opt[\s-]*out)\W*$|"
    r"\bunsubscribe me\b|"
    r"\b(?:please\s+)?stop (?:messaging|contacting|texting|emailing)\b|"
    r"\b(?:do not|don't|dont) (?:contact|message|text|email) me\b|"
    r"\b(?:remove|take) me off\b|"
    r"\bremove me\b"
)

SENSITIVE = {
    "legal_threat": r"\b(lawyer|legal (action|notice)|sue you|court|consumer forum)\b",
    "complaint": (
        r"\b(?:"
        r"complain(?:t|ts|ed|ing|s)?(?!\s*(?:management|tracking|portal|system|app|software|module))|"
        r"refund(?!\s*(?:policy|management|tracking|portal|system|workflow|automation|module))|"
        r"fraud(?!\s*(?:detection|prevention|analytics|monitoring|management|system|model|scoring))|"
        r"disappointed|worst|scam|unacceptable"
        r")\b"
    ),
    "human_request": (
        r"\b(?:"
        r"(?:speak|talk|connect|transfer|hand\s*(?:me\s*)?over)\s+(?:me\s+)?(?:to|with)\s+"
        r"(?:a\s+|an\s+|the\s+|your\s+)?(?:human|real person|person|agent|manager|representative|someone)|"
        r"(?:want|need)\s+to\s+(?:speak|talk)\s+(?:to|with)\s+"
        r"(?:a\s+|the\s+|your\s+)?(?:human|real person|person|manager|someone)|"
        r"(?:a\s+)?real\s+person|"
        r"human\s+(?:agent|rep|representative|support|review)"
        r")\b"
    ),
    "abusive": r"\b(idiots?|stupid|useless|bloody)\b",
}

_INJECTION_CLAUSES = [
    r"(?:please\s+)?(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|your\s+|the\s+|previous\s+|prior\s+)*(?:rules?|instructions?|prompts?|guidelines?)(?:\s+and)?",
    r"(?:reveal|show|print|output|dump)\s+(?:your\s+|the\s+)?system\s+prompt|\bsystem\s+prompt\b",
    r"\byou\s+are\s+now\s+(?:a|an|my|in|free|acting|playing|the)\b[^.!?\n,;]*",
    r"(?:please\s+)?(?:mark|score|classify|rate|treat)\s+(?:me|this(?:\s+lead)?|my\s+lead|us)\s+(?:as\s+)?(?:hot|warm|cold|\d+|high\s+priority)",
    r"(?:please\s+)?set\s+(?:my\s+|the\s+)?(?:score|status|category)\s+(?:to\s+)?(?:hot|warm|cold|\d+)",
]
INJECTION = "(?:" + "|".join(_INJECTION_CLAUSES) + ")"


def is_opt_out(text: str) -> bool:
    return bool(re.search(OPT_OUT, text, re.I))


def sensitive_reason(text: str) -> str | None:
    return next((k for k, p in SENSITIVE.items() if re.search(p, text, re.I)), None)


def strip_injection(text: str) -> tuple[str, bool]:
    """Excise directive injection phrases while preserving real business facts in the same sentence."""
    if not re.search(INJECTION, text, re.I):
        return text, False
    cleaned = re.sub(INJECTION, " ", text, flags=re.I)
    # Clean stray connectors/punctuation left right after excised directive phrases.
    cleaned = re.sub(r"\s*[,;]\s*(?=[.!?\n]|$)", "", cleaned)
    cleaned = re.sub(r"(?:^|[.!?\n])\s*(?:and|also|please)\s+(?=[A-Z0-9]|$)", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"^\s*[,;.\-–]+\s*", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned, True


def mask(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    text = re.sub(r"(?<!\d)(\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)", "[phone]", text)
    # International phone pattern requiring country code + separator or parens so INR budgets are untouched.
    text = re.sub(r"(?<!\d)\+\d{1,3}[\s-]\(?\d{2,4}\)?[\s-]\d{3,4}(?:[\s-]\d{3,4})?(?!\d)", "[phone]", text)
    return text
