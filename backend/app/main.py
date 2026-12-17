import os
from fastapi import FastAPI
from .db import transaction
from .pipeline import process
from .schemas import Inbound

app = FastAPI(title="LeadPilot AI")
DB = os.getenv("LEADPILOT_DB", "leadpilot.db")
# Local demo only: no authentication or rate limiting yet.


@app.post("/webhooks/enquiry")
def enquiry(msg: Inbound):
    return process(msg, DB)


@app.get("/leads")
def leads():
    with transaction(DB) as con:
        return [dict(r) for r in con.execute("SELECT * FROM leads ORDER BY updated_at DESC")]
