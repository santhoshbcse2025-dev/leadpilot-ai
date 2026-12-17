"""Repeatable end-to-end evaluation harness for LeadPilot AI.

Runs full workflows on a fresh SQLite database per prompt variant, enforces real LLM execution
(never silently falling back to offline rules), handles provider rate limits via backoff, and
writes both structured JSON metrics and a readable Markdown comparison report.
"""
import argparse
import json
import os
import re
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import llm, pipeline  # noqa: E402
from app.schemas import Inbound  # noqa: E402

CLASSES = ("HOT", "WARM", "COLD")
PRICING_AS_OF = "2026-12-17"
# Dated USD per 1M tokens pricing rates as of 2026-12-17.
MODEL_PRICING_USD_PER_1M = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50, "source": "Google AI Studio pricing (2026-12-17)"},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75, "source": "Google AI Studio intro pricing through 2026-12-31"},
    "gemini-4-hydrogen": {"input": 1.50, "output": 7.50, "source": "Google AI Studio pricing (2026-12-17)"},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40, "source": "Google AI Studio pricing (2026-12-17)"},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50, "source": "Auto-rerouted to gemini-3.5-flash-lite (2026-12-01)"},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60, "source": "OpenAI API pricing (2026-12-17)"},
    "llama-3.3-70b-versatile": {"input": 0.59, "output": 0.79, "source": "Groq pricing (2026-12-17)"},
    "claude-3-5-haiku-latest": {"input": 0.80, "output": 4.00, "source": "Anthropic pricing (2026-12-17)"},
}


def require_real_provider() -> llm.HTTPProvider:
    """Fail loudly if no real LLM provider/key is configured."""
    if os.getenv("LEADPILOT_MODE", "").strip().lower() == "offline":
        raise RuntimeError(
            "LEADPILOT_MODE=offline is forbidden for Stage 3 evaluation. "
            "Set LEADPILOT_MODE=llm and a real API key in .env."
        )
    provider = llm.provider_from_env()
    if provider is None:
        raise RuntimeError(
            "No real LLM provider configured. Create leadpilot-ai/.env with LEADPILOT_MODE=llm, "
            "LLM_PROVIDER, LLM_MODEL, and your API key before running eval/run_eval.py."
        )
    return provider


