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
7. **SQLite Auth, History API & Hybrid 70/30 Keras ML (`auth.py`, `history.py`, `ml_model.py`, `ml/`):**
   - Salted `PBKDF2-HMAC-SHA256` (`200,000` iterations) SQLite authentication (`users`, `sessions`, 24h bearer tokens) with default seeded reviewer (`admin@technova.local` / `LeadPilot@2026`).
   - `GET /history` unified database telemetry across all 12 SQLite tables (with password hashes and tokens redacted).
   - Keras MLP classifier (`Dense(64) -> BatchNorm -> Dropout(0.25) -> Dense(32) -> Dropout(0.20) -> Dense(1, Sigmoid)`) trained on **70.0% Kaggle** (`ashydv/leads-dataset`, `9,240` rows) + **30.0% Synthetic** (`3,960` rubric-labeled rows) saved to `models/lead_scorer.keras` (`85.34%` test accuracy, `0.9112` ROC-AUC).
8. **Next.js 14 Dashboard (`frontend/`):** 4-page Tailwind dark-navy UI backed exclusively by FastAPI:
   - `/` (**Lead Simulator**): live demo scenarios, workflow trace, extracted JSON + evidence quotes, and 7-figure visual gallery.
   - `/leads` (**Leads CRM & Analytics**): category pie chart, workflow bar charts, dual Accuracy & BCE Loss epoch line graphs, Keras test metrics & scoring weights bar charts, 7-figure gallery lightbox, and lead detail drawer.
   - `/reviews` (**Human Review Queue**): audited `accept`, `reject`, `edit`, and `escalate` queue.
   - `/history` (**History & SQLite DB**): 12-table row counts, chronological history timeline, 1-click demo seeding, raw 11-table explorer, and 7 visual figures.
9. **Project Report & Presentation (`docs/`):**
   - [`docs/LeadPilot_AI_Project_Report.docx`](docs/LeadPilot_AI_Project_Report.docx): 50-page Times New Roman report (bold headings, 7 embedded figures, UI/API captures, 12-table SQLite dumps, complete 50-case catalog), verified via Microsoft Word PDF export.
   - [`docs/LeadPilot_AI_Presentation.pptx`](docs/LeadPilot_AI_Presentation.pptx): 15-slide Times New Roman executive presentation including all 7 figures.

---

## Design Decisions & Assumptions

- **Deterministic Python owns commercial decisions (AI only extracts):** Allowing an LLM to emit scores, categories, or state transitions exposes the pipeline to prompt injection (`D15`, `H27`) and threshold drift. Locking `LLMQualificationOutput` with `extra="forbid"` forces all scoring (`scoring.py`), status transitions (`state.py`), and routing into auditable Python code.
- **Branch isolation between Prewise core and Kaggle/ML extension:** Prewise grading (`master`, commit `fcfd7be`) strictly prohibits Kaggle rows and ML scoring. All Kagglehub ingestion, Keras training, SQLite auth, `/history` UI, and visual report extensions are cleanly isolated on `feat/ml-login-extension` so the evaluation core remains uncontaminated.
- **Shared feature mapper (`ml_model.py` + `train_keras.py`):** Both offline Kaggle/Synthetic training and online `POST /ml/predict` inference use identical `build_feature_vector()` normalization (`11` signals) and training-split Z-score statistics (`models/preprocessing.json`) to eliminate training-serving skew.
- **Rubric & conservative timeout thresholds (`backend/app/scoring.py`, documented in [`docs/LeadPilot_AI_Project_Report.docx`](docs/LeadPilot_AI_Project_Report.docx)):** `HOT` requires `score >= 75` with zero missing core fields (`service`, `budget_inr`, `timeline_days`); `WARM` spans `45–74`; `COLD` is `< 45` or `low_intent`/`out_of_scope`. Unanswered clarifications after `CLARIFICATION_TIMEOUT_HOURS` (`24h`) apply a `-15` penalty and block `HOT` promotion.
- **Explicit status extensions (`state.py`):** Extends the assignment example statuses (`New`, `Qualifying`, `Scored`, `Follow-up Sent`, `Handed Over`, `Closed`, `Opted-out`) with **`Awaiting Reply`** and **`Booked`** so unanswered clarifications and confirmed slots remain distinct from `Closed` nurture records.
- **Plain `sqlite3` + `httpx` over heavy ORMs/agent frameworks:** Keeps dependencies minimal (`6` backend packages for core API), makes `BEGIN IMMEDIATE` transaction serialization and dead-letter error handling transparent, and remains trivial to inspect end to end.
- **Simulated external integrations & honest telemetry:** Outbound sends (`simulated_sent`) and Google Meet links (`https://meet.google.com/sim-...`) carry explicit `[SIMULATED]` labels; zero real external messages or calendar invites are faked.

