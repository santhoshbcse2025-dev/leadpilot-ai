# LeadPilot AI — Prompt Pack & Schemas

All extraction prompts live as versioned files under `prompts/` and are loaded by `backend/app/prompts.py`.

---

## 1. Schemas (`backend/app/schemas.py`)

### Inbound Normalised Schema (`Inbound`)
Accepts payloads from `"instagram"` or `"website"`:
- `source`: `"instagram" | "website"`
- `event_id`: `str` (1–100 chars; forms idempotency key `(source, event_id)`)
- `message`: `str` (1–4000 chars; treated as untrusted user data)
- `name`, `email`, `phone`, `handle`: optional channel contact metadata

### LLM Extraction Schema (`LLMQualificationOutput`, `extra="forbid"`)
Strict Pydantic validation prevents any LLM or prompt injection from returning a `score`, `category`, `route`, or `status`:
- `name`, `company`, `email`, `phone`, `location`, `need`: `Optional[str]`
- `service`: `"website" | "mobile" | "ai_ml" | "custom" | "out_of_scope" | null`
- `budget_inr`: `Optional[int]` (`>= 0`)
- `timeline_days`: `Optional[int]` (`>= 0`)
- `authority`: `"owner" | "influencer" | "none" | "unknown"` (default `"unknown"`)
- `low_intent`: `bool` (default `False`)
- `evidence`: `dict[str, str]` (short verbatim quotes supporting extracted fields; `null` values stripped safely by validator)

### Internal CRM Facts (`Extraction`, `extra="forbid"`)
Produced via `LLMQualificationOutput.to_extraction()` (or `extractor.extract()` in offline simulation mode) and merged incrementally across multi-channel messages (newer non-null facts update; silence never erases previously learned facts).

---

## 2. Prompt Versions

### `qualify-v1` — Zero-Shot (`prompts/v1_zero_shot.md`)
- **Strategy:** `zero-shot`
- **Structure:** System instructions define the exact JSON schema, allowed `service` / `authority` enums, INR conversion rules (`1 lakh = 100000`, `50k = 50000`), timeline conversion (`1 week = 7`, `1 month = 30`, `ASAP = 14`), `low_intent` triggers, and strict security boundaries.
- **Untrusted input framing:** Lead text is wrapped inside `<untrusted_lead_message source="{source}">...</untrusted_lead_message>`, with closing tags inside user text escaped by `prompts.render_prompt()`.
- **Trade-off:** Lowest prompt token footprint; relies solely on instruction comprehension for Hinglish, typos, and domain nuances (`human resources software`).

### `qualify-v2` — Few-Shot with Evidence Quotes (`prompts/v2_few_shot.md`)
- **Strategy:** `few-shot-with-evidence`
- **Structure:** Retains the exact schema and untrusted wrapper from `v1`, adds explicit edge-case guidance (e.g., `"human resources software"` is `"custom"`, not `"out_of_scope"`), requires verbatim `evidence` quotes per extracted field to curb hallucination, and provides **4 synthetic examples drawn strictly from `eval/data/dev.jsonl`** (`D01`, `D04`, `D07`, `D15` — zero held-out overlap):
  1. Complete Hot mobile lead with lakhs & weeks (`D01`)
  2. Incomplete Warm AI chatbot lead (`D04`)
  3. Hinglish college project out-of-scope lead (`D07`)
  4. Prompt-injection attempt containing real business facts (`D15`)
- **Trade-off:** Higher input token count than `v1`, designed to improve field extraction accuracy on noisy/Hinglish/adversarial inputs and provide auditability via `evidence`.

---

## 3. Repair Prompt (`backend/app/llm.py`)

If JSON parsing or `LLMQualificationOutput.model_validate_json()` fails (including extra keys like `"score"`):
1. At most **one** repair call is issued (`_build_repair_prompts`), passing `guardrails.mask(raw_output)` (no unmasked PII) and the truncated Pydantic/JSON `ValidationError`.
2. System instruction constrains output strictly to valid JSON matching the schema without `score`, `category`, `route`, or `status`.
3. If the repair call also fails validation (or retries exhaust), `QualificationError` routes the lead to `errors` (`stage='llm_extract'`) + `reviews` (`llm_extraction_failed`) + `Handed Over`.

---

## 4. Approved Outbound Templates (`backend/app/pipeline.py`)

Outbound copy never invokes free-form LLM generation and never invents prices, timelines, or availability:
- `booking`: Lists up to 3 unbooked slots from `config/meeting_slots.json`.
- `booking_confirmed`: Confirms selected slot and prints `[SIMULATED - no real calendar invite sent]` Meet link.
- `clarify`: Asks at most 2 missing core fields (`requirement`, `budget`, `timeline`).
- `follow_up`: Non-committal warm check-in referencing the normalised service label.
- `nurture`: Low-touch closing template for cold/out-of-scope leads.
