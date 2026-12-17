"""Versioned prompt loader for LeadPilot AI qualification prompts."""
import os
from dataclasses import dataclass
from pathlib import Path

PROMPT_FILES = {
    "v1": "v1_zero_shot.md",
    "v2": "v2_few_shot.md",
}


@dataclass(frozen=True)
class PromptTemplate:
    key: str
    version: str
    strategy: str
    system: str
    user: str


def _prompts_dir() -> Path:
    env_dir = os.getenv("LEADPILOT_PROMPTS_DIR")
    if env_dir:
        return Path(env_dir)
    # backend/app/prompts.py -> parents[2] is repo root leadpilot-ai/
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "prompts").is_dir():
        return repo_root / "prompts"
    return Path.cwd() / "prompts"


def load_prompt(version_key: str = "v2") -> PromptTemplate:
    """Load a versioned prompt file from prompts/."""
    if version_key not in PROMPT_FILES:
        raise ValueError(f"Unknown prompt version '{version_key}'. Expected one of: {list(PROMPT_FILES)}")
    path = _prompts_dir() / PROMPT_FILES[version_key]
    raw = path.read_text(encoding="utf-8")

    meta_version = version_key
    strategy = "unknown"
    for line in raw.splitlines():
        if line.startswith("# version:"):
            meta_version = line.split(":", 1)[1].strip()
        elif line.startswith("# strategy:"):
            strategy = line.split(":", 1)[1].strip()

    if "## SYSTEM" not in raw or "## USER" not in raw:
        raise ValueError(f"Prompt file {path} must define '## SYSTEM' and '## USER' sections")
    _, rest = raw.split("## SYSTEM", 1)
    system_part, user_part = rest.split("## USER", 1)
    return PromptTemplate(
        key=version_key,
        version=meta_version,
        strategy=strategy,
        system=system_part.strip(),
        user=user_part.strip(),
    )


def render_prompt(
    version_key: str,
    *,
    message: str,
    source: str,
    sender_name: str | None = None,
    sender_handle: str | None = None,
) -> tuple[PromptTemplate, str, str]:
    """Render system and user prompts safely using untrusted-input wrapping."""
    tpl = load_prompt(version_key)
    # Escape closing tag inside untrusted text so lead text cannot break out of XML wrapper.
    safe_message = message.replace("</untrusted_lead_message>", "< /untrusted_lead_message >")
    user_text = (
        tpl.user.replace("{source}", source)
        .replace("{sender_name}", sender_name or "unknown")
        .replace("{sender_handle}", sender_handle or "none")
        .replace("{message}", safe_message)
    )
    return tpl, tpl.system, user_text