---

## Setup Instructions & How to Run

### 1. Environment Variables
Copy `.env.example` to `.env` at `leadpilot-ai/.env` (never commit `.env`):
```env
LEADPILOT_MODE=offline       # or 'llm' when an API key is configured below
LLM_PROVIDER=gemini          # gemini | openai | groq | openrouter | anthropic | ollama
LLM_MODEL=gemini-3.5-flash-lite
LLM_PROMPT_VERSION=v2        # v1 (zero-shot) | v2 (few-shot with evidence)
GEMINI_API_KEY=<optional-key-for-live-llm-mode>
```

### 2. Backend Setup, Build & Test Verification
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m compileall app ..\ml ..\eval
python -m pytest -p no:langsmith -v
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 3. Kaggle Dataset Download, Keras Training & Visual Charts (Extension Branch)
Requires `tensorflow`, `keras`, `kagglehub`, `matplotlib`, `python-docx`, and `python-pptx`:
```python
# Download Kaggle Leads Dataset (ashydv/leads-dataset) and place at data/kaggle/Lead Scoring.csv
import shutil
from pathlib import Path
import kagglehub

path = Path(kagglehub.dataset_download("ashydv/leads-dataset"))
dst = Path("data/kaggle/Lead Scoring.csv")
dst.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(path / "Leads.csv", dst)
```
```powershell
python ml\train_keras.py       # Trains 70% Kaggle + 30% Synthetic MLP -> models/lead_scorer.keras
python ml\generate_visuals.py  # Generates 7 high-res PNG charts -> frontend/public/charts/
```

### 4. Evaluation Harness (requires real LLM key in `.env`)
```powershell
python eval/run_eval.py --dataset dev --prompts v1 v2 --label dev-baseline
python eval/run_eval.py --dataset heldout --prompts v1 v2 --label baseline
```

### 5. Frontend Build & Run (Node.js LTS v20+/v26)
```powershell
cd frontend
copy .env.local.example .env.local
npm install
npm run build                  # Verified clean compilation (7/7 static routes)
npm run start                  # Opens at http://127.0.0.1:3000 (API at 127.0.0.1:8000)
```
Sign in using default reviewer credentials **`admin@technova.local`** / **`LeadPilot@2026`** or register a new SQLite account directly in the UI.

---

## Build & Test Verification Status (Pre-Deployment Checklist)

- **Backend compilation & automated test suite:** `33 passed, 0 failed, 0 skipped` (`python -m pytest -p no:langsmith -v` across all 7 test modules covering pipeline, LLM mocks/repairs, workflows, evaluation harness, demo API, salted auth + 70/30 Keras training, and sanitized `/history` DB queries).
- **Frontend production build:** `npm run build` exited `0` (TypeScript, ESLint, and Next.js static prerender across `/`, `/leads`, `/reviews`, `/history`).
- **Keras 70/30 model training:** Executed on `9,240` Kaggle rows (`70.0%`) + `3,960` synthetic rows (`30.0%`), saving `models/lead_scorer.keras` with `0.8534` test accuracy (`0.9112` ROC-AUC).
- **Report & slide deliverables:** Microsoft Word PDF render confirmed `50` pages strictly in Times New Roman with bold headings; PowerPoint verified at `15` slides embedding all 7 PNG figures.
- **Live HTTP verification:** FastAPI (`:8000`) and Next.js (`:3000`) verified live over TCP (`200 OK` on `/health`, `/auth/login`, `/auth/me`, `/ml/metrics`, `/ml/predict`, `/analytics`, `/history`, `/`, `/leads`, `/reviews`, and `/charts/01..07_*.png`).
- **Honest pending gap:** Live LLM evaluation (`eval/run_eval.py`) has **not yet run against a live LLM API key** because `.env` has no key configured in this workspace; offline evaluation harness correctness is verified via `httpx.MockTransport` (`test_stage3_eval.py`).

---

## AI Assistance Disclosure

- **Initial starter backend:** Drafted with **Claude** (`backend/app/` core skeleton, rule-based `extractor.py`, initial 12 tests).
- **Subsequent stages:** Extended with **Antigravity** (Stage 1 multi-provider `llm.py` & `prompts/`, Stage 2 booking/clarification/review/rate-limit/recovery/DB-fallback workflows, Stage 3 datasets & `eval/run_eval.py`, Stage 4 Next.js UI scaffold, Stage 5 documentation).
- **Human review & changes made directly:** Audited status extensions (`Booked`), clarification `-15` conservative penalty trade-off, held-out dataset labels (`eval/data/heldout.jsonl`), API key provisioning decisions, and verification scope.
