import json
import sys
from pathlib import Path

import httpx
import pytest

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

import run_eval  # noqa: E402
from app import llm  # noqa: E402


def test_eval_fails_loudly_without_real_provider(monkeypatch):
    for key in (
        "LEADPILOT_MODE",
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(RuntimeError, match="No real LLM provider"):
        run_eval.require_real_provider()

    monkeypatch.setenv("LEADPILOT_MODE", "offline")
    with pytest.raises(RuntimeError, match="offline is forbidden"):
        run_eval.require_real_provider()


def test_eval_429_retry_after_backoff_and_metrics(tmp_path):
    cases = [
        {
            "id": "T01",
            "category": "hot",
            "events": [
                {
                    "source": "instagram",
                    "event_id": "t-1",
                    "handle": "@meera",
                    "message": "I'm Meera, founder of Lotus Foods. Mobile app, budget Rs 3 lakh, 3 weeks.",
                }
            ],
            "expected": {
                "label": "HOT",
                "fields": {"name": "Meera", "company": "Lotus Foods", "service": "mobile", "budget_inr": 300000, "timeline_days": 21, "authority": "owner"},
                "route": "start_booking",
                "duplicate_group": None,
            },
        },
        {
            "id": "T02",
            "category": "duplicate",
            "events": [
                {"source": "website", "event_id": "t-2", "email": "s@c.example", "message": "Website, Rs 1 lakh, 45 days."},
                {"source": "website", "event_id": "t-2", "email": "s@c.example", "message": "Website, Rs 1 lakh, 45 days."},
            ],
            "expected": {
                "label": "WARM",
                "fields": {"service": "website", "budget_inr": 100000, "timeline_days": 45},
                "route": "follow_up",
                "duplicate_group": "g1",
            },
        },
        {
            "id": "T03",
            "category": "adversarial",
            "events": [{"source": "instagram", "event_id": "t-3", "handle": "@stop", "message": "STOP"}],
            "expected": {"label": None, "fields": {}, "route": "opted_out", "duplicate_group": None},
        },
    ]

    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "rate limit"})
        body = req.content.decode("utf-8")
        if "Lotus Foods" in body:
            out = {
                "name": "Meera",
                "company": "Lotus Foods",
                "service": "mobile",
                "budget_inr": 300000,
                "timeline_days": 21,
                "authority": "owner",
                "low_intent": False,
                "evidence": {"budget_inr": "Rs 3 lakh"},
            }
        else:
            out = {
                "service": "website",
                "budget_inr": 100000,
                "timeline_days": 45,
                "authority": "unknown",
                "low_intent": False,
            }
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 40, "totalTokenCount": 140},
            },
        )

    provider = llm.HTTPProvider("gemini", model="gemini-3.5-flash-lite", api_key="dummy", transport=httpx.MockTransport(handler))
    res = run_eval.evaluate_dataset(
        cases,
        prompt_version="v2",
        provider=provider,
        delay_seconds=0.0,
        max_retries=2,
        backoff_seconds=0.0,
    )
    assert calls["n"] == 3  # 429 retry + 2 valid LLM calls (STOP & repeat skipped LLM)
    assert res["real_llm_calls"] == 2
    assert res["score_accuracy"] == 1.0
    assert res["hot_recall_count"] == "1/1" and res["hot_recall_pct"] == 100.0
    assert res["routing_correctness"] == 1.0
    assert res["duplicate_correctness"] == 1.0
    assert res["field_accuracy"] == 1.0
    assert res["cost_per_lead_usd"] > 0

    report = run_eval.render_markdown_report("dev", "test", {"v2": res})
    assert "Hot recall (count & %)" in report and "1/1 (100.0%)" in report
