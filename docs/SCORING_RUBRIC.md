# LeadPilot AI — Scoring Rubric (`rubric-v1`)

> **Core rule:** Code computes every score, category, confidence value, and routing decision deterministically from structured facts extracted by the LLM (`backend/app/scoring.py`). The LLM never outputs a score or category.

## 1. Signal Weights (0–100 points)

| Signal | Max Points | Scoring Tiers | Why It Fits a Small Technology-Services Business |
| --- | :---: | --- | --- |
| **Need / Service Fit** | **25** | `25` for in-scope (`website`, `mobile`, `ai_ml`, `custom`); `0` if `None` or `out_of_scope` | An agency cannot scope or price work without knowing what capability is needed; out-of-scope requests (jobs, college projects, logos, SEO spam) waste sales time. |
| **Budget (INR)** | **25** | `25` if `>= ₹1,50,000`; `18` if `₹50,000–₹1,49,999`; `8` if `< ₹50,000`; `0` if missing | Custom web/app/AI builds typically have minimum viable delivery costs around ₹1.5L+; smaller budgets fit lighter packages (`WARM`/`COLD`) rather than senior discovery calls. |
| **Timeline** | **20** | `20` if `<= 31 days` (or ASAP/urgent); `12` if `32–92 days`; `5` if `> 92 days`; `0` if missing | Near-term launch deadlines convert fastest and risk getting poached by competitors if not routed to immediate booking. |
| **Decision Authority** | **20** | `20` for `owner` (Founder/CEO/CTO/Director); `14` for `influencer` (PM/Team Lead); `5` for `unknown`; `0` for `none` | Talking directly to a budget holder or project lead shortens sales cycles compared to unempowered enquiries or students. |
| **Reachability & Context** | **10** | `+5` for valid contact route (`email`, `phone`, or `handle`); `+5` for named `company` | Confirms the lead is real, B2B/legitimate, and actually reachable by automated follow-up or a sales rep. |

---

## 2. Category Thresholds & Routing

| Category | Rule | Default Route |
| --- | --- | --- |
| **HOT** | `not forced_cold` **and** `score >= 75` **and** zero missing core fields (`service`, `budget_inr`, `timeline_days`) | `start_booking` — offers available 30-min Google Meet slots from `config/meeting_slots.json` (`human_review` if no contact route exists). |
| **WARM** | `not forced_cold` **and** not HOT **and** `score >= 45` | `ask_clarification` if any core field is missing (max 2 questions); otherwise `follow_up` template. |
| **COLD** | `forced_cold` (`low_intent=True` or `service="out_of_scope"`) **or** `score < 45` | `nurture` template (`Closed`), or `ask_clarification` if incomplete (`not forced_cold`) with a reachable contact. |

- **Human-first overrides (before scoring):** `opt_out` -> `opted_out` (suppressed permanently); `sensitive` (`legal_threat`, `complaint`, `human_request`, `abusive`) -> `human_handover` (`Handed Over`, zero outbound messages sent).

---

## 3. Confidence Calibration & Review Gate

`confidence = 0.95 - 0.15 * len(missing_core_fields)` (floored at `0.20`), with `-0.15` when `min(|score - 75|, |score - 45|) <= 5` (boundary uncertainty), and `0.90` when `forced_cold`.
Leads below `REVIEW_BELOW = 0.65` route to `human_review` (`reviews` queue) instead of automated booking/follow-up.

---

## 4. Clarification Cap & `-15` Timeout Penalty (Documented Decision)

- **Clarification cap (`MAX_CLARIFICATION_QUESTIONS = 2`):** At most 2 clarifying questions are sent per lead so incomplete prospects are not spammed.
- **Timeout penalty (`CONSERVATIVE_PENALTY = 15` after `CLARIFICATION_TIMEOUT_HOURS = 24`):**
  - Per Assignment §4.1 (*"ask clarifying questions, and score conservatively if there is no reply"*) and §2 (*"Cold leads get low-touch nurture or are parked"*), any lead still in `Awaiting Reply` after 24 hours is penalized `-15` points, `-0.10` confidence, and **blocked from `HOT`**.
  - **Example 1 (1 missing field):** A lead with `need=25, budget=25, timeline=0, authority=20, reachability=10` (`80`) drops to `65` (`WARM`, `Follow-up Sent`) — protected from premature `HOT` booking.
  - **Example 2 (2 missing fields — Priya):** `"I'm Priya, founder of Bloom Studio. I need a website."` starts at `55` (`WARM`, `ask_clarification`). With no reply after 24 hours, `55 - 15 = 40` (`COLD`), parking her in low-touch `nurture` (`Closed`) so active sales follow-up stays focused on responsive leads. If she replies later, `Closed -> Qualifying` reopens and merges her new details.
  - **Trade-off noted:** `-15` treats unresponsive prospects with *both* budget and timeline missing as cold parking; `-10` would keep a named founder (`55 - 10 = 45`) in `WARM`. We keep `-15` for stricter follow-up discipline and track timeout conversion rates post-launch.

---

## 5. Status Flow & Documented Extensions

- **Assignment §4.1 example set:** `New -> Qualifying -> Scored -> Follow-up Sent -> Handed Over / Closed / Opted-out`.
- **Documented extensions enforced in `backend/app/state.py`:**
  - `Awaiting Reply` (starter): isolates leads waiting on clarification answers for the 24h timeout sweep.
  - `Booked` (Stage 2): marks Hot leads with a confirmed slot and `[SIMULATED]` Meet link separately from `Closed` (cold nurture / resolved reviews), while allowing `Booked -> Qualifying | Handed Over | Closed`.
