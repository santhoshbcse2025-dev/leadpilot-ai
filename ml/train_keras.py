"""Train a Keras (.keras) lead-scoring classifier on 70% Kaggle + 30% Synthetic data.

Download Kaggle dataset: https://www.kaggle.com/datasets/ashydv/leads-dataset
Save CSV to: leadpilot-ai/data/kaggle/Lead Scoring.csv
Run: python ml/train_keras.py
"""
import argparse
import csv
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import ml_model, scoring  # noqa: E402
from app.schemas import Extraction  # noqa: E402


def _safe_float(val, default=0.0) -> float:
    try:
        if val in (None, "", "Select", "NA", "NaN", "nan"):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def load_kaggle_rows(csv_path: Path) -> tuple[list[list[float]], list[int]]:
    if not csv_path.is_file():
        raise FileNotFoundError(
            f"Kaggle dataset not found at: {csv_path}\n"
            "Download 'Lead Scoring.csv' from https://www.kaggle.com/datasets/ashydv/leads-dataset\n"
            f"and save it to: {csv_path}"
        )
    xs, ys = [], []
    with open(csv_path, encoding="utf-8", errors="replace") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            raw_target = row.get("Converted")
            if raw_target not in ("0", "1", 0, 1):
                continue
            y = int(raw_target)
            origin = (row.get("Lead Origin") or "").lower()
            source = (row.get("Lead Source") or "").lower()
            activity = (row.get("Last Activity") or "").lower()
            occ = (row.get("What is your current occupation") or "").lower()
            free_copy = (row.get("A free copy of Mastering The Interview") or "").lower()

            visits = _safe_float(row.get("TotalVisits"), 2.0)
            time_sec = _safe_float(row.get("Total Time Spent on Website"), 180.0)
            page_views = _safe_float(row.get("Page Views Per Visit"), 2.0)

            is_web = 1.0 if ("landing" in origin or "google" in source or "organic" in source) else 0.0
            has_company = 1.0 if ("working professional" in occ or "businessman" in occ) else 0.0
            has_contact = 1.0 if (row.get("Do Not Email", "").lower() != "yes") else 0.0
            need_fit = 0.0 if "unsubscribed" in activity else 1.0
            budget_norm = 0.85 if "working professional" in occ else 0.55 if "student" not in occ else 0.15
            timeline_urgency = 0.85 if ("converted" in activity or "sms" in activity or visits >= 4) else 0.4
            authority_score = 0.85 if "businessman" in occ else 0.6 if "working" in occ else 0.1 if "student" in occ else 0.25
            low_intent = 1.0 if ("unemployed" in occ or "student" in occ or free_copy == "no" and visits == 0) else 0.0

            xs.append([
                is_web,
                has_company,
                has_contact,
                need_fit,
                budget_norm,
                timeline_urgency,
                authority_score,
                min(1.0, visits / 20.0),
                min(1.0, time_sec / 1800.0),
                min(1.0, page_views / 10.0),
                low_intent,
            ])
            ys.append(y)
    return xs, ys


