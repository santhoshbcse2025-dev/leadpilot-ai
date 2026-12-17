# LeadPilot AI (backend core)

Capture -> Qualify -> Store -> Score -> Act, running locally in **simulation mode**:
extraction is rule-based, not an LLM, and message delivery is simulated.

## Run
    python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    pytest -q
    uvicorn app.main:app --reload                        # open http://127.0.0.1:8000/docs

## Assumptions
- Hot: score >= 75 with requirement, budget and timeline. Warm: >= 45. Cold: below, or low intent / out of scope.
- Confidence is a heuristic and is not yet calibrated. Below 0.65 goes to review.
- At most 3 automated messages per lead in 7 days.
- Cross-channel merge needs a shared email, phone or handle.
- Plain sqlite3 is used instead of SQLAlchemy to keep the code small.

## Not built yet
LLM extraction with retry and repair, timeouts, clarification expiry, meeting-slot confirmation,
review actions, rate limiting, evaluation harness, UI, documents.

## AI assistance
This code was drafted with Claude. Review it and describe your own changes here.
