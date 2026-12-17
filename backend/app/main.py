import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import auth, booking, history, llm, ml_model, pipeline, reviews
from .auth import LoginRequest, RegisterRequest
from .db import DatabaseWriteError, transaction
from .ml_model import MLPredictRequest
from .ratelimit import RateLimiter
from .reviews import ReviewActionRequest
from .schemas import Inbound

DB = os.getenv("LEADPILOT_DB", "leadpilot.db")


def _build_limiter() -> RateLimiter:
    return RateLimiter(
        max_requests=int(os.getenv("RATE_LIMIT_REQUESTS", "30")),
        window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
    )


rate_limiter = _build_limiter()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = os.getenv("LEADPILOT_DB", DB)
    try:
        auth.ensure_default_admin(db_path)
        pipeline.recover_pending_outbound(db_path)
    except DatabaseWriteError:
        pass
    yield


app = FastAPI(title="LeadPilot AI", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DatabaseWriteError)
async def db_write_error_handler(request: Request, exc: DatabaseWriteError):
    return JSONResponse(
        status_code=503,
        content={"detail": "database_write_failed", "logged_to_fallback": True},
    )


def _db_path() -> str:
    return os.getenv("LEADPILOT_DB", DB)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/webhooks/enquiry")
def enquiry(
    msg: Inbound,
    request: Request,
    mode: Optional[str] = Query(default=None),
    prompt_version: Optional[str] = Query(default=None),
):
    client_host = request.client.host if request.client else "local"
    allowed, retry_after = rate_limiter.allow(f"{client_host}:{msg.source}")
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    return pipeline.process(msg, _db_path(), mode=mode, prompt_version=prompt_version)


@app.get("/leads")
def list_leads(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
):
    return pipeline.list_leads(_db_path(), search=search, category=category, status=status, source=source)


@app.get("/leads/{lead_id}")
def get_lead(lead_id: int):
    detail = pipeline.get_lead_detail(lead_id, _db_path())
    if detail is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return detail


@app.get("/reviews")
def get_reviews(state: Optional[str] = Query(default=None)):
    return reviews.list_reviews(_db_path(), state_filter=state)


@app.post("/reviews/{review_id}/action")
def act_on_review(review_id: int, req: ReviewActionRequest):
    try:
        return reviews.apply_action(review_id, req, _db_path())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/errors")
def list_errors(status: Optional[str] = Query(default=None)):
    with transaction(_db_path()) as con:
        if status:
            return [dict(r) for r in con.execute("SELECT id,ref,stage,error,status,retry_count,at,resolved_at FROM errors WHERE status=? ORDER BY id DESC", (status,))]
        return [dict(r) for r in con.execute("SELECT id,ref,stage,error,status,retry_count,at,resolved_at FROM errors ORDER BY id DESC")]


@app.post("/errors/retry")
def retry_all_errors():
    return {"results": pipeline.retry_errors(_db_path())}


@app.post("/errors/{error_id}/retry")
def retry_one_error(error_id: int):
    return {"results": pipeline.retry_errors(_db_path(), error_id=error_id)}


@app.post("/jobs/recover-outbound")
def run_recover_outbound():
    return pipeline.recover_pending_outbound(_db_path())


@app.post("/jobs/expire-clarifications")
def run_expire_clarifications(timeout_hours: Optional[float] = Query(default=None)):
    return {"expired": pipeline.expire_clarifications(_db_path(), timeout_hours=timeout_hours)}


@app.get("/bookings")
def list_bookings():
    with transaction(_db_path()) as con:
        return [dict(r) for r in con.execute("SELECT * FROM bookings ORDER BY id DESC")]


@app.get("/config/slots")
def get_slots():
    cfg = booking.load_slots_config()
    with transaction(_db_path()) as con:
        avail = booking.available_slots(con, limit=len(cfg.get("slots", [])))
    return {**cfg, "available_slots": avail}


@app.get("/demo-cases")
def get_demo_cases():
    repo_root = Path(__file__).resolve().parents[2]
    demo_path = Path(os.getenv("LEADPILOT_DEMO_CASES", str(repo_root / "config" / "demo_cases.json")))
    if not demo_path.is_file():
        return []
    return json.loads(demo_path.read_text(encoding="utf-8"))


@app.get("/system/status")
def system_status():
    try:
        prov = llm.provider_from_env()
    except llm.LLMConfigError as exc:
        return {
            "mode": "misconfigured",
            "provider": None,
            "model": None,
            "prompt_version": os.getenv("LLM_PROMPT_VERSION", "v2"),
            "detail": str(exc),
        }
    if prov is None:
        return {
            "mode": "offline_simulation",
            "provider": "rules-sim",
            "model": "rules-sim-v1 (offline simulation)",
            "prompt_version": "rules-sim-v1",
        }
    return {
        "mode": "llm",
        "provider": prov.provider,
        "model": prov.model_name,
        "prompt_version": os.getenv("LLM_PROMPT_VERSION", "v2"),
    }


