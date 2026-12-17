"use client";

import { useCallback, useEffect, useState } from "react";
import { AnalyticsData, api, LeadDetail, LeadSummary } from "@/lib/api";
import { AnalyticsCharts } from "@/components/AnalyticsCharts";
import { CategoryBadge, ExtractorBadge, StatusPill } from "@/components/Badges";

export default function LeadsPage() {
  const [leads, setLeads] = useState<LeadSummary[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [source, setSource] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<LeadDetail | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, stats] = await Promise.all([
        api.listLeads({
          search: search || undefined,
          category: category || undefined,
          source: source || undefined,
        }),
        api.getAnalytics(),
      ]);
      setLeads(data);
      setAnalytics(stats);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [search, category, source]);

  useEffect(() => {
    const timer = setTimeout(() => {
      load();
    }, 150);
    return () => clearTimeout(timer);
  }, [load]);

  async function openDrawer(id: number) {
    setDrawerLoading(true);
    try {
      const detail = await api.getLead(id);
      setSelected(detail);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setDrawerLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Leads CRM</h1>
          <p className="mt-1 text-sm text-slate-400">
            Search, filter, and inspect qualification history, extractor metadata, bookings, and audit trails.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="rounded-lg border border-slate-700 bg-navy-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-violet-500"
        >
          Refresh
        </button>
      </div>

      {/* Analytics & Charts (live from SQLite) */}
      {analytics && <AnalyticsCharts data={analytics} />}

      {/* Search & Filters */}
      <div className="grid gap-3 rounded-xl border border-slate-800/80 bg-navy-900/75 p-4 sm:grid-cols-4">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search name, email, handle, company…"
          className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-violet-500 focus:outline-none sm:col-span-2"
        />
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white focus:border-violet-500 focus:outline-none"
        >
          <option value="">All Categories</option>
          <option value="HOT">Hot</option>
          <option value="WARM">Warm</option>
          <option value="COLD">Cold</option>
        </select>
        <select
          value={source}
          onChange={(e) => setSource(e.target.value)}
          className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white focus:border-violet-500 focus:outline-none"
        >
          <option value="">All Sources</option>
          <option value="instagram">Instagram</option>
          <option value="website">Website</option>
        </select>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-800/80 bg-navy-900/75">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-navy-950/70 text-xs uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3">Lead</th>
                <th className="px-4 py-3">Contact</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Score</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Extractor & Model</th>
                <th className="px-4 py-3">Owner</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {leads.map((l) => (
                <tr
                  key={l.id}
                  onClick={() => openDrawer(l.id)}
                  className="cursor-pointer transition hover:bg-navy-800/60"
                >
                  <td className="px-4 py-3">
                    <p className="font-medium text-white">{l.name || `Lead #${l.id}`}</p>
                    <p className="text-xs capitalize text-slate-400">{l.source}</p>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-300">
                    {l.contact.email || l.contact.phone || (l.contact.handle ? `@${l.contact.handle}` : "—")}
                  </td>
                  <td className="px-4 py-3">
                    <CategoryBadge category={l.category} />
                  </td>
                  <td className="px-4 py-3 font-mono text-xs tabular-nums text-white">
                    {l.score != null ? `${l.score}/100` : "—"}
                    {l.confidence != null && (
                      <span className="ml-1.5 text-slate-400">({l.confidence.toFixed(2)})</span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <StatusPill status={l.status} />
                  </td>
                  <td className="px-4 py-3">
                    <ExtractorBadge
                      model={l.model}
                      promptVersion={l.prompt_version}
                      simulationMode={l.simulation_mode}
                    />
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">{l.owner}</td>
                </tr>
              ))}
              {!loading && leads.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                    No leads match the current filters. Run a scenario in the Lead Simulator first.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Detail Drawer */}
      {(selected || drawerLoading) && (
        <div className="fixed inset-0 z-40 flex justify-end bg-black/60 backdrop-blur-sm">
          <div className="h-full w-full max-w-xl overflow-y-auto border-l border-slate-800 bg-navy-950 p-6 shadow-2xl">
            {drawerLoading || !selected ? (
              <p className="text-sm text-slate-400">Loading lead record…</p>
            ) : (
              <div className="space-y-5">
                <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-semibold text-white">
                        {selected.name || `Lead #${selected.id}`}
                      </h2>
                      <CategoryBadge category={selected.category} />
                      <StatusPill status={selected.status} />
                    </div>
                    <p className="mt-1 text-xs text-slate-400">
                      Owner: <span className="text-slate-200">{selected.owner}</span> · Updated{" "}
                      {new Date(selected.updated_at).toLocaleString()}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    className="rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:text-white"
                  >
                    Close
                  </button>
                </div>

                <div className="space-y-2">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Handled By
                  </p>
                  <ExtractorBadge
                    model={selected.model}
                    promptVersion={selected.prompt_version}
                    simulationMode={selected.simulation_mode}
                  />
                </div>

                <div className="grid grid-cols-3 gap-3 rounded-lg border border-slate-800 bg-navy-900/70 p-3 text-xs">
                  <div>
                    <p className="text-slate-400">Email</p>
                    <p className="mt-0.5 font-mono text-slate-200">{selected.contact.email || "—"}</p>
                  </div>
                  <div>
                    <p className="text-slate-400">Phone</p>
                    <p className="mt-0.5 font-mono text-slate-200">{selected.contact.phone || "—"}</p>
                  </div>
                  <div>
                    <p className="text-slate-400">Handle</p>
                    <p className="mt-0.5 font-mono text-slate-200">
                      {selected.contact.handle ? `@${selected.contact.handle}` : "—"}
                    </p>
                  </div>
                </div>

                {selected.bookings.length > 0 && (
                  <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs">
                    <p className="font-semibold text-emerald-300">Confirmed Bookings</p>
                    {selected.bookings.map((b) => (
                      <p key={b.id} className="mt-1 text-emerald-200">
                        {b.slot_label} — <span className="font-mono">{b.meet_link}</span> [SIMULATED]
                      </p>
                    ))}
                  </div>
                )}

                <div>
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Extracted Facts
                  </p>
                  <pre className="max-h-44 overflow-auto rounded-lg border border-slate-800 bg-navy-900 p-3 font-mono text-xs text-slate-200">
                    {JSON.stringify(selected.extracted_data, null, 2)}
                  </pre>
                </div>

                <div>
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Score History ({selected.score_history.length})
                  </p>
                  <div className="space-y-1.5">
                    {selected.score_history.map((s) => (
                      <div key={s.id} className="rounded-lg border border-slate-800 bg-navy-900/70 p-2.5 text-xs">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-white">
                            {s.category} · {s.score}/100 (conf {s.confidence.toFixed(2)})
                          </span>
                          <span className="text-[11px] text-slate-500">{new Date(s.at).toLocaleTimeString()}</span>
                        </div>
                        <p className="mt-1 text-slate-400">{s.reason}</p>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Activity & Audit Log
                  </p>
                  <div className="space-y-1.5">
                    {selected.activities.map((a, idx) => (
                      <div key={idx} className="rounded-lg border border-slate-800 bg-navy-900/50 px-3 py-2 text-xs">
                        <span className="font-mono text-violet-300">{a.type}</span>
                        <span className="mx-2 text-slate-600">·</span>
                        <span className="text-slate-300">{a.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
