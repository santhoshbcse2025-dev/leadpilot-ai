from types import SimpleNamespace

from app import main, ratelimit
from app.schemas import Inbound


def test_demo_cases_and_extractor_model_metadata_across_api(tmp_path, monkeypatch):
    db_path = str(tmp_path / "ui_api.db")
    monkeypatch.setenv("LEADPILOT_DB", db_path)
    monkeypatch.setenv("LEADPILOT_MODE", "offline")
    monkeypatch.setattr(main, "rate_limiter", ratelimit.RateLimiter(max_requests=20, window_seconds=60))

    status = main.system_status()
    assert status["mode"] == "offline_simulation"
    assert "rules-sim-v1" in status["model"]

    demos = main.get_demo_cases()
    assert [d["tag"] for d in demos] == ["HOT", "WARM", "COLD", "ADVERSARIAL"]

    req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    results = []
    for idx, d in enumerate(demos):
        res = main.enquiry(
            Inbound(
                source=d["source"],
                event_id=f"demo-{d['id']}-{idx}",
                name=d.get("name"),
                email=d.get("email"),
                handle=d.get("handle"),
                message=d["message"],
            ),
            req,
            mode=None,
            prompt_version=None,
        )
        assert res["workflow_trace"] and len(res["workflow_trace"]) >= 5
        assert res["model"] and res["prompt_version"]
        results.append(res)

    assert results[0]["category"] == "HOT" and results[0]["action"] == "start_booking"
    assert results[1]["category"] == "WARM" and results[1]["action"] == "ask_clarification"
    assert results[2]["category"] == "COLD" and results[2]["action"] == "nurture"
    assert results[3]["injection_detected"] is True and results[3]["category"] == "WARM"

    leads = main.list_leads(search=None, category=None, status=None, source=None)
    assert len(leads) == 4
    for row in leads:
        assert row["model"] and row["prompt_version"]
        assert row["simulation_mode"] is True

    detail = main.get_lead(leads[0]["id"])
    assert len(detail["audit"]) >= 1
    assert detail["model"] == detail["audit"][-1]["model"]

    analytics = main.get_analytics()
    assert analytics["total_leads"] == 4
    assert analytics["category_counts"]["HOT"] == 1
    assert analytics["category_counts"]["WARM"] == 2
    assert analytics["category_counts"]["COLD"] == 1
    assert analytics["source_counts"]["website"] == 2
    assert analytics["source_counts"]["instagram"] == 2
    assert isinstance(analytics["eval_runs"], list)
