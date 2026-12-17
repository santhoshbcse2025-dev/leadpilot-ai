# Mini PRD — LeadPilot AI

## 1. Problem & Goal
**TechNova Solutions**, a small technology-services firm (websites, mobile apps, AI/ML builds, custom CRM/ERP software), receives inbound enquiries via **Instagram** and its **website**. Manual triage in spreadsheets causes slow response times, inconsistent qualification, missed follow-ups on high-intent buyers, and duplicate effort across channels.

**Goal:** Automate inbound **Capture -> Qualify -> Store -> Score -> Act** end to end with deterministic business rules, full CRM auditability, and safe human handover boundaries.

---

## 2. Target Users
1. **Inbound Prospect (End User):** Reaches out via Instagram DM/comment or website form; expects fast, relevant replies, clear slot choices if ready to talk, and immediate respect for `"STOP"` opt-outs.
2. **Sales / Account Lead (Reviewer & Closer):** Wants qualified Hot leads pre-booked on Google Meet, Warm leads clarified automatically, and sensitive/uncertain leads queued in **Human Review** with full context and score history.
3. **Engineering / Ops Owner:** Monitors API health, rate limits, error queue retries, audit logs (model, prompt version, tokens, latency), and evaluation metrics.

---

## 3. Scope: Automated vs. Human Handover

| Automated by LeadPilot AI | Handed Over to Human (`Handed Over` / `reviews`) |
| --- | --- |
| Payload normalisation (`instagram`, `website`) & HTTP rate limiting (`429`) | **Sensitive cases:** legal threats, complaints, abusive language, explicit human requests (`0` automated outbound) |
| Idempotency (`(source, event_id)`) & cross-channel deduplication (`email`, `phone`, `handle`) | **Identity conflicts:** one payload matching 2+ distinct leads (`identity_conflict`) |
| Structured fact extraction via LLM (`v1`/`v2`) with Pydantic validation, retries & 1 JSON repair | **Low confidence:** heuristic confidence `< 0.65` |
| Deterministic 0–100 rubric scoring, category assignment (`HOT`/`WARM`/`COLD`), & state machine | **Extraction / slot / contact failures:** exhausted LLM retries/repair (`llm_extraction_failed`), missing contact route (`no_contact_route`), or zero free slots |
| Slot offering (`config/meeting_slots.json`) & booking confirmation (`[SIMULATED]` Meet link) | **Audited resolution:** `accept`, `reject`, `edit` (re-scores), or `escalate` via Human Review queue |
| Max 2 clarifying questions + 24h timeout conservative rescore (`-15`) | Final commercial scoping, pricing negotiation, and custom proposals |

---

## 4. Success Metrics & Guardrails

### Product & Funnel Metrics
- **Speed-to-Lead:** Time from webhook receipt to first outbound message (`clarify` / `booking` / `follow_up`).
- **Hot-Lead Recall & Capture Rate:** Percentage of true Hot leads classified `HOT` (`hot_recall_pct`, prioritized over precision so buyers aren't lost) and share completing slot selection (`Booked`).
- **Human Handover Acceptance Rate:** Share of `reviews` items resolved as `accepted` or `edited` vs false-positive escalations (tracked via `reviews.state` & `audit`).
- **Deduplication & Suppression Accuracy:** Zero duplicate leads across shared identities; `0` outbound messages sent to `Opted-out` or `Handed Over` leads.

### Operational & Safety Guardrails
- **Cost & Latency Budget:** Token usage and latency logged per event in `audit` (target sub-3s qualification with `gemini-3.5-flash-lite` at `$0.30/$2.50` per 1M tokens).
- **No Unapproved Commitments:** Outbound messages use fixed templates (`TEMPLATES`) and config slots only — never LLM-generated pricing or dates.
- **PII Protection:** Email/phone masked in `events.masked_text`, `audit`, `reviews.notes`, and fallback logs; secrets live strictly in git-ignored `.env`.

---

## 5. Risks & Mitigations

| Risk | Mitigation in Current Code |
| --- | --- |
| **Prompt injection inflating score** | `<untrusted_lead_message>` wrapper + clause-level `strip_injection()` + Pydantic `extra="forbid"` excluding score/status + deterministic `scoring.py`. |
| **False-positive handovers losing Hot leads** | Negative lookaheads in `guardrails.py` (`"human resources software"`, `"fraud detection"`, `"complaint management"`, `"refund workflow"`). |
| **LLM outage / malformed JSON / 429 limits** | Bounded retries with `Retry-After` backoff, 1 repair call, then `errors` queue + `reviews` handover + `POST /errors/retry`. |
| **SQLite lock or disk failure** | `BEGIN IMMEDIATE` serialization, lock retries, and `DatabaseWriteError` masked JSONL dead-letter log + HTTP `503`. |
| **Clarification spam or stuck leads** | Max 2 clarifying questions (`MAX_CLARIFICATION_QUESTIONS`), max 3 outbound / 7 days (`MAX_MESSAGES`), and 24h timeout conservative rescoring. |
