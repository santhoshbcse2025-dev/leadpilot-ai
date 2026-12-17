"use client";

import { useCallback, useEffect, useState } from "react";
import { api, DatabaseHistoryResponse } from "@/lib/api";
import { VisualGallery } from "@/components/VisualGallery";

const KIND_STYLES: Record<string, string> = {
  score: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  audit: "border-violet-500/40 bg-violet-500/15 text-violet-300",
  booking: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  review: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  inbound: "border-indigo-500/40 bg-indigo-500/15 text-indigo-300",
  activity: "border-slate-600 bg-slate-800/70 text-slate-300",
};

const TABLE_NAMES = [
  "leads",
  "score_history",
  "audit",
  "bookings",
  "reviews",
  "activities",
  "events",
  "outbound",
  "errors",
  "identities",
  "users",
];

export default function HistoryPage() {
  const [data, setData] = useState<DatabaseHistoryResponse | null>(null);
  const [eventType, setEventType] = useState("all");
  const [search, setSearch] = useState("");
  const [activeTable, setActiveTable] = useState("leads");
  const [loading, setLoading] = useState(true);
  const [seeding, setSeeding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getHistory({ limit: 100, event_type: eventType, search: search || undefined });
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [eventType, search]);

  useEffect(() => {
    const timer = setTimeout(() => {
      load();
    }, 150);
    return () => clearTimeout(timer);
  }, [load]);

  async function handleSeedDemos() {
    setSeeding(true);
    setError(null);
    try {
      const demos = await api.getDemoCases();
      const stamp = Date.now();
      for (const d of demos) {
        await api.submitEnquiry({
          source: d.source,
          event_id: `hist-${d.id}-${stamp}`,
          message: d.message,
          name: d.name || null,
          email: d.email || null,
          handle: d.handle || null,
        });
      }
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSeeding(false);
    }
  }

  const rows = data?.tables[activeTable] || [];
  const columns = rows.length > 0 ? Object.keys(rows[0]) : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">History &amp; SQLite Database</h1>
          <p className="mt-1 text-sm text-slate-400">
            Live SQLite transaction timeline, qualification score history, bookings, audit logs, and sanitized table explorer.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={seeding}
            onClick={handleSeedDemos}
            className="rounded-lg border border-violet-500/50 bg-violet-600/20 px-3 py-1.5 text-xs font-medium text-violet-200 hover:bg-violet-600/35 disabled:opacity-50"
          >
            {seeding ? "Seeding Demo Leads…" : "Run 4 Demo Leads into DB"}
          </button>
          <button
            type="button"
            onClick={load}
            className="rounded-lg border border-slate-700 bg-navy-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-violet-500"
          >
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* SQLite Table Row Counts */}
      {data && (
        <section className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              SQLite Database Schema Row Counts
            </h2>
            <span className="font-mono text-[11px] text-slate-400">DB: {data.db_path}</span>
          </div>
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-6">
            {Object.entries(data.table_counts).map(([tbl, count]) => (
              <div key={tbl} className="rounded-lg border border-slate-800 bg-navy-950/90 px-3 py-2.5">
                <p className="font-mono text-[11px] text-slate-400">{tbl}</p>
                <p className="mt-0.5 text-lg font-semibold tabular-nums text-white">{count}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Timeline Filters & Chronological Stream */}
      <section className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Unified Event, Audit &amp; Score History Timeline
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search lead, model, slot, reason…"
              className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-violet-500 focus:outline-none"
            />
            <select
              value={eventType}
              onChange={(e) => setEventType(e.target.value)}
              className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-1.5 text-xs text-white focus:border-violet-500 focus:outline-none"
            >
              <option value="all">All History Types</option>
              <option value="score">Score History</option>
              <option value="audit">LLM / Rule Audit</option>
              <option value="booking">Bookings &amp; Meet Slots</option>
              <option value="review">Human Reviews</option>
              <option value="inbound">Inbound Events</option>
              <option value="activity">Lead Activities</option>
            </select>
          </div>
        </div>

        <div className="mt-4 max-h-96 space-y-2 overflow-y-auto pr-1">
          {loading ? (
            <p className="text-xs text-slate-400">Loading database history…</p>
          ) : !data || data.timeline.length === 0 ? (
            <p className="text-xs text-slate-500">
              No history entries match this filter yet. Click &ldquo;Run 4 Demo Leads into DB&rdquo; or submit leads in the Simulator.
            </p>
          ) : (
            data.timeline.map((item, idx) => (
              <div
                key={`${item.kind}-${item.lead_id ?? "x"}-${idx}`}
                className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-slate-800/80 bg-navy-950/80 px-3.5 py-2.5 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                        KIND_STYLES[item.kind] || KIND_STYLES.activity
                      }`}
                    >
                      {item.kind}
                    </span>
                    <span className="font-semibold text-white">{item.title}</span>
                    {item.lead_id != null && (
                      <span className="font-mono text-[11px] text-slate-400">
                        Lead #{item.lead_id} ({item.lead_name})
                      </span>
                    )}
                  </div>
                  <p className="text-slate-300">{item.detail}</p>
                </div>
                <span className="font-mono text-[11px] text-slate-500">
                  {item.at ? new Date(item.at).toLocaleString() : "—"}
                </span>
              </div>
            ))
          )}
        </div>
      </section>

      {/* SQLite Table Browser */}
      <section className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            SQLite Table Explorer (Live Backend Rows)
          </h2>
          <div className="flex flex-wrap gap-1.5">
            {TABLE_NAMES.map((tbl) => (
              <button
                key={tbl}
                type="button"
                onClick={() => setActiveTable(tbl)}
                className={`rounded-md px-2.5 py-1 font-mono text-[11px] transition ${
                  activeTable === tbl
                    ? "bg-violet-600 text-white"
                    : "border border-slate-800 bg-navy-950 text-slate-300 hover:border-slate-600"
                }`}
              >
                {tbl} ({data?.table_counts[tbl] ?? 0})
              </button>
            ))}
          </div>
        </div>

        {rows.length === 0 ? (
          <p className="py-4 text-xs text-slate-500">Table &ldquo;{activeTable}&rdquo; currently has 0 rows.</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800 bg-navy-950">
            <table className="w-full border-collapse text-left font-mono text-[11px]">
              <thead>
                <tr className="border-b border-slate-800 bg-navy-900/90 text-slate-300">
                  {columns.map((col) => (
                    <th key={col} className="whitespace-nowrap px-3 py-2 font-semibold">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, idx) => (
                  <tr key={idx} className="border-b border-slate-900/80 text-slate-300 hover:bg-navy-900/40">
                    {columns.map((col) => {
                      const val = row[col];
                      const rendered =
                        val === null || val === undefined
                          ? "null"
                          : typeof val === "object"
                            ? JSON.stringify(val)
                            : String(val);
                      return (
                        <td key={col} className="max-w-xs truncate px-3 py-1.5" title={rendered}>
                          {rendered}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 7 Generated Charts & Model Visuals */}
      <VisualGallery />
    </div>
  );
}
