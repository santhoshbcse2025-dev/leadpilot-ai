"use client";

export function CategoryBadge({ category }: { category?: string | null }) {
  if (!category) {
    return (
      <span className="inline-flex items-center rounded-full border border-slate-700/80 bg-slate-800/70 px-2.5 py-0.5 text-xs font-medium text-slate-300">
        UNSCORED
      </span>
    );
  }
  const styles: Record<string, string> = {
    HOT: "border-emerald-500/35 bg-emerald-500/15 text-emerald-300",
    WARM: "border-amber-500/35 bg-amber-500/15 text-amber-300",
    COLD: "border-slate-500/40 bg-slate-500/15 text-slate-300",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold tracking-wide ${
        styles[category] ?? "border-slate-700 bg-slate-800 text-slate-300"
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          category === "HOT" ? "bg-emerald-400" : category === "WARM" ? "bg-amber-400" : "bg-slate-400"
        }`}
      />
      {category}
    </span>
  );
}

export function ExtractorBadge({
  model,
  promptVersion,
  simulationMode,
}: {
  model?: string | null;
  promptVersion?: string | null;
  simulationMode?: boolean | number | null;
}) {
  const isSim = Boolean(simulationMode) || (model ?? "").includes("offline simulation");
  const isGuardrail = (model ?? "").includes("guardrail") || (model ?? "").includes("booking");
  const tone = isGuardrail
    ? "border-sky-500/30 bg-sky-500/10 text-sky-300"
    : isSim
      ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
      : "border-violet-500/35 bg-violet-500/15 text-violet-200";
  const label = isGuardrail ? "Deterministic" : isSim ? "Offline Sim" : "Live LLM";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium ${tone}`}>
      <span className="font-semibold">{label}</span>
      <span className="text-slate-400">·</span>
      <span className="font-mono text-[11px]">{model || "none"}</span>
      {promptVersion && promptVersion !== "none" && (
        <span className="rounded bg-black/25 px-1 py-0.2 font-mono text-[10px] text-slate-300">
          {promptVersion}
        </span>
      )}
    </span>
  );
}

export function StatusPill({ status }: { status: string }) {
  const tone =
    status === "Booked"
      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
      : status === "Handed Over"
        ? "border-rose-500/30 bg-rose-500/10 text-rose-300"
        : status === "Opted-out"
          ? "border-slate-700 bg-slate-900 text-slate-400"
          : "border-violet-500/30 bg-violet-500/10 text-violet-200";
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${tone}`}>
      {status}
    </span>
  );
}
