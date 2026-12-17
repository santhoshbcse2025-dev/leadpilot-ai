"use client";

import { useState } from "react";

export interface VisualFigure {
  id: string;
  title: string;
  caption: string;
  src: string;
}

export const GENERATED_FIGURES: VisualFigure[] = [
  {
    id: "fig-01",
    title: "1. Epoch Accuracy & Loss Graph",
    caption: "Keras MLP training vs validation accuracy and binary cross-entropy loss across 17 epochs.",
    src: "/charts/01_accuracy_loss_epochs.png",
  },
  {
    id: "fig-02",
    title: "2. Model Classification Bar Chart",
    caption: "Held-out ML test performance (n=2,640): Accuracy 85.34%, ROC-AUC 91.12%, Precision 81.38%, Recall 72.58%, F1 76.73%.",
    src: "/charts/02_model_metrics_bar_chart.png",
  },
  {
    id: "fig-03",
    title: "3. Confusion Matrix Heatmap",
    caption: "Binary conversion matrix on the 20% ML test split (TN=1,615, FP=146, FN=241, TP=638).",
    src: "/charts/03_confusion_matrix_heatmap.png",
  },
  {
    id: "fig-04",
    title: "4. 70/30 Dataset Mix & Split",
    caption: "Exact 70.0% Kaggle ashydv/leads-dataset (9,240 rows) + 30.0% Synthetic rubric leads (3,960 rows).",
    src: "/charts/04_dataset_mix_and_split.png",
  },
  {
    id: "fig-05",
    title: "5. Deterministic Rubric Weights",
    caption: "Code-controlled signal points (Need 25, Budget 25, Timeline 20, Authority 20, Reachability 10) & category cutoffs.",
    src: "/charts/05_rubric_weights_and_thresholds.png",
  },
  {
    id: "fig-06",
    title: "6. System Architecture & 12-Table ERD",
    caption: "End-to-end FastAPI, guardrail, LLM/Keras, booking, HITL, and SQLite 12-table persistence schema.",
    src: "/charts/06_system_architecture_and_db_schema.png",
  },
  {
    id: "fig-07",
    title: "7. Live SQLite & Backend Telemetry",
    caption: "Snapshot from live SQLite leadpilot.db showing category balance, statuses, and table row counts.",
    src: "/charts/07_live_sqlite_backend_telemetry.png",
  },
];

export function VisualGallery({ compact = false }: { compact?: boolean }) {
  const [zoomed, setZoomed] = useState<VisualFigure | null>(null);

  return (
    <section className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4" data-testid="visual-gallery">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Generated Visual Reports &amp; Model Figures (7 Charts &amp; Diagrams)
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            High-resolution visualizations exported from the trained Keras model, rubric code, and live SQLite telemetry. Click any image to enlarge.
          </p>
        </div>
        <span className="rounded-full border border-violet-500/40 bg-violet-500/10 px-2.5 py-0.5 font-mono text-[11px] text-violet-300">
          7 Figures
        </span>
      </div>

      <div className={`mt-4 grid gap-4 ${compact ? "sm:grid-cols-2 lg:grid-cols-4" : "sm:grid-cols-2 lg:grid-cols-3"}`}>
        {GENERATED_FIGURES.map((fig) => (
          <button
            key={fig.id}
            type="button"
            onClick={() => setZoomed(fig)}
            className="group flex flex-col overflow-hidden rounded-lg border border-slate-800 bg-navy-950/90 text-left transition hover:border-violet-500/60"
          >
            <div className="relative aspect-[16/10] w-full overflow-hidden bg-slate-950">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={fig.src}
                alt={fig.title}
                className="h-full w-full object-contain p-1 transition duration-200 group-hover:scale-[1.02]"
              />
            </div>
            <div className="space-y-1 border-t border-slate-800/80 p-3">
              <p className="text-xs font-semibold text-white group-hover:text-violet-300">{fig.title}</p>
              <p className="text-[11px] leading-relaxed text-slate-400">{fig.caption}</p>
            </div>
          </button>
        ))}
      </div>

      {zoomed && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          onClick={() => setZoomed(null)}
        >
          <div
            className="max-h-[92vh] w-full max-w-5xl overflow-auto rounded-xl border border-slate-700 bg-navy-900 p-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between gap-4">
              <div>
                <h3 className="text-sm font-semibold text-white">{zoomed.title}</h3>
                <p className="text-xs text-slate-400">{zoomed.caption}</p>
              </div>
              <button
                type="button"
                onClick={() => setZoomed(null)}
                className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-1 text-xs font-medium text-slate-200 hover:border-violet-500"
              >
                Close
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={zoomed.src} alt={zoomed.title} className="w-full rounded-lg border border-slate-800 bg-white" />
          </div>
        </div>
      )}
    </section>
  );
}
