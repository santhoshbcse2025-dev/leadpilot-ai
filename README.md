# LeadPilot AI — Agentic Lead Qualification & Routing

LeadPilot AI automates inbound enquiry **Capture -> Qualify -> Store -> Score -> Act** for a small technology-services business (**TechNova Solutions**) receiving leads from **Instagram** and its **website**, with deterministic business rules, SQLite CRM persistence, guardrails, and audited human handover.

---

## Architecture Overview

1. **API & Rate Limiting (`backend/app/main.py`, `ratelimit.py`):** FastAPI server with sliding-window HTTP rate limiting (`429 Too Many Requests`), CORS, startup recovery of stuck `pending` outbound messages, and `503` fallback handling on SQLite write failures.
2. **Deterministic Guardrails (`backend/app/guardrails.py`):** Runs before any LLM call to catch opt-outs (`STOP`, `unsubscribe`), sensitive enquiries (`legal_threat`, `complaint`, `human_request`, `abusive` — with negative lookaheads preventing false positives on `"human resources software"` or `"fraud detection"`), surgical clause-level injection stripping (preserving real business facts), and PII masking (`[email]`, `[phone]`) in logs/audit.
3. **AI Qualification (`backend/app/llm.py`, `prompts/`):** Env-configured `HTTPProvider` (`gemini`, `openai`, `groq`, `openrouter`, `anthropic`, `ollama`) using `httpx`. Wraps untrusted lead text in `<untrusted_lead_message>` delimiters, validates output against strict Pydantic `LLMQualificationOutput` (`extra="forbid"` — forbids `score`/`status`), handles timeouts and `429`/`5xx` retries with `Retry-After` backoff, executes at most **one** repair call on malformed JSON, and routes exhausted failures to `errors` + `reviews` (`Handed Over`). Keeps `extractor.py` strictly as an explicitly labelled `rules-sim-v1 (offline simulation)` mode.
4. **Deterministic Scoring & State Machine (`backend/app/scoring.py`, `state.py`):** Code computes all scores (0–100 across need, budget, timeline, authority, reachability), categories (`HOT`, `WARM`, `COLD`), confidence, and status transitions (`New`, `Qualifying`, `Scored`, `Awaiting Reply`, `Follow-up Sent`, `Booked`, `Handed Over`, `Closed`, `Opted-out`).
5. **Workflows (`backend/app/booking.py`, `reviews.py`, `pipeline.py`, `db.py`):**
   - Cross-channel de-duplication (`identities`: email, last-10-digit phone, handle) & webhook idempotency (`events` unique `(source, event_id)`).
   - Hot leads receive available slots from `config/meeting_slots.json`, confirm by reply, and generate a `[SIMULATED]` Google Meet link in `bookings`.
   - Incomplete leads receive at most 2 clarifying questions; unanswered leads in `Awaiting Reply` after `CLARIFICATION_TIMEOUT_HOURS` (default `24h`) are conservatively re-scored (`-15` penalty, blocked from `HOT`).
   - Audited human review actions (`accept`, `reject`, `edit`, `escalate`) plus error-queue retry (`POST /errors/retry`) and JSONL dead-letter fallback (`leadpilot_errors.jsonl`).
6. **Evaluation (`eval/`):** Synthetic `dev.jsonl` (18 cases) and frozen `heldout.jsonl` (32 cases) plus `eval/run_eval.py` (fresh temp SQLite DB per run, real-LLM enforcement, dated pricing).
7. **Minimal UI (`frontend/`):** 3-page Next.js + Tailwind dashboard (Lead Simulator, Leads CRM + SQLite Analytics Charts & Detail Drawer, Human Review Queue) backed by `GET /analytics`, `/demo-cases`, `/leads`, `/reviews`. *Built with `next build` (Node.js `v26.15.0`) and verified HTTP 200 SSR + live API E2E across all routes.*

---

## Key Assumptions & Extensions

