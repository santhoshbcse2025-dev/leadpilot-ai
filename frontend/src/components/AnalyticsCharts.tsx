"use client";

import { AnalyticsData } from "@/lib/api";

const CAT_COLORS: Record<string, string> = {
  HOT: "#10b981",
  WARM: "#f59e0b",
  COLD: "#64748b",
  UNSCORED: "#334155",
};

export function AnalyticsCharts({ data }: { data: AnalyticsData }) {
  const catEntries = (["HOT", "WARM", "COLD", "UNSCORED"] as const)
    .map((key) => ({ key, value: data.category_counts[key] || 0, color: CAT_COLORS[key] }))
    .filter((d) => d.value > 0);

  const totalForPie = catEntries.reduce((acc, d) => acc + d.value, 0);
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  let runningOffset = 0;

  const statusEntries = Object.entries(data.status_counts).sort((a, b) => b[1] - a[1]);
  const maxStatus = Math.max(1, ...statusEntries.map(([, v]) => v));
  const modelEntries = Object.entries(data.model_counts).sort((a, b) => b[1] - a[1]);

  return (
    <section className="space-y-4" data-testid="analytics-section">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">SQLite Leads</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-white">{data.total_leads}</p>
        </div>
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">Avg Score</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-white">
            {data.avg_score != null ? `${data.avg_score}` : "—"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">Confirmed Slots</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-emerald-300">{data.bookings_count}</p>
        </div>
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">Open Reviews</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-amber-300">{data.open_reviews}</p>
        </div>
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">Audit Tokens</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-violet-300">{data.total_tokens}</p>
        </div>
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-3.5">
          <p className="text-[11px] text-slate-400">Avg Latency</p>
          <p className="mt-1 text-xl font-semibold tabular-nums text-white">{data.avg_latency_ms}ms</p>
        </div>
      </div>

      {/* Charts Grid */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* Pie / Donut Chart: Hot / Warm / Cold */}
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4" data-testid="category-pie-chart">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Category Distribution (SQLite)
          </h2>
          <div className="mt-4 flex items-center gap-6">
            <div className="relative h-36 w-36 shrink-0">
              <svg viewBox="0 0 140 140" className="h-full w-full -rotate-90">
                <circle
                  cx="70"
                  cy="70"
                  r={radius}
                  fill="transparent"
                  stroke="#0f172a"
                  strokeWidth="18"
                />
                {catEntries.map((slice) => {
                  const pct = totalForPie > 0 ? slice.value / totalForPie : 0;
                  const dash = pct * circumference;
                  const offset = -runningOffset;
                  runningOffset += dash;
                  return (
                    <circle
                      key={slice.key}
                      cx="70"
                      cy="70"
                      r={radius}
                      fill="transparent"
                      stroke={slice.color}
                      strokeWidth="18"
                      strokeDasharray={`${dash} ${circumference}`}
                      strokeDashoffset={offset}
                    />
                  );
                })}
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-xl font-semibold tabular-nums text-white">{totalForPie}</span>
                <span className="text-[10px] uppercase tracking-wider text-slate-400">Leads</span>
              </div>
            </div>

            <div className="flex-1 space-y-2 text-xs">
              {(["HOT", "WARM", "COLD", "UNSCORED"] as const).map((k) => {
                const count = data.category_counts[k] || 0;
                const pct = totalForPie > 0 ? ((count / totalForPie) * 100).toFixed(0) : "0";
                return (
                  <div key={k} className="flex items-center justify-between">
                    <span className="flex items-center gap-2 text-slate-300">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: CAT_COLORS[k] }}
                      />
                      {k}
                    </span>
                    <span className="font-mono tabular-nums text-slate-200">
                      {count} <span className="text-slate-500">({pct}%)</span>
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Status & Source Bar Graph */}
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4" data-testid="status-bar-chart">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Workflow Status & Sources
            </h2>
            <span className="font-mono text-[11px] text-slate-400">
              IG: {data.source_counts.instagram || 0} · Web: {data.source_counts.website || 0}
            </span>
          </div>
          <div className="mt-4 space-y-2.5">
            {statusEntries.length === 0 ? (
              <p className="text-xs text-slate-500">No leads recorded in SQLite yet.</p>
            ) : (
              statusEntries.map(([st, cnt]) => (
                <div key={st} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-300">{st}</span>
                    <span className="font-mono tabular-nums text-slate-200">{cnt}</span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-navy-950">
                    <div
                      className="h-full rounded-full bg-violet-500"
                      style={{ width: `${Math.round((cnt / maxStatus) * 100)}%` }}
                    />
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Model Usage & Real Evaluation Accuracy */}
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4" data-testid="eval-accuracy-panel">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Extractor Usage & Eval Accuracy
          </h2>

          <div className="mt-3 space-y-1.5">
            {modelEntries.map(([m, cnt]) => (
              <div key={m} className="flex items-center justify-between rounded bg-navy-950/70 px-2.5 py-1 text-xs">
                <span className="truncate font-mono text-slate-300">{m}</span>
                <span className="font-mono font-semibold text-violet-300">{cnt}</span>
              </div>
            ))}
            {modelEntries.length === 0 && (
              <p className="text-xs text-slate-500">No extractor runs logged yet.</p>
            )}
          </div>

          <div className="mt-4 border-t border-slate-800/80 pt-3">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Live Evaluation Runs (`eval/results/`)
            </p>
            {data.eval_runs.length === 0 ? (
              <p className="mt-1.5 text-xs text-slate-500">
                No live LLM eval JSON on disk yet. Add your key to <code className="text-slate-300">.env</code> and run{" "}
                <code className="text-slate-300">eval/run_eval.py</code> to view accuracy &amp; Hot recall bars.
              </p>
            ) : (
              <div className="mt-2 space-y-2">
                {data.eval_runs.map((run) => (
                  <div key={`${run.file}-${run.prompt_version}`} className="space-y-1 rounded bg-navy-950/80 p-2 text-xs">
                    <div className="flex justify-between font-medium text-white">
                      <span>
                        {run.dataset} · {run.prompt_version}
                      </span>
                      <span className="font-mono text-emerald-300">
                        {(run.score_accuracy * 100).toFixed(1)}% acc · Hot {run.hot_recall_count}
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full bg-emerald-500"
                        style={{ width: `${Math.round(run.score_accuracy * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Keras (.keras) 70% Kaggle + 30% Synthetic ML Panel */}
      {data.ml_metrics && (
        <div className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4" data-testid="keras-ml-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Keras Classifier Metrics ({data.ml_metrics.trained ? data.ml_metrics.model_file : "Not Trained Yet"})
            </h2>
            <span className="font-mono text-[11px] text-violet-300">
              {data.ml_metrics.trained
                ? `${data.ml_metrics.kaggle_share_pct}% Kaggle (${data.ml_metrics.kaggle_rows}) + ${data.ml_metrics.synthetic_share_pct}% Synthetic (${data.ml_metrics.synthetic_rows})`
                : data.ml_metrics.expected_mix}
            </span>
          </div>

          {!data.ml_metrics.trained ? (
            <p className="mt-2 text-xs text-slate-400">
              Download <code className="text-slate-200">Lead Scoring.csv</code> from{" "}
              <span className="text-violet-300">{data.ml_metrics.kaggle_dataset_url}</span>, save to{" "}
              <code className="text-slate-200">data/kaggle/Lead Scoring.csv</code>, and run{" "}
              <code className="text-slate-200">python ml/train_keras.py</code> to generate real accuracy graphs &amp;{" "}
              <code className="text-slate-200">.keras</code> weights.
            </p>
          ) : (
            <div className="mt-4 grid gap-4 lg:grid-cols-3">
              <div className="grid grid-cols-2 gap-2.5 text-xs">
                <div className="rounded-lg border border-slate-800 bg-navy-950 p-3">
                  <p className="text-slate-400">Test Accuracy</p>
                  <p className="mt-1 text-lg font-semibold text-emerald-300">
                    {((data.ml_metrics.test_accuracy || 0) * 100).toFixed(1)}%
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-navy-950 p-3">
                  <p className="text-slate-400">ROC-AUC</p>
                  <p className="mt-1 text-lg font-semibold text-violet-300">
                    {(data.ml_metrics.test_auc || 0).toFixed(3)}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-navy-950 p-3">
                  <p className="text-slate-400">Precision / Recall</p>
                  <p className="mt-1 font-mono text-sm text-white">
                    {((data.ml_metrics.test_precision || 0) * 100).toFixed(0)}% /{" "}
                    {((data.ml_metrics.test_recall || 0) * 100).toFixed(0)}%
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-navy-950 p-3">
                  <p className="text-slate-400">Confusion (TP/FP/TN/FN)</p>
                  <p className="mt-1 font-mono text-xs text-slate-200">
                    {data.ml_metrics.confusion_matrix
                      ? `${data.ml_metrics.confusion_matrix.tp}/${data.ml_metrics.confusion_matrix.fp}/${data.ml_metrics.confusion_matrix.tn}/${data.ml_metrics.confusion_matrix.fn}`
                      : "—"}
                  </p>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800 bg-navy-950 p-3 lg:col-span-2">
                <p className="mb-2 text-[11px] font-medium text-slate-400">
                  Training vs Validation Accuracy Curve (per Epoch)
                </p>
                {(() => {
                  const acc = data.ml_metrics.history?.accuracy || [];
                  const valAcc = data.ml_metrics.history?.val_accuracy || [];
                  const n = Math.max(1, acc.length - 1);
                  const toPts = (arr: number[]) =>
                    arr
                      .map((v, i) => `${Math.round((i / n) * 280)},${Math.round(70 - v * 60)}`)
                      .join(" ");
                  return (
                    <svg viewBox="0 0 280 80" className="h-24 w-full">
                      <polyline fill="none" stroke="#8b5cf6" strokeWidth="2" points={toPts(acc)} />
                      {valAcc.length > 0 && (
                        <polyline fill="none" stroke="#10b981" strokeWidth="2" points={toPts(valAcc)} />
                      )}
                    </svg>
                  );
                })()}
                <div className="mt-1 flex gap-4 text-[10px] text-slate-400">
                  <span className="flex items-center gap-1">
                    <span className="h-2 w-2 rounded-full bg-violet-400" /> Train Acc
                  </span>
                  <span className="flex items-center gap-1">
                    <span className="h-2 w-2 rounded-full bg-emerald-400" /> Val Acc
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