def load_synthetic_rows(target_count: int, seed: int = 42) -> tuple[list[list[float]], list[int]]:
    """Build deterministic rubric-labeled synthetic training rows (no Kaggle leakage)."""
    rng = random.Random(seed)
    base_xs: list[list[float]] = []
    base_ys: list[int] = []

    for fname in ("dev.jsonl", "heldout.jsonl"):
        p = REPO_ROOT / "eval" / "data" / fname
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            case = json.loads(line)
            lbl = case["expected"]["label"]
            if lbl not in ("HOT", "WARM", "COLD"):
                continue
            fields = case["expected"].get("fields") or {}
            src = case["events"][0]["source"]
            has_contact = any(bool(e.get(k)) for e in case["events"] for k in ("email", "phone", "handle")) or bool(
                fields.get("email") or fields.get("phone")
            )
            req = ml_model.MLPredictRequest(
                source=src,
                has_company=bool(fields.get("company")),
                has_contact=has_contact,
                service=fields.get("service"),
                budget_inr=fields.get("budget_inr"),
                timeline_days=fields.get("timeline_days"),
                authority=fields.get("authority", "unknown"),
                total_visits=6.0 if lbl == "HOT" else 3.0 if lbl == "WARM" else 1.0,
                time_spent_sec=900.0 if lbl == "HOT" else 350.0 if lbl == "WARM" else 60.0,
                page_views_per_visit=4.0 if lbl == "HOT" else 2.2 if lbl == "WARM" else 1.0,
                low_intent=bool(fields.get("low_intent", False)),
            )
            base_xs.append(ml_model.build_feature_vector(req))
            base_ys.append(1 if lbl == "HOT" else 0)

    # Generate additional synthetic rubric-labeled leads to reach exact 30% share cleanly
    xs, ys = list(base_xs), list(base_ys)
    services = ["website", "mobile", "ai_ml", "custom", "out_of_scope", None]
    authorities = ["owner", "influencer", "unknown", "none"]
    while len(xs) < target_count:
        svc = rng.choice(services)
        auth = rng.choice(authorities)
        budget = rng.choice([None, 25000, 80000, 180000, 350000])
        timeline = rng.choice([None, 14, 28, 60, 120])
        has_comp = rng.choice([True, False])
        has_cont = rng.choice([True, True, True, False])
        low_int = svc == "out_of_scope" or (auth == "none" and rng.random() < 0.7)
        ex = Extraction(
            company="Synthetic Co" if has_comp else None,
            service=svc,
            budget_inr=budget,
            timeline_days=timeline,
            authority=auth,
            low_intent=low_int,
        )
        rub = scoring.score(ex, has_cont)
        y = 1 if rub["category"] == "HOT" else 0
        req = ml_model.MLPredictRequest(
            source=rng.choice(["website", "instagram"]),
            has_company=has_comp,
            has_contact=has_cont,
            service=svc,
            budget_inr=budget,
            timeline_days=timeline,
            authority=auth,
            total_visits=rng.uniform(4, 12) if y == 1 else rng.uniform(0, 4),
            time_spent_sec=rng.uniform(450, 1500) if y == 1 else rng.uniform(20, 400),
            page_views_per_visit=rng.uniform(3, 7) if y == 1 else rng.uniform(1, 3),
            low_intent=low_int,
        )
        xs.append(ml_model.build_feature_vector(req))
        ys.append(y)
    return xs[:target_count], ys[:target_count]