- **Rubric thresholds:** `HOT` requires `score >= 75` with all 3 core fields (`service`, `budget_inr`, `timeline_days`); `WARM` is `>= 45` (or missing fields above `45`); `COLD` is `< 45` or `low_intent` / `out_of_scope`. Low confidence (`< 0.65`) triggers human review.
- **Status flow extensions (`state.py`):** Extends the assignment's example statuses (`New`, `Qualifying`, `Scored`, `Follow-up Sent`, `Handed Over`, `Closed`, `Opted-out`) with **`Awaiting Reply`** (starter) and **`Booked`** (Stage 2) so pending clarifications and confirmed consultations remain distinct from cold/closed leads.
- **Clarification & messaging caps:** Max `2` clarifying questions per lead; max `3` outbound messages per `7` days; `CONSERVATIVE_PENALTY = 15` after `24h` timeout (documented in `docs/SCORING_RUBRIC.md`).
- **Simulated integrations:** Webhook delivery (`pipeline.send`) and Google Meet links (`booking.simulated_meet_link`) are explicitly labelled simulations (`simulated_sent` / `[SIMULATED]`) so no unapproved external messages or fake calendar invites are claimed.
- **Plain `sqlite3` + `httpx`:** Chosen over SQLAlchemy/LangChain for minimal dependencies, explicit `BEGIN IMMEDIATE` transaction serialization, and clear interview walkthrough explainability.

---

## Setup & How to Run

### 1. Environment Variables
Copy `.env.example` to `.env` at the repo root (`leadpilot-ai/.env`) and never commit `.env`:
```env
LEADPILOT_MODE=llm           # or 'offline' for labelled rules-sim-v1 simulation
LLM_PROVIDER=gemini          # gemini | openai | groq | openrouter | anthropic | ollama
LLM_MODEL=gemini-3.5-flash-lite
LLM_PROMPT_VERSION=v2        # v1 (zero-shot) | v2 (few-shot with evidence)
GEMINI_API_KEY=<your-key>
```

### 2. Backend & Tests
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -v
uvicorn app.main:app --reload        # API docs at http://127.0.0.1:8000/docs
```

### 3. Evaluation Harness (requires real LLM key in `.env`)
```bash
python eval/run_eval.py --dataset dev --prompts v1 v2 --label dev-baseline
python eval/run_eval.py --dataset heldout --prompts v1 v2 --label baseline
```

### 4. Frontend (requires Node.js LTS)
```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev                          # UI at http://127.0.0.1:3000
```

---

## Current Verification Status (Honest Snapshot)

- **Backend unit & integration tests:** `30 passed, 0 failed, 0 skipped` (`python -m pytest -p no:langsmith -v`).
- **Live HTTP `uvicorn` smoke test:** Verified over TCP HTTP (`/health`, `/config/slots`, `/webhooks/enquiry`, `/leads`, `/leads/{id}`, `/reviews`, `/reviews/{id}/action`, `/bookings`, `429` rate limit).
- **Live LLM evaluation (`eval/run_eval.py`):** Harness implemented and tested with `httpx.MockTransport`; **not yet run against a live LLM** because `.env` has not been populated with an API key yet.
- **Next.js UI (`frontend/`):** Built cleanly (`npm run build`, 0 errors on Node.js `v26.15.0`) and verified HTTP 200 SSR + live HTTP end-to-end flows (`/demo-cases`, `/webhooks/enquiry` for Hot/Warm/Cold/Adversarial + slot booking, `/analytics` SQLite charts, `/leads`, `/reviews`) against `uvicorn` + `next start`; interactive Chrome DevTools click automation did not run because `chrome://inspect/#remote-debugging` (`DevToolsActivePort`) was not enabled on Chrome.

---

## AI Assistance Disclosure

- **Initial starter backend:** Drafted with **Claude** (`backend/app/` core skeleton, rule-based `extractor.py`, initial 12 tests).
- **Subsequent stages:** Extended with **Antigravity** (Stage 1 multi-provider `llm.py` & `prompts/`, Stage 2 booking/clarification/review/rate-limit/recovery/DB-fallback workflows, Stage 3 datasets & `eval/run_eval.py`, Stage 4 Next.js UI scaffold, Stage 5 documentation).
- **Human review & changes made directly:** Audited status extensions (`Booked`), clarification `-15` conservative penalty trade-off, held-out dataset labels (`eval/LABEL_REVIEW.md`), API key provisioning decisions, and verification scope.
