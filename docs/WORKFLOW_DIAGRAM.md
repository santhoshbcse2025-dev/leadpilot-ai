# LeadPilot AI — Workflow Diagram

End-to-end flow covering inbound sources, guardrails, AI/offline extraction, SQLite CRM de-duplication, deterministic scoring, routing, follow-up/booking, human handover, and failure/recovery paths.

```mermaid
flowchart TD
    %% Inbound Sources
    IG["Instagram DM / Comment / Lead Form"] --> WH["POST /webhooks/enquiry<br/>(Inbound schema + RateLimiter 429)"]
    WEB["Website Form Payload"] --> WH

    WH --> IDEM{"Idempotency check:<br/>(source, event_id) in events?"}
    IDEM -- "Yes" --> DUP["Return ignored_repeat<br/>(0 LLM calls, 0 outbound)"]
    IDEM -- "No" --> GUARD["Deterministic Guardrails<br/>(guardrails.py)"]

    %% Guardrail Gates
    GUARD --> OPT{"is_opt_out?"}
    OPT -- "Yes (STOP / unsubscribe)" --> S_OPT["State -> Opted-out<br/>action=opted_out (0 outbound)"]
    OPT -- "No" --> SENS{"sensitive_reason?<br/>(legal, complaint, human_request, abusive)"}
    SENS -- "Yes" --> S_HAND["State -> Handed Over<br/>Open review ticket (0 outbound)"]

    %% Booking reply shortcut vs extraction
    SENS -- "No" --> INJ["strip_injection()<br/>(clause-level strip; keeps business facts)"]
    INJ --> SLOT_CHK{"Existing lead has offered_slots<br/>& reply matches slot?"}
    SLOT_CHK -- "Yes" --> BOOK_OK["booking.create_booking()<br/>Simulated Meet link + confirmation<br/>State -> Booked"]
    SLOT_CHK -- "No" --> MODE{"LEADPILOT_MODE / .env key"}

    %% Qualification
    MODE -- "llm (default when key present)" --> LLM["llm.qualify() via HTTPProvider<br/>Untrusted wrapper + Pydantic LLMQualificationOutput<br/>Timeout + 429/5xx backoff retries + 1 JSON repair"]
    MODE -- "offline (explicit/unconfigured)" --> RULES["extractor.extract()<br/>[SIMULATION MODE: rules-sim-v1]"]

    LLM -- "Retries & repair exhausted" --> ERR_Q["Insert errors(stage='llm_extract')<br/>Open review(llm_extraction_failed)<br/>State -> Handed Over"]
    LLM -- "Valid JSON" --> CRM
    RULES --> CRM

    %% CRM & Scoring
    CRM["SQLite BEGIN IMMEDIATE (db.py)<br/>Deduplicate via identities (email/phone/handle)<br/>Merge non-null extracted facts<br/>Record events, audit (model, tokens, latency)"] --> SCORE["scoring.score(facts, has_contact)<br/>Deterministic 0-100 rubric + confidence"]

    SCORE --> CONF{"Len(matches) > 1 or<br/>Handed Over or<br/>no_contact or conf < 0.65?"}
    CONF -- "Yes" --> REV["Open reviews row<br/>action=human_review"]
    CONF -- "No" --> ROUTE{"Category & Missing Fields"}

    ROUTE -- "HOT (score>=75, complete)" --> HOT_ACT["Offer slots from config/meeting_slots.json<br/>outbound(template='booking')<br/>State -> Follow-up Sent"]
    ROUTE -- "Incomplete & clarify_count < 2" --> CLAR["Ask <=2 missing fields<br/>outbound(template='clarify')<br/>State -> Awaiting Reply"]
    ROUTE -- "Incomplete & clarify_count >= 2" --> CONS["Conservative rescore (-15, never HOT)<br/>follow_up or nurture"]
    ROUTE -- "WARM (complete)" --> WARM_ACT["outbound(template='follow_up')<br/>State -> Follow-up Sent"]
    ROUTE -- "COLD / forced_cold" --> COLD_ACT["outbound(template='nurture')<br/>State -> Closed"]

    %% Outbound Delivery & Failures
    HOT_ACT --> CAP{"Outbound < 3 in 7 days<br/>& not Opted-out?"}
    CLAR --> CAP
    CONS --> CAP
    WARM_ACT --> CAP
    COLD_ACT --> CAP

    CAP -- "No (>=3)" --> BLK["action=blocked_message_limit"]
    CAP -- "Yes" --> DELIV["deliver() (max 3 attempts)<br/>[Simulated send]"]
    DELIV -- "Success" --> SENT["outbound.status = simulated_sent"]
    DELIV -- "Exhausted" --> ERR_D["Insert errors(stage='delivery')"]

    %% Async / Recovery / Human Actions
    REV --> HUM["Human Review Queue (/reviews/{id}/action)<br/>accept | reject | edit | escalate -> audited"]
    S_HAND --> HUM
    ERR_Q --> RETRY["POST /errors/retry<br/>Replays delivery or llm_extract"]
    ERR_D --> RETRY
    PEND["Startup / POST /jobs/recover-outbound"] --> DELIV
    EXP["POST /jobs/expire-clarifications (>24h)"] --> CONS
    DBFAIL["SQLite Write Failure (DatabaseWriteError)"] --> DLQ["Masked JSONL fallback log<br/>(leadpilot_errors.jsonl) + HTTP 503"]
```
