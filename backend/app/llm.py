"""Real LLM provider interface with timeouts, bounded retries, and single-step JSON repair."""
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError

from . import guardrails, prompts
from .schemas import LLMQualificationOutput

# Load .env from repo root or backend root without clobbering explicit process env vars.
_REPO_ROOT = Path(__file__).resolve().parents[2]
for _candidate in (_REPO_ROOT / ".env", _REPO_ROOT / "backend" / ".env", Path.cwd() / ".env"):
    if _candidate.is_file():
        load_dotenv(_candidate, override=False)

PROVIDER_CONFIG = {
    "openai": {
        "base_url": "https://api.openai.com/v1/chat/completions",
        "env_key": "OPENAI_API_KEY",
        "default_model": "gpt-4o-mini",
        "style": "openai",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "env_key": "GEMINI_API_KEY",
        "alt_env_key": "GOOGLE_API_KEY",
        "default_model": "gemini-3.5-flash-lite",
        "style": "gemini",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1/chat/completions",
        "env_key": "GROQ_API_KEY",
        "default_model": "llama-3.3-70b-versatile",
        "style": "openai",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1/chat/completions",
        "env_key": "OPENROUTER_API_KEY",
        "default_model": "google/gemini-3.5-flash-lite",
        "style": "openai",
    },
    "anthropic": {
        "base_url": "https://api.anthropic.com/v1/messages",
        "env_key": "ANTHROPIC_API_KEY",
        "default_model": "claude-3-5-haiku-latest",
        "style": "anthropic",
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1/chat/completions",
        "env_key": None,
        "default_model": "qwen2.5:7b",
        "style": "openai",
    },
}

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class LLMConfigError(RuntimeError):
    """Raised when LLM mode is requested without valid provider settings."""


class TransientLLMError(RuntimeError):
    """Retryable transport, timeout, or upstream 429/5xx error."""

    def __init__(self, message: str, *, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class PermanentLLMError(RuntimeError):
    """Non-retryable client/auth/configuration HTTP error."""


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens


@dataclass
class LLMRawResponse:
    text: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)


@dataclass
class QualificationResult:
    output: LLMQualificationOutput
    model: str
    prompt_version: str
    usage: TokenUsage
    latency_ms: float
    attempts: int
    repair_attempted: bool


class QualificationError(RuntimeError):
    """Raised after retries + repair fail; pipeline routes this to error queue + human review."""

    def __init__(
        self,
        reason: str,
        *,
        model: str,
        prompt_version: str,
        usage: TokenUsage,
        latency_ms: float,
        attempts: int,
        repair_attempted: bool,
        masked_raw: str = "",
    ):
        super().__init__(reason)
        self.reason = reason
        self.model = model
        self.prompt_version = prompt_version
        self.usage = usage
        self.latency_ms = latency_ms
        self.attempts = attempts
        self.repair_attempted = repair_attempted
        self.masked_raw = masked_raw


class LLMProvider(Protocol):
    model_name: str

    def complete(self, system_prompt: str, user_prompt: str, *, timeout: float) -> LLMRawResponse:
        ...