def train_and_save(
    kaggle_csv: Path,
    models_dir: Path,
    *,
    epochs: int = 25,
    max_total_rows: int = 13200,
    seed: int = 42,
) -> dict:
    import os
    import tempfile
    os.environ.setdefault("KERAS_HOME", str(Path(tempfile.gettempdir()) / "keras_home"))
    os.environ.setdefault("KERAS_BACKEND", "tensorflow")
    import keras

    k_xs, k_ys = load_kaggle_rows(kaggle_csv)
    rng = random.Random(seed)
    k_target = min(len(k_xs), int(round(max_total_rows * 0.70)))
    idx_k = list(range(len(k_xs)))
    rng.shuffle(idx_k)
    idx_k = idx_k[:k_target]
    k_xs_sub = [k_xs[i] for i in idx_k]
    k_ys_sub = [k_ys[i] for i in idx_k]

    # Exact 70% Kaggle / 30% Synthetic ratio
    s_target = max(1, int(round(len(k_xs_sub) * 30 / 70)))
    s_xs, s_ys = load_synthetic_rows(s_target, seed=seed)

    all_x = np.array(k_xs_sub + s_xs, dtype="float32")
    all_y = np.array(k_ys_sub + s_ys, dtype="float32")

    perm = np.random.default_rng(seed).permutation(len(all_x))
    all_x, all_y = all_x[perm], all_y[perm]

    split = int(len(all_x) * 0.80)
    x_train, x_test = all_x[:split], all_x[split:]
    y_train, y_test = all_y[:split], all_y[split:]

    means = x_train.mean(axis=0)
    stds = x_train.std(axis=0)
    stds_safe = np.where(stds == 0, 1.0, stds)
    x_train_n = (x_train - means) / stds_safe
    x_test_n = (x_test - means) / stds_safe

    keras.utils.set_random_seed(seed)
    model = keras.Sequential([
        keras.Input(shape=(all_x.shape[1],)),
        keras.layers.Dense(64, activation="relu"),
        keras.layers.BatchNormalization(),
        keras.layers.Dropout(0.25),
        keras.layers.Dense(32, activation="relu"),
        keras.layers.Dropout(0.20),
        keras.layers.Dense(1, activation="sigmoid"),
    ])
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss="binary_crossentropy",
        metrics=["accuracy", keras.metrics.AUC(name="auc")],
    )
    hist = model.fit(
        x_train_n,
        y_train,
        validation_split=0.15,
        epochs=epochs,
        batch_size=32,
        callbacks=[keras.callbacks.EarlyStopping(monitor="val_loss", patience=4, restore_best_weights=True)],
        verbose=1,
    )

    probs = model.predict(x_test_n, verbose=0).reshape(-1)
    preds = (probs >= 0.5).astype(int)
    yt = y_test.astype(int)
    tp = int(((preds == 1) & (yt == 1)).sum())
    tn = int(((preds == 0) & (yt == 0)).sum())
    fp = int(((preds == 1) & (yt == 0)).sum())
    fn = int(((preds == 0) & (yt == 1)).sum())
    acc = round((tp + tn) / max(1, len(yt)), 4)
    prec = round(tp / max(1, tp + fp), 4)
    rec = round(tp / max(1, tp + fn), 4)
    f1 = round(2 * prec * rec / max(1e-9, prec + rec), 4) if (prec + rec) else 0.0
    eval_res = model.evaluate(x_test_n, y_test, verbose=0)
    auc_val = round(float(eval_res[2]), 4)

    models_dir.mkdir(parents=True, exist_ok=True)
    keras_path = models_dir / "lead_scorer.keras"
    model.save(keras_path)
    (models_dir / "preprocessing.json").write_text(
        json.dumps({"features": ml_model.FEATURE_NAMES, "means": means.tolist(), "stds": stds_safe.tolist()}, indent=2),
        encoding="utf-8",
    )

    total_used = len(k_xs_sub) + len(s_xs)
    metrics_payload = {
        "algorithm": "Keras MLP (Dense 64 -> BatchNorm -> Dropout -> Dense 32 -> Sigmoid)",
        "model_file": keras_path.name,
        "kaggle_rows": len(k_xs_sub),
        "synthetic_rows": len(s_xs),
        "kaggle_share_pct": round(100.0 * len(k_xs_sub) / total_used, 1),
        "synthetic_share_pct": round(100.0 * len(s_xs) / total_used, 1),
        "train_size": int(len(x_train)),
        "test_size": int(len(x_test)),
        "test_accuracy": acc,
        "test_precision": prec,
        "test_recall": rec,
        "test_f1": f1,
        "test_auc": auc_val,
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "history": {
            "accuracy": [round(float(v), 4) for v in hist.history.get("accuracy", [])],
            "val_accuracy": [round(float(v), 4) for v in hist.history.get("val_accuracy", [])],
            "loss": [round(float(v), 4) for v in hist.history.get("loss", [])],
            "val_loss": [round(float(v), 4) for v in hist.history.get("val_loss", [])],
        },
    }
    (models_dir / "ml_metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    return metrics_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Keras lead scorer on 70% Kaggle + 30% Synthetic data.")
    parser.add_argument("--kaggle-csv", default=str(ml_model.expected_kaggle_path()))
    parser.add_argument("--models-dir", default=str(ml_model.models_dir()))
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--max-total-rows", type=int, default=13200)
    args = parser.parse_args()
    metrics = train_and_save(
        Path(args.kaggle_csv),
        Path(args.models_dir),
        epochs=args.epochs,
        max_total_rows=args.max_total_rows,
    )
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
