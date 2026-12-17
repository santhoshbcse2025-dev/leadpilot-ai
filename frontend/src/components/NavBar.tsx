"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, AuthUser, SystemStatus } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/", label: "Lead Simulator" },
  { href: "/leads", label: "Leads CRM" },
  { href: "/reviews", label: "Human Review" },
  { href: "/history", label: "History & DB" },
];

export function NavBar({ user, onLogout }: { user?: AuthUser; onLogout?: () => void }) {
  const pathname = usePathname();
  const [sys, setSys] = useState<SystemStatus | null>(null);
  const [err, setErr] = useState(false);

  useEffect(() => {
    api
      .getSystemStatus()
      .then((d) => {
        setSys(d);
        setErr(false);
      })
      .catch(() => setErr(true));
  }, []);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-navy-950/85 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-violet-500 to-indigo-600 text-sm font-bold text-white shadow-lg shadow-violet-500/20">
              LP
            </span>
            <div>
              <p className="text-sm font-semibold tracking-tight text-white">LeadPilot AI</p>
              <p className="text-[11px] text-slate-400">Prewise Qualification Engine</p>
            </div>
          </Link>

          <nav className="flex items-center gap-1 rounded-lg border border-slate-800/80 bg-navy-900/90 p-1">
            {NAV_ITEMS.map((item) => {
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                    active
                      ? "bg-violet-600 text-white shadow-sm shadow-violet-600/30"
                      : "text-slate-300 hover:bg-navy-800 hover:text-white"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {err ? (
            <span className="rounded-full border border-rose-500/40 bg-rose-500/10 px-3 py-1 text-xs text-rose-300">
              Backend unreachable
            </span>
          ) : sys ? (
            <span
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
                sys.mode === "llm"
                  ? "border-violet-500/40 bg-violet-500/15 text-violet-200"
                  : "border-amber-500/35 bg-amber-500/10 text-amber-200"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  sys.mode === "llm" ? "bg-emerald-400" : "bg-amber-400"
                }`}
              />
              {sys.mode === "llm"
                ? `Live LLM: ${sys.provider} / ${sys.model} (${sys.prompt_version})`
                : `Mode: ${sys.model}`}
            </span>
          ) : (
            <span className="rounded-full border border-slate-800 bg-navy-900 px-3 py-1 text-xs text-slate-400">
              Checking backend…
            </span>
          )}
          {user && (
            <div className="flex items-center gap-2 rounded-full border border-slate-800 bg-navy-900 px-3 py-1 text-xs text-slate-300">
              <span>{user.name}</span>
              {onLogout && (
                <button
                  type="button"
                  onClick={onLogout}
                  className="font-semibold text-violet-300 hover:text-white"
                >
                  Logout
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