def load_dataset(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _norm_field(field: str, val):
    if val is None:
        return None
    if field == "phone":
        digits = re.sub(r"\D", "", str(val))[-10:]
        return digits if len(digits) == 10 else str(val).strip()
    if field in ("name", "company", "location", "email"):
        return re.sub(r"\s+", " ", str(val).strip().lower())
    if field in ("budget_inr", "timeline_days"):
        return int(val)
    if field == "low_intent":
        return bool(val)
    return str(val).strip().lower()


def _lookup_price(model_name: str) -> dict:
    key = (model_name or "").strip().lower()
    for candidate, rates in MODEL_PRICING_USD_PER_1M.items():
        if candidate in key:
            return {"model_matched": candidate, "as_of": PRICING_AS_OF, **rates}
    return {"model_matched": key or "unknown", "as_of": PRICING_AS_OF, "input": 0.0, "output": 0.0, "source": "unlisted model rate (USD 0 fallback)"}


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _diagnose_miss(case: dict, pred_label, pred_route, field_diffs: dict, dup_ok: bool | None, error_queued: bool) -> str:
    if error_queued:
        return "llm_extraction_failed_after_retries_and_repair"
    if dup_ok is False:
        return "duplicate_merge_or_idempotency_failed"
    if case["expected"]["label"] != pred_label:
        if field_diffs:
            changed = ", ".join(field_diffs.keys())
            return f"field_extraction_miss_affected_score ({changed})"
        return "guardrail_or_rubric_mismatch"
    if case["expected"]["route"] != pred_route:
        return "routing_mismatch_despite_label_match"
    if field_diffs:
        return f"non_scoring_field_mismatch ({', '.join(field_diffs.keys())})"
    return "unknown"


def evaluate_dataset(
    cases: list[dict],
    *,
    prompt_version: str,
    provider: llm.LLMProvider,
    delay_seconds: float = 0.0,
    max_retries: int = 4,
    backoff_seconds: float = 2.0,
) -> dict:
    """Run all cases on a fresh temp database for one prompt version."""
    prev_retries = os.environ.get("LLM_MAX_RETRIES")
    prev_backoff = os.environ.get("LLM_BACKOFF_SECONDS")
    os.environ["LLM_MAX_RETRIES"] = str(max_retries)
    os.environ["LLM_BACKOFF_SECONDS"] = str(backoff_seconds)

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / f"eval_{prompt_version}.db")
            case_results: list[dict] = []
            latencies: list[float] = []
            total_prompt_tokens = 0
            total_completion_tokens = 0
            real_llm_calls = 0
            deterministic_calls = 0
            extraction_errors = 0
            models_seen: set[str] = set()

            for idx, case in enumerate(cases):
                seen_keys: set[tuple[str, str]] = set()
                lead_ids: list[int] = []
                repeat_ignored_ok = True
                last_substantive: dict | None = None
                case_used_real_llm = False
                case_models: list[str] = []
                case_tokens = {"prompt": 0, "completion": 0, "total": 0}
                case_latency_ms = 0.0
                case_error = False

                for ev in case["events"]:
                    msg = Inbound(**ev)
                    ev_key = (msg.source, msg.event_id)
                    is_repeat = ev_key in seen_keys
                    seen_keys.add(ev_key)

                    t0 = time.perf_counter()
                    res = pipeline.process(
                        msg,
                        db_path,
                        mode="llm",
                        provider=provider,
                        prompt_version=prompt_version,
                    )
                    wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                    if res.get("simulation_mode") is True or "rules-sim" in str(res.get("model", "")):
                        raise RuntimeError(
                            f"Case {case['id']} silently executed offline simulation ({res.get('model')})!"
                        )

                    lead_ids.append(res["lead_id"])
                    action = res.get("action")
                    if is_repeat and action != "ignored_repeat":
                        repeat_ignored_ok = False

                    if action != "ignored_repeat":
                        last_substantive = res

                    model_name = res.get("model")
                    if model_name and model_name not in ("guardrail-deterministic", "booking-slot-matcher"):
                        real_llm_calls += 1
                        case_used_real_llm = True
                        models_seen.add(model_name)
                        case_models.append(model_name)
                    else:
                        deterministic_calls += 1
                        if model_name:
                            case_models.append(model_name)

                    if res.get("error_queued"):
                        extraction_errors += 1
                        case_error = True

                    pt = int(res.get("prompt_tokens") or 0)
                    ct = int(res.get("completion_tokens") or 0)
                    tt = int(res.get("total_tokens") or (pt + ct))
                    case_tokens["prompt"] += pt
                    case_tokens["completion"] += ct
                    case_tokens["total"] += tt
                    total_prompt_tokens += pt
                    total_completion_tokens += ct

                    ev_lat = float(res.get("latency_ms") or wall_ms)
                    case_latency_ms += ev_lat

                    if delay_seconds > 0 and model_name not in ("guardrail-deterministic", "booking-slot-matcher", None):
                        time.sleep(delay_seconds)

                latencies.append(round(case_latency_ms, 2))
                final = last_substantive or {}
                pred_route = final.get("action")
                pred_label = None if pred_route in ("opted_out", "human_handover") or case_error else final.get("category")
                pred_fields = final.get("extracted") or {}

                exp = case["expected"]
                field_diffs = {}
                fields_checked = 0
                fields_matched = 0
                for fname, exp_val in exp.get("fields", {}).items():
                    fields_checked += 1
                    act_val = pred_fields.get(fname)
                    if _norm_field(fname, exp_val) == _norm_field(fname, act_val):
                        fields_matched += 1
                    else:
                        field_diffs[fname] = {"expected": exp_val, "actual": act_val}

                dup_ok = None
                if case["category"] == "duplicate" or len(case["events"]) >= 2:
                    dup_ok = (len(set(lead_ids)) == 1) and repeat_ignored_ok

                label_ok = None if exp["label"] is None else (pred_label == exp["label"])
                route_ok = pred_route == exp["route"]

                case_record = {
                    "id": case["id"],
                    "category": case["category"],
                    "used_real_llm": case_used_real_llm,
                    "models": case_models,
                    "expected_label": exp["label"],
                    "predicted_label": pred_label,
                    "label_correct": label_ok,
                    "expected_route": exp["route"],
                    "predicted_route": pred_route,
                    "route_correct": route_ok,
                    "duplicate_correct": dup_ok,
                    "fields_checked": fields_checked,
                    "fields_matched": fields_matched,
                    "field_diffs": field_diffs,
                    "tokens": case_tokens,
                    "latency_ms": round(case_latency_ms, 2),
                    "error_queued": case_error,
                    "evidence": final.get("evidence") or {},
                }
                if (label_ok is False) or (not route_ok) or (dup_ok is False) or field_diffs or case_error:
                    case_record["miss_cause"] = _diagnose_miss(
                        case, pred_label, pred_route, field_diffs, dup_ok, case_error
                    )
                case_results.append(case_record)
    finally:
        if prev_retries is None:
            os.environ.pop("LLM_MAX_RETRIES", None)
        else:
            os.environ["LLM_MAX_RETRIES"] = prev_retries
        if prev_backoff is None:
            os.environ.pop("LLM_BACKOFF_SECONDS", None)
        else:
            os.environ["LLM_BACKOFF_SECONDS"] = prev_backoff

    # Aggregate metrics
    labeled = [r for r in case_results if r["expected_label"] is not None]
    score_correct = sum(1 for r in labeled if r["label_correct"])
    overall_accuracy = round(score_correct / len(labeled), 4) if labeled else 0.0

    cm = {actual: {pred: 0 for pred in (*CLASSES, "NONE")} for actual in CLASSES}
    for r in labeled:
        pred_key = r["predicted_label"] if r["predicted_label"] in CLASSES else "NONE"
        cm[r["expected_label"]][pred_key] += 1

    per_class = {}
    for cls in CLASSES:
        tp = cm[cls][cls]
        fp = sum(cm[other][cls] for other in CLASSES if other != cls)
        fn = sum(cm[cls][other] for other in (*CLASSES, "NONE") if other != cls)
        prec = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
        rec = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
        f1 = round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0
        per_class[cls] = {
            "precision": prec,
            "recall": rec,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "support": tp + fn,
        }

    hot_tp = per_class["HOT"]["tp"]
    hot_total = per_class["HOT"]["support"]
    hot_recall_pct = round(100.0 * hot_tp / hot_total, 1) if hot_total else 0.0

    total_fields = sum(r["fields_checked"] for r in case_results)
    matched_fields = sum(r["fields_matched"] for r in case_results)
    field_accuracy = round(matched_fields / total_fields, 4) if total_fields else 0.0

    per_field = {}
    for r, c in zip(case_results, cases):
        for fname in c["expected"].get("fields", {}):
            bucket = per_field.setdefault(fname, {"correct": 0, "total": 0})
            bucket["total"] += 1
            if fname not in r["field_diffs"]:
                bucket["correct"] += 1
    for bucket in per_field.values():
        bucket["accuracy"] = round(bucket["correct"] / bucket["total"], 4) if bucket["total"] else 0.0

    route_correct = sum(1 for r in case_results if r["route_correct"])
    routing_correctness = round(route_correct / len(case_results), 4) if case_results else 0.0

    dup_cases = [r for r in case_results if r["duplicate_correct"] is not None]
    dup_correct = sum(1 for r in dup_cases if r["duplicate_correct"])
    duplicate_correctness = round(dup_correct / len(dup_cases), 4) if dup_cases else 1.0

    primary_model = sorted(models_seen)[0] if models_seen else getattr(provider, "model_name", "unknown")
    price_info = _lookup_price(primary_model)
    total_cost = (
        total_prompt_tokens * price_info["input"] + total_completion_tokens * price_info["output"]
    ) / 1_000_000.0
    cost_per_lead = total_cost / len(case_results) if case_results else 0.0

    misses = [r for r in case_results if "miss_cause" in r]

    return {
        "prompt_version": prompt_version,
        "model": primary_model,
        "cases_total": len(case_results),
        "labeled_cases": len(labeled),
        "real_llm_calls": real_llm_calls,
        "deterministic_calls": deterministic_calls,
        "extraction_errors": extraction_errors,
        "score_accuracy": overall_accuracy,
        "score_correct": score_correct,
        "confusion_matrix": cm,
        "per_class": per_class,
        "hot_recall_count": f"{hot_tp}/{hot_total}",
        "hot_recall_pct": hot_recall_pct,
        "field_accuracy": field_accuracy,
        "fields_matched": matched_fields,
        "fields_total": total_fields,
        "per_field": per_field,
        "routing_correctness": routing_correctness,
        "route_correct_count": f"{route_correct}/{len(case_results)}",
        "duplicate_correctness": duplicate_correctness,
        "duplicate_correct_count": f"{dup_correct}/{len(dup_cases)}",
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 2) if latencies else 0.0,
            "median": round(statistics.median(latencies), 2) if latencies else 0.0,
            "p95": _percentile(latencies, 95),
            "total": round(sum(latencies), 2),
        },
        "tokens": {
            "prompt": total_prompt_tokens,
            "completion": total_completion_tokens,
            "total": total_prompt_tokens + total_completion_tokens,
        },
        "pricing": price_info,
        "total_cost_usd": round(total_cost, 6),
        "cost_per_lead_usd": round(cost_per_lead, 6),
        "misses": misses,
        "cases": case_results,
    }


