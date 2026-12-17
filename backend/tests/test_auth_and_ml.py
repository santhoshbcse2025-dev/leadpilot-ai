import csv
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import auth, main, ml_model

ML_DIR = Path(__file__).resolve().parents[2] / "ml"
if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))

import train_keras  # noqa: E402


def test_sqlite_auth_register_login_me_logout(tmp_path, monkeypatch):
    db_path = str(tmp_path / "auth.db")
    monkeypatch.setenv("LEADPILOT_DB", db_path)

    # Default admin account works cleanly via SQLite
    admin = main.login(auth.LoginRequest(email="admin@technova.local", password="LeadPilot@2026"))
    assert admin["user"]["role"] == "admin" and admin["token"]

    # Register new reviewer
    reg = main.register(auth.RegisterRequest(email="maya@technova.local", name="Maya", password="Secret123"))
    assert reg["user"]["email"] == "maya@technova.local"

    # Duplicate email rejected
    with pytest.raises(HTTPException) as dup:
        main.register(auth.RegisterRequest(email="maya@technova.local", name="Maya", password="Secret123"))
    assert dup.value.status_code == 409

    # Wrong password rejected
    with pytest.raises(HTTPException) as bad:
        main.login(auth.LoginRequest(email="maya@technova.local", password="wrong"))
    assert bad.value.status_code == 401

    # Session check & logout
    req_ok = SimpleNamespace(headers={"authorization": f"Bearer {reg['token']}"})
    assert main.me(req_ok)["user"]["name"] == "Maya"
    main.logout(req_ok)
    with pytest.raises(HTTPException) as gone:
        main.me(req_ok)
    assert gone.value.status_code == 401


def test_ml_trainer_fails_without_kaggle_and_trains_70_30_on_fixture(tmp_path, monkeypatch):
    missing_csv = tmp_path / "Lead Scoring.csv"
    with pytest.raises(FileNotFoundError, match="Lead Scoring.csv"):
        train_keras.load_kaggle_rows(missing_csv)

    # Create a tiny valid CSV fixture to verify 70/30 split, .keras save & prediction
    with open(missing_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "Lead Origin",
                "Lead Source",
                "TotalVisits",
                "Total Time Spent on Website",
                "Page Views Per Visit",
                "Last Activity",
                "What is your current occupation",
                "Do Not Email",
                "Converted",
            ],
        )
        w.writeheader()
        for i in range(70):
            converted = 1 if i % 2 == 0 else 0
            w.writerow({
                "Lead Origin": "Landing Page Submission" if converted else "API",
                "Lead Source": "Google" if converted else "Direct Traffic",
                "TotalVisits": "6" if converted else "1",
                "Total Time Spent on Website": "900" if converted else "45",
                "Page Views Per Visit": "4" if converted else "1",
                "Last Activity": "SMS Sent" if converted else "Unsubscribed",
                "What is your current occupation": "Working Professional" if converted else "Student",
                "Do Not Email": "No",
                "Converted": str(converted),
            })

    monkeypatch.setenv("KERAS_HOME", str(tmp_path / "keras_home"))
    models_out = tmp_path / "models"
    metrics = train_keras.train_and_save(missing_csv, models_out, epochs=2, max_total_rows=100, seed=42)
    assert (models_out / "lead_scorer.keras").is_file()
    assert (models_out / "ml_metrics.json").is_file()
    assert metrics["kaggle_rows"] == 70 and metrics["synthetic_rows"] == 30
    assert metrics["kaggle_share_pct"] == 70.0 and metrics["synthetic_share_pct"] == 30.0

    monkeypatch.setenv("LEADPILOT_MODELS_DIR", str(models_out))
    loaded = ml_model.get_ml_metrics()
    assert loaded["trained"] is True and loaded["model_file"] == "lead_scorer.keras"

    pred = ml_model.predict_lead_probability(
        ml_model.MLPredictRequest(service="mobile", budget_inr=300000, timeline_days=21, authority="owner")
    )
    assert 0.0 <= pred["conversion_probability"] <= 1.0
    assert pred["predicted_category"] in ("HOT", "WARM", "COLD")
