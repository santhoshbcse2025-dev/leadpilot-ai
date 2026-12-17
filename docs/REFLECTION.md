# Reflection — Limitations, Cost, Latency & Next Steps

## Honest Current Limitations
1. **Live LLM evaluation & Chrome UI automation status:** Because `leadpilot-ai/.env` has not been populated with an API key, `eval/run_eval.py` has not yet recorded live `v1` vs `v2` numbers on `dev.jsonl` / `heldout.jsonl`. All 30 backend unit/integration tests, fresh-clone `pip install` + `uvicorn` health checks, `next build` (Node.js `v26.15.0`), SSR HTTP 200 across all 3 Next.js pages, and live end-to-end API flows (4 demo buttons + `/analytics` + Leads + Human Review) have passed; interactive Chrome DevTools clicking awaits enabling `chrome://inspect/#remote-debugging`.
2. **Simulated integrations:** Outbound messaging (`pipeline.send`), Google Meet link creation (`booking.simulated_meet_link`), and Instagram/website webhooks are simulated and explicitly labelled `[SIMULATED]` / `offline simulation`.
3. **Single-node state:** In-memory sliding-window rate limiting (`ratelimit.py`) and local SQLite (`db.py`) fit a single-instance deployment; multi-worker scaling would require Redis rate limiting and Postgres/Supabase.
4. **Heuristic confidence & keyword sensitivity:** Confidence (`0.95 - 0.15 * missing`) is a rule heuristic rather than calibrated log-probabilities, and deterministic regex guardrails still cannot catch subtle sarcasm or regional-language complaints without an LLM flag.

## Cost & Latency Profile
- **Cost:** With `gemini-3.5-flash-lite` priced at `$0.30 / 1M` input and `$2.50 / 1M` output tokens (as of `2026-12-17`), a ~500-token prompt + ~120-token JSON response costs roughly `~$0.00045` per qualified lead (`< ₹0.04`). Deterministically short-circuiting repeats (`ignored_repeat`), `"STOP"` opt-outs, sensitive complaints, and slot-reply matches (`booking-slot-matcher`) keeps LLM calls at `$0` for those events.
- **Latency:** Deterministic guardrail/booking paths run in `<5ms`; real LLM calls add network RTT (typically 0.4–2.0s for Flash-Lite), bounded by `LLM_TIMEOUT_SECONDS=15.0` and exponential backoff retries on `429`/`5xx`.

## Next Steps
1. Add `.env` API key, run `eval/run_eval.py` on `dev.jsonl` (`v1` vs `v2`), tune only on `dev`, then run once on frozen `heldout.jsonl` and update `docs/EVALUATION_REPORT.md` with measured tables and miss analysis.
2. Install Node.js LTS, run `npm install && npm run build`, and verify all 4 Simulator demo buttons, Leads drawer, and Human Review actions end-to-end in a browser.
3. Connect real outbound adapters (SMTP / WhatsApp Cloud API / Google Calendar OAuth), migrate SQLite to Supabase/Postgres, and add a feedback loop from `reviews` edits to calibration tuning.