@app.get("/analytics")
def get_analytics():
    """Live CRM, model usage, and real evaluation file metrics (zero hardcoded data)."""
    repo_root = Path(__file__).resolve().parents[2]
    with transaction(_db_path()) as con:
        total_leads = con.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        cat_rows = con.execute("SELECT COALESCE(category, 'UNSCORED') AS k, COUNT(*) AS c FROM leads GROUP BY k").fetchall()
        status_rows = con.execute("SELECT status AS k, COUNT(*) AS c FROM leads GROUP BY k").fetchall()
        src_rows = con.execute("SELECT source AS k, COUNT(*) AS c FROM leads GROUP BY k").fetchall()
        model_rows = con.execute("SELECT COALESCE(model, 'none') AS k, COUNT(*) AS c FROM leads GROUP BY k").fetchall()
        avg_row = con.execute("SELECT AVG(score) AS avg_score, AVG(confidence) AS avg_conf FROM leads WHERE score IS NOT NULL").fetchone()
        audit_row = con.execute("SELECT COALESCE(SUM(total_tokens),0) AS tokens, AVG(latency_ms) AS avg_lat FROM audit").fetchone()
        bookings_count = con.execute("SELECT COUNT(*) FROM bookings WHERE status='confirmed'").fetchone()[0]
        open_reviews = con.execute("SELECT COUNT(*) FROM reviews WHERE state='open'").fetchone()[0]
        open_errors = con.execute("SELECT COUNT(*) FROM errors WHERE status='open'").fetchone()[0]

    category_counts = {"HOT": 0, "WARM": 0, "COLD": 0, "UNSCORED": 0}
    for r in cat_rows:
        category_counts[r["k"]] = r["c"]

    eval_runs = []
    results_dir = repo_root / "eval" / "results"
    if results_dir.is_dir():
        for fp in sorted(results_dir.glob("*_metrics.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                for pv, metrics in (data.get("results") or {}).items():
                    eval_runs.append({
                        "file": fp.name,
                        "dataset": data.get("dataset"),
                        "run_label": data.get("run_label"),
                        "prompt_version": pv,
                        "model": metrics.get("model"),
                        "score_accuracy": metrics.get("score_accuracy"),
                        "hot_recall_count": metrics.get("hot_recall_count"),
                        "hot_recall_pct": metrics.get("hot_recall_pct"),
                        "field_accuracy": metrics.get("field_accuracy"),
                        "routing_correctness": metrics.get("routing_correctness"),
                        "duplicate_correctness": metrics.get("duplicate_correctness"),
                        "cost_per_lead_usd": metrics.get("cost_per_lead_usd"),
                    })
            except (OSError, json.JSONDecodeError):
                continue

    return {
        "total_leads": total_leads,
        "category_counts": category_counts,
        "status_counts": {r["k"]: r["c"] for r in status_rows},
        "source_counts": {r["k"]: r["c"] for r in src_rows},
        "model_counts": {r["k"]: r["c"] for r in model_rows},
        "avg_score": round(float(avg_row["avg_score"]), 1) if avg_row["avg_score"] is not None else None,
        "avg_confidence": round(float(avg_row["avg_conf"]), 2) if avg_row["avg_conf"] is not None else None,
        "total_tokens": int(audit_row["tokens"] or 0),
        "avg_latency_ms": round(float(audit_row["avg_lat"]), 1) if audit_row["avg_lat"] is not None else 0.0,
        "bookings_count": bookings_count,
        "open_reviews": open_reviews,
        "open_errors": open_errors,
        "eval_runs": eval_runs,
        "ml_metrics": ml_model.get_ml_metrics(),
    }


def _extract_bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip()
    return ""


@app.post("/auth/register")
def register(req: RegisterRequest):
    try:
        return auth.register_user(req, _db_path())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/auth/login")
def login(req: LoginRequest):
    try:
        return auth.login_user(req, _db_path())
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.get("/auth/me")
def me(request: Request):
    user = auth.get_session_user(_extract_bearer(request), _db_path())
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return {"user": user}


@app.post("/auth/logout")
def logout(request: Request):
    auth.logout_user(_extract_bearer(request), _db_path())
    return {"logged_out": True}


@app.get("/ml/metrics")
def ml_metrics():
    return ml_model.get_ml_metrics()


@app.post("/ml/predict")
def ml_predict(req: MLPredictRequest):
    try:
        return ml_model.predict_lead_probability(req)
    except (FileNotFoundError, ModuleNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/history")
def database_history(
    limit: int = Query(default=100, ge=1, le=500),
    event_type: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
):
    return history.get_database_history(_db_path(), limit=limit, event_type=event_type, search=search)
