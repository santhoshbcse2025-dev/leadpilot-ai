"""Keras (.keras) model loader, shared feature mapper, and metrics reader."""
import json
import math
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

FEATURE_NAMES = [
    "is_website",
    "has_company",
    "has_contact",
    "need_fit",
    "budget_norm",
    "timeline_urgency",
    "authority_score",
    "visits_norm",
    "time_spent_norm",
    "page_views_norm",
    "low_intent",
]

_MODEL_CACHE: dict = {"path": None, "mtime": None, "model": None, "prep": None}


class MLPredictRequest(BaseModel):
    source: str = "website"
    has_company: bool = True
    has_contact: bool = True
    service: Optional[str] = "website"
    budget_inr: Optional[int] = Field(default=None, ge=0)
    timeline_days: Optional[int] = Field(default=None, ge=0)
    authority: str = "unknown"
    total_visits: float = Field(default=3.0, ge=0)
    time_spent_sec: float = Field(default=300.0, ge=0)
    page_views_per_visit: float = Field(default=2.5, ge=0)
    low_intent: bool = False


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def models_dir() -> Path:
    return Path(os.getenv("LEADPILOT_MODELS_DIR", str(_repo_root() / "models")))


def expected_kaggle_path() -> Path:
    return Path(os.getenv("LEADPILOT_KAGGLE_CSV", str(_repo_root() / "data" / "kaggle" / "Lead Scoring.csv")))


def build_feature_vector(req: MLPredictRequest) -> list[float]:
    is_website = 1.0 if req.source.lower() in ("website", "landing page submission", "web") else 0.0
    has_company = 1.0 if req.has_company else 0.0
    has_contact = 1.0 if req.has_contact else 0.0
    need_fit = 0.0 if req.service in (None, "out_of_scope") else 1.0
    budget_norm = min(1.0, math.log1p(req.budget_inr or 0) / math.log1p(500_000)) if req.budget_inr else 0.0
    if req.timeline_days is None:
        timeline_urgency = 0.25
    elif req.timeline_days <= 31:
        timeline_urgency = 1.0
    elif req.timeline_days <= 92:
        timeline_urgency = 0.6
    else:
        timeline_urgency = 0.2
    auth_map = {"owner": 1.0, "influencer": 0.7, "unknown": 0.25, "none": 0.0}
    authority_score = auth_map.get(req.authority, 0.25)
    visits_norm = min(1.0, float(req.total_visits) / 20.0)
    time_spent_norm = min(1.0, float(req.time_spent_sec) / 1800.0)
    page_views_norm = min(1.0, float(req.page_views_per_visit) / 10.0)
    low_intent = 1.0 if req.low_intent else 0.0
    return [
        is_website,
        has_company,
        has_contact,
        need_fit,
        budget_norm,
        timeline_urgency,
        authority_score,
        visits_norm,
        time_spent_norm,
        page_views_norm,
        low_intent,
    ]


def get_ml_metrics() -> dict:
    mdir = models_dir()
    metrics_path = mdir / "ml_metrics.json"
    keras_path = mdir / "lead_scorer.keras"
    kaggle_csv = expected_kaggle_path()
    if not metrics_path.is_file() or not keras_path.is_file():
        return {
            "trained": False,
            "model_file": str(keras_path),
            "kaggle_csv_present": kaggle_csv.is_file(),
            "expected_kaggle_path": str(kaggle_csv),
            "kaggle_dataset_url": "https://www.kaggle.com/datasets/ashydv/leads-dataset",
            "expected_mix": "70% Kaggle + 30% Synthetic",
        }
    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    data["trained"] = True
    data["model_file"] = keras_path.name
    return data


def predict_lead_probability(req: MLPredictRequest) -> dict:
    mdir = models_dir()
    keras_path = mdir / "lead_scorer.keras"
    prep_path = mdir / "preprocessing.json"
    if not keras_path.is_file() or not prep_path.is_file():
        raise FileNotFoundError(
            f"Trained Keras model not found at {keras_path}. Download Lead Scoring.csv and run ml/train_keras.py."
        )
    mtime = keras_path.stat().st_mtime
    if _MODEL_CACHE["path"] != str(keras_path) or _MODEL_CACHE["mtime"] != mtime:
        import tempfile
        os.environ.setdefault("KERAS_HOME", str(Path(tempfile.gettempdir()) / "keras_home"))
        os.environ.setdefault("KERAS_BACKEND", "tensorflow")
        import keras
        _MODEL_CACHE["model"] = keras.models.load_model(keras_path)
        _MODEL_CACHE["prep"] = json.loads(prep_path.read_text(encoding="utf-8"))
        _MODEL_CACHE["path"] = str(keras_path)
        _MODEL_CACHE["mtime"] = mtime

    import numpy as np
    vec = np.array([build_feature_vector(req)], dtype="float32")
    means = np.array(_MODEL_CACHE["prep"]["means"], dtype="float32")
    stds = np.array(_MODEL_CACHE["prep"]["stds"], dtype="float32")
    normed = (vec - means) / np.where(stds == 0, 1.0, stds)
    prob = float(_MODEL_CACHE["model"].predict(normed, verbose=0)[0][0])
    label = "HOT" if prob >= 0.70 else "WARM" if prob >= 0.40 else "COLD"
    return {
        "conversion_probability": round(prob, 4),
        "predicted_score_0_100": int(round(prob * 100)),
        "predicted_category": label,
        "model_file": keras_path.name,
    }