class HTTPProvider:
    """Thin httpx provider supporting Gemini, OpenAI-compatible APIs, and Anthropic."""

    def __init__(
        self,
        provider: str,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        if provider not in PROVIDER_CONFIG:
            raise LLMConfigError(f"Unsupported LLM_PROVIDER '{provider}'. Supported: {list(PROVIDER_CONFIG)}")
        cfg = PROVIDER_CONFIG[provider]
        self.provider = provider
        self.style = cfg["style"]
        self.model_name = model or cfg["default_model"]
        self.base_url = (base_url or cfg["base_url"]).rstrip("/")
        self._api_key = api_key or ""
        self._transport = transport
        if cfg["env_key"] and not self._api_key and not base_url:
            raise LLMConfigError(f"Missing API key for provider '{provider}'. Set {cfg['env_key']} in .env.")

    def complete(self, system_prompt: str, user_prompt: str, *, timeout: float = 15.0) -> LLMRawResponse:
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                if self.style == "gemini":
                    return self._call_gemini(client, system_prompt, user_prompt)
                if self.style == "anthropic":
                    return self._call_anthropic(client, system_prompt, user_prompt)
                return self._call_openai(client, system_prompt, user_prompt)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientLLMError(f"{type(exc).__name__}: transport timeout or network error") from exc

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        msg = f"HTTP {resp.status_code} from {self.provider}"
        if resp.status_code in RETRYABLE_STATUS_CODES:
            retry_after: float | None = None
            raw_ra = resp.headers.get("Retry-After")
            if raw_ra:
                try:
                    retry_after = max(0.0, float(raw_ra))
                except ValueError:
                    retry_after = None
            raise TransientLLMError(msg, retry_after=retry_after)
        raise PermanentLLMError(msg)

    def _call_openai(self, client: httpx.Client, system_prompt: str, user_prompt: str) -> LLMRawResponse:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "model": self.model_name,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = client.post(self.base_url, headers=headers, json=payload)
        self._raise_for_status(resp)
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        raw_usage = data.get("usage") or {}
        pt = int(raw_usage.get("prompt_tokens") or 0)
        ct = int(raw_usage.get("completion_tokens") or 0)
        tt = int(raw_usage.get("total_tokens") or (pt + ct))
        return LLMRawResponse(
            text=text,
            model=data.get("model") or self.model_name,
            usage=TokenUsage(prompt_tokens=pt, completion_tokens=ct, total_tokens=tt),
        )

    def _call_gemini(self, client: httpx.Client, system_prompt: str, user_prompt: str) -> LLMRawResponse:
        # Send API key in header rather than URL query params so secrets never appear in logs.
        url = f"{self.base_url}/models/{self.model_name}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
            },
        }
        resp = client.post(url, headers=headers, json=payload)
        self._raise_for_status(resp)
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise PermanentLLMError("Gemini returned no candidates")
        parts = candidates[0].get("content", {}).get("parts") or []
        # Exclude Gemini thinking-summary parts so JSON extraction sees only final output text.
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        meta = data.get("usageMetadata") or {}
        pt = int(meta.get("promptTokenCount") or 0)
        ct = int(meta.get("candidatesTokenCount") or 0) + int(meta.get("thoughtsTokenCount") or 0)
        tt = int(meta.get("totalTokenCount") or (pt + ct))
        return LLMRawResponse(
            text=text,
            model=self.model_name,
            usage=TokenUsage(prompt_tokens=pt, completion_tokens=ct, total_tokens=tt),
        )

    def _call_anthropic(self, client: httpx.Client, system_prompt: str, user_prompt: str) -> LLMRawResponse:
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": self.model_name,
            "max_tokens": 512,
            "temperature": 0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        resp = client.post(self.base_url, headers=headers, json=payload)
        self._raise_for_status(resp)
        data = resp.json()
        text = "".join(b.get("text", "") for b in (data.get("content") or []) if b.get("type") == "text")
        raw_usage = data.get("usage") or {}
        pt = int(raw_usage.get("input_tokens") or 0)
        ct = int(raw_usage.get("output_tokens") or 0)
        return LLMRawResponse(
            text=text,
            model=data.get("model") or self.model_name,
            usage=TokenUsage(prompt_tokens=pt, completion_tokens=ct, total_tokens=pt + ct),
        )


def _lookup_key(provider_name: str) -> str | None:
    if os.getenv("LLM_API_KEY"):
        return os.getenv("LLM_API_KEY")
    cfg = PROVIDER_CONFIG[provider_name]
    if cfg["env_key"] and os.getenv(cfg["env_key"]):
        return os.getenv(cfg["env_key"])
    alt = cfg.get("alt_env_key")
    if alt and os.getenv(alt):
        return os.getenv(alt)
    return None


def provider_from_env() -> HTTPProvider | None:
    """Resolve configured LLM provider from env vars, or None when running in offline mode."""
    mode = os.getenv("LEADPILOT_MODE", "").strip().lower()
    if mode == "offline":
        return None

    explicit_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    provider_name = explicit_provider
    if not provider_name:
        for candidate in ("gemini", "openai", "groq", "openrouter", "anthropic"):
            if _lookup_key(candidate):
                provider_name = candidate
                break

    if not provider_name:
        if mode == "llm":
            raise LLMConfigError("LEADPILOT_MODE=llm requires LLM_PROVIDER and an API key in .env.")
        return None

    if provider_name not in PROVIDER_CONFIG:
        raise LLMConfigError(f"Unsupported LLM_PROVIDER '{provider_name}'.")

    api_key = _lookup_key(provider_name)
    base_url = os.getenv("LLM_BASE_URL", "").strip() or None
    model = os.getenv("LLM_MODEL", "").strip() or None

    if not api_key and provider_name != "ollama" and not base_url:
        if mode == "llm" or explicit_provider:
            raise LLMConfigError(
                f"Provider '{provider_name}' selected, but no API key was found in environment/.env."
            )
        return None

    return HTTPProvider(provider=provider_name, model=model, api_key=api_key, base_url=base_url)


