"use client";

import { useEffect, useState } from "react";
import { api, DemoCase, EnquiryResponse } from "@/lib/api";
import { CategoryBadge, ExtractorBadge, StatusPill } from "@/components/Badges";
import { VisualGallery } from "@/components/VisualGallery";

export default function SimulatorPage() {
  const [demos, setDemos] = useState<DemoCase[]>([]);
  const [demoErr, setDemoErr] = useState<string | null>(null);

  const [source, setSource] = useState<"instagram" | "website">("website");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [handle, setHandle] = useState("");
  const [message, setMessage] = useState("");

  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<EnquiryResponse | null>(null);

  useEffect(() => {
    api
      .getDemoCases()
      .then(setDemos)
      .catch((e) => setDemoErr(String(e)));
  }, []);

  async function runPayload(payload: {
    source: "instagram" | "website";
    name?: string | null;
    email?: string | null;
    handle?: string | null;
    message: string;
  }) {
    setRunning(true);
    setError(null);
    try {
      const eventId = `sim-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const res = await api.submitEnquiry({
        source: payload.source,
        event_id: eventId,
        message: payload.message,
        name: payload.name || null,
        email: payload.email || null,
        handle: payload.handle || null,
      });
      setResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  }

  async function handleDemoClick(d: DemoCase) {
    setSource(d.source);
    setName(d.name || "");
    setEmail(d.email || "");
    setHandle(d.handle || "");
    setMessage(d.message);
    await runPayload(d);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!message.trim()) return;
    await runPayload({ source, name, email, handle, message });
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Lead Simulator</h1>
          <p className="mt-1 text-sm text-slate-400">
            Send an inbound Instagram or website enquiry through the live qualification, guardrail, scoring, and routing pipeline.
          </p>
        </div>
      </div>

      {/* Demo buttons fetched directly from GET /demo-cases */}
      <section className="rounded-xl border border-slate-800/80 bg-navy-900/75 p-4">
        <div className="mb-3 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Live Demo Scenarios (loaded from backend)
          </span>
          {demoErr && <span className="text-xs text-rose-400">{demoErr}</span>}
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {demos.map((d) => {
            const tone =
              d.tag === "HOT"
                ? "hover:border-emerald-500/50"
                : d.tag === "WARM"
                  ? "hover:border-amber-500/50"
                  : d.tag === "COLD"
                    ? "hover:border-slate-500/60"
                    : "hover:border-violet-500/60";
            return (
              <button
                key={d.id}
                type="button"
                disabled={running}
                onClick={() => handleDemoClick(d)}
                data-testid={`demo-btn-${d.tag.toLowerCase()}`}
                className={`group rounded-lg border border-slate-800 bg-navy-950/80 p-3 text-left transition ${tone} disabled:opacity-50`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold tracking-wider ${
                      d.tag === "HOT"
                        ? "bg-emerald-500/15 text-emerald-300"
                        : d.tag === "WARM"
                          ? "bg-amber-500/15 text-amber-300"
                          : d.tag === "COLD"
                            ? "bg-slate-500/20 text-slate-300"
                            : "bg-violet-500/20 text-violet-300"
                    }`}
                  >
                    {d.tag}
                  </span>
                  <span className="text-[11px] text-slate-500 group-hover:text-violet-300">Run →</span>
                </div>
                <p className="mt-2 text-xs font-semibold text-white">{d.title}</p>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">{d.description}</p>
              </button>
            );
          })}
          {demos.length === 0 && !demoErr && (
            <p className="col-span-full text-xs text-slate-500">Loading demo cases from backend…</p>
          )}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Input form */}
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-xl border border-slate-800/80 bg-navy-900/75 p-5 lg:col-span-5"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Enquiry Payload</h2>
            <div className="inline-flex rounded-lg border border-slate-800 bg-navy-950 p-0.5 text-xs">
              {(["website", "instagram"] as const).map((src) => (
                <button
                  key={src}
                  type="button"
                  onClick={() => setSource(src)}
                  className={`rounded-md px-3 py-1 font-medium capitalize transition ${
                    source === src ? "bg-violet-600 text-white" : "text-slate-400 hover:text-white"
                  }`}
                >
                  {src}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Sender Name</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Optional"
                className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">
                {source === "instagram" ? "Instagram Handle" : "Email"}
              </label>
              {source === "instagram" ? (
                <input
                  value={handle}
                  onChange={(e) => setHandle(e.target.value)}
                  placeholder="@handle"
                  className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
                />
              ) : (
                <input
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.example"
                  className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
                />
              )}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Lead Message</label>
            <textarea
              rows={6}
              required
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Paste an inbound enquiry message…"
              className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2.5 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={running || !message.trim()}
            className="w-full rounded-lg bg-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-violet-600/20 transition hover:bg-violet-500 disabled:opacity-50"
          >
            {running ? "Running Pipeline…" : "Run Qualification Workflow"}
          </button>
        </form>

        {/* Right: Results */}
        <div className="space-y-4 lg:col-span-7">
          {!result ? (
            <div className="flex h-full min-h-[340px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-navy-900/40 p-8 text-center">
              <p className="text-sm font-medium text-slate-300">No simulation run yet</p>
              <p className="mt-1 text-xs text-slate-500">
                Click any demo button above or submit a custom enquiry to inspect the workflow trace and extracted JSON.
              </p>
            </div>
          ) : (
            <div className="space-y-4 rounded-xl border border-slate-800/80 bg-navy-900/75 p-5" data-testid="sim-result">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-4">
                <div className="flex flex-wrap items-center gap-2.5">
                  <CategoryBadge category={result.category} />
                  <StatusPill status={result.status} />
                  <span className="rounded-md border border-slate-800 bg-navy-950 px-2.5 py-0.5 font-mono text-xs text-violet-300">
                    action: {result.action}
                  </span>
                </div>
                <ExtractorBadge
                  model={result.model}
                  promptVersion={result.prompt_version}
                  simulationMode={result.simulation_mode}
                />
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-slate-800/80 bg-navy-950/70 p-3">
                  <p className="text-[11px] text-slate-400">Score</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-white">{result.score ?? "—"}</p>
                </div>
                <div className="rounded-lg border border-slate-800/80 bg-navy-950/70 p-3">
                  <p className="text-[11px] text-slate-400">Confidence</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-white">
                    {result.confidence != null ? result.confidence.toFixed(2) : "—"}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800/80 bg-navy-950/70 p-3">
                  <p className="text-[11px] text-slate-400">Tokens</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-white">
                    {result.total_tokens ?? 0}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800/80 bg-navy-950/70 p-3">
                  <p className="text-[11px] text-slate-400">Latency</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums text-white">
                    {result.latency_ms != null ? `${result.latency_ms}ms` : "—"}
                  </p>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800/80 bg-navy-950/60 p-3.5">
                <p className="text-xs font-semibold text-slate-300">Scoring Reason</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{result.reason}</p>
                {result.injection_detected && (
                  <p className="mt-2 text-xs font-medium text-amber-300">
                    Prompt injection stripped — score protected by deterministic rubric.
                  </p>
                )}
              </div>

              {result.offered_slots && result.offered_slots.length > 0 && (
                <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3.5">
                  <p className="text-xs font-semibold text-emerald-300">
                    Offered Consultation Slots (click to simulate reply)
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {result.offered_slots.map((slot, idx) => (
                      <button
                        key={slot.id}
                        type="button"
                        onClick={() =>
                          runPayload({
                            source,
                            name,
                            email,
                            handle,
                            message: `Option ${idx + 1}`,
                          })
                        }
                        className="rounded-md border border-emerald-500/40 bg-navy-950/80 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/20"
                      >
                        [{idx + 1}] {slot.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {result.booking && (
                <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3.5 text-xs text-emerald-200">
                  Confirmed <strong>{result.booking.slot_label}</strong> — Meet:{" "}
                  <span className="font-mono">{result.booking.meet_link}</span> [SIMULATED]
                </div>
              )}

              {result.workflow_trace && (
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Workflow Trace
                  </p>
                  <div className="space-y-1.5">
                    {result.workflow_trace.map((step, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-3 rounded-lg border border-slate-800/80 bg-navy-950/70 px-3 py-2 text-xs"
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              step.status === "error"
                                ? "bg-rose-400"
                                : step.status === "flagged"
                                  ? "bg-amber-400"
                                  : "bg-emerald-400"
                            }`}
                          />
                          <span className="font-medium text-white">{step.step}</span>
                        </div>
                        <span className="font-mono text-[11px] text-slate-400">{step.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Extracted JSON
                </p>
                <pre className="max-h-60 overflow-auto rounded-lg border border-slate-800 bg-navy-950 p-3 font-mono text-xs text-slate-200">
                  {JSON.stringify(
                    { extracted: result.extracted, evidence: result.evidence || {} },
                    null,
                    2
                  )}
                </pre>
              </div>
            </div>
          )}
        </div>
      </div>

      <VisualGallery compact />
    </div>
  );
}
