"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ReviewItem } from "@/lib/api";
import { CategoryBadge, ExtractorBadge, StatusPill } from "@/components/Badges";

export default function ReviewsPage() {
  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [filterState, setFilterState] = useState<"open" | "all">("open");
  const [actor, setActor] = useState("human_reviewer");
  const [notesById, setNotesById] = useState<Record<number, string>>({});
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editService, setEditService] = useState("website");
  const [editBudget, setEditBudget] = useState("");
  const [editTimeline, setEditTimeline] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await api.listReviews(filterState === "open" ? "open" : undefined);
      setReviews(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [filterState]);

  useEffect(() => {
    load();
  }, [load]);

  async function runAction(id: number, action: "accept" | "reject" | "edit" | "escalate") {
    setBusyId(id);
    setError(null);
    try {
      const edits =
        action === "edit"
          ? {
              service: editService,
              ...(editBudget ? { budget_inr: Number(editBudget) } : {}),
              ...(editTimeline ? { timeline_days: Number(editTimeline) } : {}),
            }
          : undefined;
      await api.actOnReview(id, {
        action,
        actor: actor.trim() || "human_reviewer",
        notes: notesById[id] || "",
        edits,
      });
      setEditingId(null);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Human Review Queue</h1>
          <p className="mt-1 text-sm text-slate-400">
            Audited handover decisions for sensitive enquiries, low-confidence leads, and extraction failures.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <input
            value={actor}
            onChange={(e) => setActor(e.target.value)}
            placeholder="Reviewer name"
            className="rounded-lg border border-slate-800 bg-navy-900 px-3 py-1.5 text-xs text-white focus:border-violet-500 focus:outline-none"
          />
          <div className="inline-flex rounded-lg border border-slate-800 bg-navy-900 p-0.5 text-xs">
            {(["open", "all"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setFilterState(tab)}
                className={`rounded-md px-3 py-1 capitalize transition ${
                  filterState === tab ? "bg-violet-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                {tab}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="space-y-4">
        {reviews.map((r) => (
          <div
            key={r.id}
            className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-5 transition hover:border-slate-700"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">
                    Review #{r.id} · {r.lead_name || `Lead #${r.lead_id}`}
                  </span>
                  <CategoryBadge category={r.category} />
                  <StatusPill status={r.lead_status} />
                  <span className="rounded bg-rose-500/15 px-2 py-0.5 font-mono text-xs text-rose-300">
                    reason: {r.reason}
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Source: <span className="capitalize text-slate-200">{r.source}</span> · Contact:{" "}
                  <span className="font-mono text-slate-300">
                    {r.email || r.phone || (r.handle ? `@${r.handle}` : "none")}
                  </span>{" "}
                  · Review State: <span className="font-semibold text-violet-300">{r.state}</span>
                </p>
              </div>
              <ExtractorBadge
                model={r.lead_model}
                promptVersion={r.lead_prompt_version}
                simulationMode={r.lead_simulation_mode}
              />
            </div>

            {r.state === "open" ? (
              <div className="mt-4 space-y-3 border-t border-slate-800/80 pt-4">
                <input
                  value={notesById[r.id] || ""}
                  onChange={(e) => setNotesById({ ...notesById, [r.id]: e.target.value })}
                  placeholder="Audit notes (recorded permanently)…"
                  className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-violet-500 focus:outline-none"
                />

                {editingId === r.id && (
                  <div className="grid gap-3 rounded-lg border border-violet-500/30 bg-navy-950/70 p-3 sm:grid-cols-3">
                    <select
                      value={editService}
                      onChange={(e) => setEditService(e.target.value)}
                      className="rounded border border-slate-800 bg-navy-900 px-2.5 py-1.5 text-xs text-white"
                    >
                      <option value="website">website</option>
                      <option value="mobile">mobile</option>
                      <option value="ai_ml">ai_ml</option>
                      <option value="custom">custom</option>
                      <option value="out_of_scope">out_of_scope</option>
                    </select>
                    <input
                      type="number"
                      value={editBudget}
                      onChange={(e) => setEditBudget(e.target.value)}
                      placeholder="Budget INR (e.g. 200000)"
                      className="rounded border border-slate-800 bg-navy-900 px-2.5 py-1.5 text-xs text-white"
                    />
                    <input
                      type="number"
                      value={editTimeline}
                      onChange={(e) => setEditTimeline(e.target.value)}
                      placeholder="Timeline days (e.g. 21)"
                      className="rounded border border-slate-800 bg-navy-900 px-2.5 py-1.5 text-xs text-white"
                    />
                  </div>
                )}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyId === r.id}
                    onClick={() => runAction(r.id, "accept")}
                    className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={busyId === r.id}
                    onClick={() => runAction(r.id, "reject")}
                    className="rounded-lg border border-slate-600 bg-slate-700/30 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-700/50 disabled:opacity-50"
                  >
                    Reject
                  </button>
                  {editingId === r.id ? (
                    <button
                      type="button"
                      disabled={busyId === r.id}
                      onClick={() => runAction(r.id, "edit")}
                      className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
                    >
                      Save & Re-score
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setEditingId(r.id)}
                      className="rounded-lg border border-violet-500/40 bg-violet-500/15 px-3 py-1.5 text-xs font-semibold text-violet-200 hover:bg-violet-500/25"
                    >
                      Edit Fields
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busyId === r.id}
                    onClick={() => runAction(r.id, "escalate")}
                    className="rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
                  >
                    Escalate
                  </button>
                </div>
              </div>
            ) : (
              <div className="mt-3 border-t border-slate-800/70 pt-3 text-xs text-slate-400">
                Resolved as <strong className="text-slate-200">{r.state}</strong> by{" "}
                <span className="text-slate-200">{r.actor || "system"}</span>
                {r.notes ? ` — "${r.notes}"` : ""}
              </div>
            )}
          </div>
        ))}

        {reviews.length === 0 && (
          <div className="rounded-xl border border-dashed border-slate-800 bg-navy-900/40 p-10 text-center text-sm text-slate-500">
            No {filterState === "open" ? "open " : ""}reviews in queue.
          </div>
        )}
      </div>
    </div>
  );
}