def _extract_json_block(raw_text: str) -> str:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.I)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _build_repair_prompts(masked_bad_output: str, error_detail: str) -> tuple[str, str]:
    system = (
        "You repair malformed JSON to match the LeadPilot Qualification schema. "
        "Output ONLY one valid JSON object with keys: name, company, email, phone, location, "
        "need, service, budget_inr, timeline_days, authority, low_intent, evidence. "
        "Never include score, category, route, status, or markdown."
    )
    user = (
        f"Validation/JSON error:\n{error_detail}\n\n"
        f"Malformed output to fix:\n{masked_bad_output}\n\n"
        "Return corrected JSON only."
    )
    return system, user


def qualify(
    clean_text: str,
    source: str,
    provider: LLMProvider,
    *,
    prompt_version: str | None = None,
    sender_name: str | None = None,
    sender_handle: str | None = None,
    timeout: float | None = None,
    max_retries: int | None = None,
    backoff_base: float | None = None,
) -> QualificationResult:
    """Run LLM extraction with timeout, bounded retries, and at most one repair attempt."""
    pv = prompt_version or os.getenv("LLM_PROMPT_VERSION", "v2").strip() or "v2"
    req_timeout = timeout if timeout is not None else float(os.getenv("LLM_TIMEOUT_SECONDS", "15.0"))
    retries = max_retries if max_retries is not None else int(os.getenv("LLM_MAX_RETRIES", "2"))
    base_delay = backoff_base if backoff_base is not None else float(os.getenv("LLM_BACKOFF_SECONDS", "0.5"))

    tpl, sys_prompt, usr_prompt = prompts.render_prompt(
        pv,
        message=clean_text,
        source=source,
        sender_name=sender_name,
        sender_handle=sender_handle,
    )

    total_usage = TokenUsage()
    started = time.perf_counter()
    attempts = 0
    model_used = getattr(provider, "model_name", "unknown")

    def call_with_retry(s_prompt: str, u_prompt: str) -> LLMRawResponse:
        nonlocal attempts, model_used
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            attempts += 1
            try:
                resp = provider.complete(s_prompt, u_prompt, timeout=req_timeout)
                model_used = resp.model or model_used
                total_usage.add(resp.usage)
                return resp
            except TransientLLMError as exc:
                last_exc = exc
                if attempt < retries and (base_delay > 0 or exc.retry_after):
                    delay = max(exc.retry_after or 0.0, base_delay * (2**attempt))
                    time.sleep(min(delay, 60.0))
        raise last_exc or TransientLLMError("Unknown transient LLM failure")

    repair_attempted = False
    last_masked_raw = ""
    try:
        raw_resp = call_with_retry(sys_prompt, usr_prompt)
        last_masked_raw = guardrails.mask(raw_resp.text)
        try:
            parsed = LLMQualificationOutput.model_validate_json(_extract_json_block(raw_resp.text))
        except (ValidationError, json.JSONDecodeError, ValueError) as first_err:
            repair_attempted = True
            r_sys, r_usr = _build_repair_prompts(last_masked_raw, str(first_err)[:600])
            repaired_resp = call_with_retry(r_sys, r_usr)
            last_masked_raw = guardrails.mask(repaired_resp.text)
            parsed = LLMQualificationOutput.model_validate_json(_extract_json_block(repaired_resp.text))
    except (TransientLLMError, PermanentLLMError, ValidationError, json.JSONDecodeError, ValueError) as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        raise QualificationError(
            f"{type(exc).__name__}: {exc}",
            model=model_used,
            prompt_version=tpl.version,
            usage=total_usage,
            latency_ms=elapsed_ms,
            attempts=attempts,
            repair_attempted=repair_attempted,
            masked_raw=last_masked_raw,
        ) from exc

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return QualificationResult(
        output=parsed,
        model=model_used,
        prompt_version=tpl.version,
        usage=total_usage,
        latency_ms=elapsed_ms,
        attempts=attempts,
        repair_attempted=repair_attempted,
    )
