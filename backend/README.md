# LeadPilot AI — Backend

FastAPI + Pydantic + SQLite backend for inbound lead qualification, scoring, routing, and human review.
See the repository [README](../README.md) for full architecture, deliverables, and setup instructions.

## Quick Run
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -v
uvicorn app.main:app --reload        # open http://127.0.0.1:8000/docs
```

## Notes
- Configure `.env` at the repository root (`../.env`, copied from `../.env.example`) with `LEADPILOT_MODE=llm` and your provider key. Without a key, extraction runs in explicitly labelled `rules-sim-v1 (offline simulation)` mode.
- Outbound delivery (`pipeline.send`) and Google Meet links (`booking.py`) are simulated and explicitly labelled `[SIMULATED]`.
