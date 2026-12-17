"""Generate 7 high-resolution charts & architecture PNGs from real ML metrics and live SQLite telemetry."""
import csv
import json
import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

REPO_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = REPO_ROOT / "models"
KAGGLE_CSV = REPO_ROOT / "data" / "kaggle" / "Lead Scoring.csv"
CHARTS_DIR = REPO_ROOT / "frontend" / "public" / "charts"
DEFAULT_DB = REPO_ROOT / "backend" / "leadpilot.db"

plt.rcParams["font.family"] = "serif"
plt.rcParams["font.serif"] = ["Times New Roman", "DejaVu Serif"]
plt.rcParams["axes.edgecolor"] = "#cbd5e1"
plt.rcParams["axes.linewidth"] = 0.8


def _style_ax(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94a3b8")
    ax.set_axisbelow(True)


def fig_01_accuracy_loss(metrics: dict, out_dir: Path) -> Path:
    hist = metrics["history"]
    epochs = list(range(1, len(hist["accuracy"]) + 1))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8), dpi=220)
    fig.patch.set_facecolor("white")

    ax1.plot(epochs, [v * 100 for v in hist["accuracy"]], marker="o", linewidth=2.2, color="#6d28d9", label="Train Accuracy (%)")
    ax1.plot(epochs, [v * 100 for v in hist["val_accuracy"]], marker="s", linewidth=2.2, color="#059669", label="Validation Accuracy (%)")
    ax1.set_title("Keras MLP Epoch Accuracy Curve", fontsize=12, fontweight="bold", pad=10)
    ax1.set_xlabel("Training Epoch", fontsize=10, fontweight="bold")
    ax1.set_ylabel("Accuracy (%)", fontsize=10, fontweight="bold")
    ax1.set_ylim(75, 90)
    ax1.legend(loc="lower right", frameon=True, fontsize=9)
    _style_ax(ax1)

    ax2.plot(epochs, hist["loss"], marker="o", linewidth=2.2, color="#d97706", label="Train Loss (BCE)")
    ax2.plot(epochs, hist["val_loss"], marker="s", linewidth=2.2, color="#0284c7", label="Validation Loss (BCE)")
    ax2.set_title("Binary Cross-Entropy Loss Curve", fontsize=12, fontweight="bold", pad=10)
    ax2.set_xlabel("Training Epoch", fontsize=10, fontweight="bold")
    ax2.set_ylabel("Loss", fontsize=10, fontweight="bold")
    ax2.legend(loc="upper right", frameon=True, fontsize=9)
    _style_ax(ax2)

    fig.suptitle(
        f"Figure 1: Keras Model Learning Curves (70% Kaggle + 30% Synthetic, n={metrics['kaggle_rows'] + metrics['synthetic_rows']:,})",
        fontsize=13,
        fontweight="bold",
        y=0.99,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    out = out_dir / "01_accuracy_loss_epochs.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_02_metrics_bar(metrics: dict, out_dir: Path) -> Path:
    names = ["Test Accuracy", "ROC-AUC", "Precision", "Recall", "F1-Score"]
    vals = [
        metrics["test_accuracy"] * 100,
        metrics["test_auc"] * 100,
        metrics["test_precision"] * 100,
        metrics["test_recall"] * 100,
        metrics["test_f1"] * 100,
    ]
    colors = ["#059669", "#6d28d9", "#0284c7", "#d97706", "#4f46e5"]

    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=220)
    fig.patch.set_facecolor("white")
    bars = ax.bar(names, vals, color=colors, width=0.55, edgecolor="#1e293b", linewidth=0.7)
    ax.set_ylim(0, 105)
    ax.set_ylabel("Score (%)", fontsize=10.5, fontweight="bold")
    ax.set_title(
        f"Figure 2: Held-Out ML Test Set Evaluation Metrics (n={metrics['test_size']:,} Test Rows)",
        fontsize=12.5,
        fontweight="bold",
        pad=14,
    )
    _style_ax(ax)

    for bar, v in zip(bars, vals):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            v + 1.8,
            f"{v:.2f}%",
            ha="center",
            va="bottom",
            fontsize=10.5,
            fontweight="bold",
            color="#0f172a",
        )

    ax.text(
        0.5,
        -0.14,
        f"Algorithm: {metrics['algorithm']}  |  Mix: {metrics['kaggle_rows']:,} Kaggle (70%) + {metrics['synthetic_rows']:,} Synthetic (30%)",
        transform=ax.transAxes,
        ha="center",
        fontsize=9,
        color="#475569",
    )
    plt.tight_layout()
    out = out_dir / "02_model_metrics_bar_chart.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_03_confusion_matrix(metrics: dict, out_dir: Path) -> Path:
    cm = metrics["confusion_matrix"]
    grid = [[cm["tn"], cm["fp"]], [cm["fn"], cm["tp"]]]
    row_totals = [cm["tn"] + cm["fp"], cm["fn"] + cm["tp"]]
    labels = [["True Negative (TN)", "False Positive (FP)"], ["False Negative (FN)", "True Positive (TP)"]]

    fig, ax = plt.subplots(figsize=(7.6, 5.8), dpi=220)
    fig.patch.set_facecolor("white")
    im = ax.imshow(grid, cmap="PuBu", aspect="auto")

    ax.set_xticks([0, 1])
    ax.set_yticks([0, 1])
    ax.set_xticklabels(["Predicted: Not Converted (0)", "Predicted: Converted (1)"], fontsize=10, fontweight="bold")
    ax.set_yticklabels(["Actual: Not Converted (0)", "Actual: Converted (1)"], fontsize=10, fontweight="bold")
    ax.set_title(
        f"Figure 3: Confusion Matrix Heatmap (Test Split n={metrics['test_size']:,})",
        fontsize=12.5,
        fontweight="bold",
        pad=14,
    )

    max_v = max(cm.values())
    for i in range(2):
        for j in range(2):
            v = grid[i][j]
            pct = 100.0 * v / max(1, row_totals[i])
            txt_color = "white" if v > max_v * 0.55 else "#0f172a"
            ax.text(
                j,
                i,
                f"{labels[i][j]}\n{v:,}\n({pct:.1f}% of class)",
                ha="center",
                va="center",
                color=txt_color,
                fontsize=11,
                fontweight="bold",
            )

    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Sample Count", fontsize=9.5, fontweight="bold")
    plt.tight_layout()
    out = out_dir / "03_confusion_matrix_heatmap.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_04_dataset_mix(metrics: dict, out_dir: Path) -> Path:
    k_pos, k_neg = 0, 0
    if KAGGLE_CSV.is_file():
        with open(KAGGLE_CSV, encoding="utf-8", errors="replace") as fh:
            for row in csv.DictReader(fh):
                val = row.get("Converted")
                if val == "1":
                    k_pos += 1
                elif val == "0":
                    k_neg += 1

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.9), dpi=220)
    fig.patch.set_facecolor("white")

    sizes = [metrics["kaggle_rows"], metrics["synthetic_rows"]]
    pie_labels = [
        f"Kaggle Dataset\n{metrics['kaggle_rows']:,} rows (70.0%)",
        f"Synthetic Rubric Leads\n{metrics['synthetic_rows']:,} rows (30.0%)",
    ]
    wedges, texts = ax1.pie(
        sizes,
        labels=pie_labels,
        colors=["#6d28d9", "#10b981"],
        startangle=90,
        wedgeprops={"width": 0.48, "edgecolor": "white", "linewidth": 2},
        textprops={"fontsize": 9.5, "fontweight": "bold"},
    )
    ax1.set_title("70% Kaggle / 30% Synthetic Training Corpus", fontsize=11.5, fontweight="bold", pad=10)

    bars_x = ["Kaggle\nNot Conv (0)", "Kaggle\nConverted (1)", "ML Train\nSplit (80%)", "ML Test\nSplit (20%)"]
    bars_y = [k_neg, k_pos, metrics["train_size"], metrics["test_size"]]
    bars_c = ["#64748b", "#059669", "#4f46e5", "#0284c7"]
    bars = ax2.bar(bars_x, bars_y, color=bars_c, width=0.55, edgecolor="#1e293b", linewidth=0.7)
    ax2.set_ylabel("Row Count", fontsize=10, fontweight="bold")
    ax2.set_title("Kaggle Class Balance & Train/Test Partition", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_ylim(0, max(bars_y) * 1.18 if bars_y else 100)
    _style_ax(ax2)
    for b, v in zip(bars, bars_y):
        ax2.text(b.get_x() + b.get_width() / 2, v + 180, f"{v:,}", ha="center", fontsize=9.5, fontweight="bold")

    fig.suptitle(
        f"Figure 4: Hybrid Corpus Composition (Total Training Corpus = {metrics['kaggle_rows'] + metrics['synthetic_rows']:,} Leads)",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    out = out_dir / "04_dataset_mix_and_split.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_05_rubric_weights(out_dir: Path) -> Path:
    signals = [
        "Need Fit (Website/AI/Mobile/Custom)",
        "Budget Tier (>= Rs 1.5L / 50k / <50k)",
        "Timeline Urgency (<= 31d / <= 92d)",
        "Decision Authority (Owner / Influencer)",
        "Reachability (Contact + Company)",
        "Clarification Timeout Penalty",
    ]
    points = [25, 25, 20, 20, 10, -15]
    colors = ["#059669", "#10b981", "#6d28d9", "#4f46e5", "#0284c7", "#dc2626"]

    fig, ax = plt.subplots(figsize=(10.2, 5.1), dpi=220)
    fig.patch.set_facecolor("white")
    y_pos = list(range(len(signals)))[::-1]
    bars = ax.barh(y_pos, points, color=colors, height=0.58, edgecolor="#1e293b", linewidth=0.7)
    ax.axvline(0, color="#0f172a", linewidth=1.0)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(signals, fontsize=9.5, fontweight="bold")
    ax.set_xlim(-25, 34)
    ax.set_xlabel("Points Contributed to 0–100 Deterministic Score", fontsize=10, fontweight="bold")
    ax.set_title(
        "Figure 5: Deterministic Qualification Rubric Weights (backend/app/scoring.py)",
        fontsize=12.5,
        fontweight="bold",
        pad=12,
    )
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", linestyle="--", alpha=0.35, color="#94a3b8")

    for bar, pts in zip(bars, points):
        offset = 0.8 if pts >= 0 else -0.8
        ha = "left" if pts >= 0 else "right"
        ax.text(
            pts + offset,
            bar.get_y() + bar.get_height() / 2,
            f"{pts:+d} pts",
            va="center",
            ha=ha,
            fontsize=9.5,
            fontweight="bold",
            color="#0f172a",
        )

    ax.text(
        0.5,
        -0.16,
        "Cutoffs: HOT >= 75 (with complete facts)  |  WARM 45–74  |  COLD < 45 or Out-of-Scope / Low-Intent",
        transform=ax.transAxes,
        ha="center",
        fontsize=9.5,
        fontweight="bold",
        color="#334155",
    )
    plt.tight_layout()
    out = out_dir / "05_rubric_weights_and_thresholds.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_06_architecture(out_dir: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11.5, 6.2), dpi=220)
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 60)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc, ec):
        patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6", facecolor=fc, edgecolor=ec, linewidth=1.4)
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h - 2.3, title, ha="center", va="top", fontsize=9.8, fontweight="bold", color="#0f172a")
        ax.text(x + w / 2, y + h / 2 - 1.2, body, ha="center", va="center", fontsize=8.3, color="#1e293b")

    def arrow(x1, y1, x2, y2):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", lw=1.6, color="#475569"))

    ax.text(
        50,
        58,
        "Figure 6: LeadPilot AI End-to-End Architecture & 12-Table SQLite Schema",
        ha="center",
        va="center",
        fontsize=13,
        fontweight="bold",
        color="#0f172a",
    )

    box(3, 40, 20, 13, "1. Next.js 14 Dashboard", "Lead Simulator (/)\nLeads CRM (/leads)\nHuman Review (/reviews)\nHistory & DB (/history)\nSQLite Auth Gate", "#eef2ff", "#6366f1")
    box(28, 40, 20, 13, "2. FastAPI Gateway", "Rate Limiter (30/60s)\nToken Bearer Auth\nWebhook Idempotency\nREST Endpoints\nJSON + SSE/Audit API", "#f5f3ff", "#7c3aed")
    box(53, 40, 20, 13, "3. Extraction & Guardrails", "PII Masking & Injection\nStripper (Surgical)\nPrompt v1 / v2 LLM\nPydantic Validation\n+1 Repair Attempt", "#ecfeff", "#0891b2")
    box(77, 40, 20, 13, "4. Scoring & ML Scorer", "Deterministic Rubric\n(scoring.py 0–100)\nHOT / WARM / COLD\nKeras MLP (.keras)\n70% Kaggle / 30% Synth", "#ecfdf5", "#059669")

    arrow(23.6, 46.5, 27.4, 46.5)
    arrow(48.6, 46.5, 52.4, 46.5)
    arrow(73.6, 46.5, 76.4, 46.5)

    box(5, 20, 28, 12, "5A. Booking & Clarification Agent", "HOT -> Slot Confirmation (3 slots)\nSimulated Meet Link Booking\nWARM -> Max 2 Clarifying Questions\nTimeout Penalty (-15 pts)", "#f0fdf4", "#16a34a")
    box(36, 20, 28, 12, "5B. HITL & Error Recovery", "Complaints / Malformed -> Human Review\nActions: accept, reject, edit, escalate\nDead-Letter Fallback JSONL\nTransient Error Retry Queue", "#fffbeb", "#d97706")
    box(67, 20, 30, 12, "5C. Persistence Layer (SQLite)", "Transactional BEGIN IMMEDIATE\nMask-on-Write Compliance\nActivity & Score History Log\nPBKDF2-HMAC-SHA256 Auth", "#f8fafc", "#475569")

    arrow(87, 39.4, 19, 32.6)
    arrow(63, 39.4, 50, 32.6)
    arrow(50, 19.4, 82, 14.5)
    arrow(19, 19.4, 82, 14.5)
    arrow(82, 19.4, 82, 14.5)

    box(
        3,
        2.5,
        94,
        11.5,
        "6. Complete 12-Table SQLite Relational Database (backend/leadpilot.db)",
        "Core CRM: leads | identities | events | outbound      Tracking: activities | score_history | audit | bookings\nSafety & Access: reviews | errors | users | sessions   (WAL / BEGIN IMMEDIATE retries; foreign-key linked via lead_id & user_id)",
        "#f1f5f9",
        "#334155",
    )

    plt.tight_layout()
    out = out_dir / "06_system_architecture_and_db_schema.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def fig_07_live_sqlite_telemetry(db_path: Path, out_dir: Path) -> Path:
    tables = [
        "leads",
        "events",
        "identities",
        "outbound",
        "reviews",
        "activities",
        "score_history",
        "bookings",
        "errors",
        "audit",
        "users",
        "sessions",
    ]
    counts = {}
    cats = {"HOT": 0, "WARM": 0, "COLD": 0}
    if db_path.is_file():
        con = sqlite3.connect(str(db_path))
        for t in tables:
            try:
                counts[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                counts[t] = 0
        try:
            for k, c in con.execute("SELECT COALESCE(category,'COLD'), COUNT(*) FROM leads GROUP BY COALESCE(category,'COLD')"):
                cats[k] = c
        except sqlite3.Error:
            pass
        con.close()
    else:
        for t in tables:
            counts[t] = 0

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.6, 5.0), dpi=220, gridspec_kw={"width_ratios": [1.55, 1.0]})
    fig.patch.set_facecolor("white")

    t_labels = list(counts.keys())
    t_vals = [counts[t] for t in t_labels]
    bars = ax1.bar(t_labels, t_vals, color="#4f46e5", edgecolor="#1e293b", linewidth=0.6)
    ax1.set_title("SQLite Table Record Counts (Live DB Snapshot)", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_ylabel("Row Count", fontsize=10, fontweight="bold")
    ax1.tick_params(axis="x", rotation=38, labelsize=8.5)
    ax1.set_ylim(0, max(5, max(t_vals) * 1.2))
    _style_ax(ax1)
    for b, v in zip(bars, t_vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.15, str(v), ha="center", fontsize=8.5, fontweight="bold")

    non_zero = [(k, v) for k, v in cats.items() if v > 0]
    if non_zero:
        c_map = {"HOT": "#10b981", "WARM": "#f59e0b", "COLD": "#64748b"}
        ax2.pie(
            [v for _, v in non_zero],
            labels=[f"{k}\n({v})" for k, v in non_zero],
            colors=[c_map.get(k, "#94a3b8") for k, _ in non_zero],
            autopct="%1.1f%%",
            startangle=90,
            wedgeprops={"edgecolor": "white", "linewidth": 2},
            textprops={"fontsize": 9.5, "fontweight": "bold"},
        )
    else:
        ax2.text(0.5, 0.5, "No Leads Yet", ha="center", va="center", fontsize=11, fontweight="bold")
        ax2.axis("off")
    ax2.set_title(f"Live SQLite Lead Categories (n={sum(cats.values())})", fontsize=11.5, fontweight="bold", pad=10)

    fig.suptitle(
        "Figure 7: Live Backend SQLite Database State & Lead Classification Mix",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    out = out_dir / "07_live_sqlite_backend_telemetry.png"
    fig.savefig(out, dpi=220)
    plt.close(fig)
    return out


def generate_all(db_path: Path = DEFAULT_DB) -> list[str]:
    metrics = json.loads((MODELS_DIR / "ml_metrics.json").read_text(encoding="utf-8"))
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    generated = [
        fig_01_accuracy_loss(metrics, CHARTS_DIR),
        fig_02_metrics_bar(metrics, CHARTS_DIR),
        fig_03_confusion_matrix(metrics, CHARTS_DIR),
        fig_04_dataset_mix(metrics, CHARTS_DIR),
        fig_05_rubric_weights(CHARTS_DIR),
        fig_06_architecture(CHARTS_DIR),
        fig_07_live_sqlite_telemetry(db_path, CHARTS_DIR),
    ]
    return [str(p) for p in generated]


if __name__ == "__main__":
    target_db = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    paths = generate_all(target_db)
    print(json.dumps({"generated": paths}, indent=2))