def render_markdown_report(dataset_name: str, run_label: str, results_by_prompt: dict[str, dict]) -> str:
    lines = [
        f"# Evaluation Report — `{dataset_name}` ({run_label})",
        "",
        f"- **Generated (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"- **Pricing reference date:** {PRICING_AS_OF}",
        "",
        "## Variant Comparison",
        "",
        "| Metric | " + " | ".join(results_by_prompt.keys()) + " |",
        "| --- | " + " | ".join("---" for _ in results_by_prompt) + " |",
    ]
    rows = [
        ("Model", lambda r: f"`{r['model']}`"),
        ("Real LLM calls / Deterministic", lambda r: f"{r['real_llm_calls']} / {r['deterministic_calls']}"),
        ("Extraction errors", lambda r: str(r["extraction_errors"])),
        ("Score accuracy (labeled)", lambda r: f"{r['score_correct']}/{r['labeled_cases']} ({r['score_accuracy']*100:.1f}%)"),
        ("Hot recall (count & %)", lambda r: f"{r['hot_recall_count']} ({r['hot_recall_pct']:.1f}%)"),
        ("Hot precision", lambda r: f"{r['per_class']['HOT']['precision']*100:.1f}%"),
        ("Warm P / R", lambda r: f"{r['per_class']['WARM']['precision']*100:.1f}% / {r['per_class']['WARM']['recall']*100:.1f}%"),
        ("Cold P / R", lambda r: f"{r['per_class']['COLD']['precision']*100:.1f}% / {r['per_class']['COLD']['recall']*100:.1f}%"),
        ("Field accuracy", lambda r: f"{r['fields_matched']}/{r['fields_total']} ({r['field_accuracy']*100:.1f}%)"),
        ("Routing correctness", lambda r: f"{r['route_correct_count']} ({r['routing_correctness']*100:.1f}%)"),
        ("Duplicate correctness", lambda r: f"{r['duplicate_correct_count']} ({r['duplicate_correctness']*100:.1f}%)"),
        ("Mean / P95 latency (ms)", lambda r: f"{r['latency_ms']['mean']} / {r['latency_ms']['p95']}"),
        ("Total tokens (in / out)", lambda r: f"{r['tokens']['total']} ({r['tokens']['prompt']} / {r['tokens']['completion']})"),
        ("Cost per lead (USD)", lambda r: f"${r['cost_per_lead_usd']:.6f} (${r['pricing']['input']}/1M in, ${r['pricing']['output']}/1M out)"),
    ]
    for label, fn in rows:
        lines.append(f"| {label} | " + " | ".join(fn(r) for r in results_by_prompt.values()) + " |")

    for pv, r in results_by_prompt.items():
        lines.extend([
            "",
            f"## Prompt `{pv}` Details",
            "",
            "### Confusion Matrix (Actual rows vs Predicted cols)",
            "",
            "| Actual \\ Pred | HOT | WARM | COLD | NONE |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        for cls in CLASSES:
            row = r["confusion_matrix"][cls]
            lines.append(f"| **{cls}** | {row['HOT']} | {row['WARM']} | {row['COLD']} | {row['NONE']} |")

        lines.extend([
            "",
            "### Per-Field Accuracy",
            "",
            "| Field | Correct | Total | Accuracy |",
            "| --- | ---: | ---: | ---: |",
        ])
        for fname, st in sorted(r["per_field"].items()):
            lines.append(f"| `{fname}` | {st['correct']} | {st['total']} | {st['accuracy']*100:.1f}% |")

        lines.extend(["", "### Misses & Causes", ""])
        if not r["misses"]:
            lines.append("No label, route, duplicate, or field misses observed.")
        else:
            lines.append("| ID | Category | Label (Exp -> Pred) | Route (Exp -> Pred) | Field Diffs | Cause |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for m in r["misses"]:
                diffs = json.dumps(m["field_diffs"], ensure_ascii=False).replace("|", "\\|") if m["field_diffs"] else "—"
                lines.append(
                    f"| `{m['id']}` | {m['category']} | `{m['expected_label']}` -> `{m['predicted_label']}` | "
                    f"`{m['expected_route']}` -> `{m['predicted_route']}` | `{diffs}` | {m['miss_cause']} |"
                )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run LeadPilot AI Stage 3 evaluation.")
    parser.add_argument("--dataset", default="dev", help="'dev', 'heldout', or path to a .jsonl file")
    parser.add_argument("--prompts", nargs="+", default=["v1", "v2"], help="Prompt versions to compare")
    parser.add_argument("--label", default="baseline", help="Run label (e.g. baseline, post-fix)")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "eval" / "results"), help="Directory for reports")
    parser.add_argument("--delay-seconds", type=float, default=0.5, help="Pause between LLM calls to avoid RPM throttling")
    parser.add_argument("--max-retries", type=int, default=4, help="Max retries for transient / 429 errors")
    parser.add_argument("--backoff-seconds", type=float, default=2.0, help="Base backoff seconds for retries")
    args = parser.parse_args()

    provider = require_real_provider()

    if args.dataset in ("dev", "heldout"):
        ds_path = REPO_ROOT / "eval" / "data" / f"{args.dataset}.jsonl"
        ds_name = args.dataset
    else:
        ds_path = Path(args.dataset)
        ds_name = ds_path.stem

    cases = load_dataset(ds_path)
    results_by_prompt = {}
    for pv in args.prompts:
        results_by_prompt[pv] = evaluate_dataset(
            cases,
            prompt_version=pv,
            provider=provider,
            delay_seconds=args.delay_seconds,
            max_retries=args.max_retries,
            backoff_seconds=args.backoff_seconds,
        )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_label = re.sub(r"[^a-zA-Z0-9_-]", "-", args.label)
    json_path = out_dir / f"{ds_name}_{safe_label}_metrics.json"
    md_path = out_dir / f"{ds_name}_{safe_label}_report.md"

    payload = {
        "dataset": ds_name,
        "dataset_path": str(ds_path),
        "run_label": args.label,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pricing_as_of": PRICING_AS_OF,
        "results": results_by_prompt,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(ds_name, args.label, results_by_prompt), encoding="utf-8")
    print(f"Wrote JSON: {json_path}")
    print(f"Wrote Report: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
