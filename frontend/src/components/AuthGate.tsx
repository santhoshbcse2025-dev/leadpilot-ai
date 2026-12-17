"use client";

import { useEffect, useState } from "react";
import { api, AuthUser } from "@/lib/api";
import { NavBar } from "@/components/NavBar";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [checking, setChecking] = useState(true);

  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const token = localStorage.getItem("leadpilot_token");
    if (!token) {
      setChecking(false);
      return;
    }
    api
      .me()
      .then((res) => setUser(res.user))
      .catch(() => localStorage.removeItem("leadpilot_token"))
      .finally(() => setChecking(false));
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res =
        mode === "login"
          ? await api.login(email, password)
          : await api.register(name, email, password);
      localStorage.setItem("leadpilot_token", res.token);
      setUser(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // Clear local session regardless
    }
    localStorage.removeItem("leadpilot_token");
    setUser(null);
  }

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-400">
        Verifying SQLite session…
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-800/80 bg-navy-900/90 p-7 shadow-2xl shadow-violet-950/30">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 text-base font-bold text-white shadow-lg shadow-violet-500/25">
              LP
            </span>
            <div>
              <h1 className="text-lg font-semibold text-white">LeadPilot AI</h1>
              <p className="text-xs text-slate-400">SQLite-authenticated Qualification Console</p>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-2 rounded-lg border border-slate-800 bg-navy-950 p-1 text-xs">
            {(["login", "register"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => {
                  setMode(m);
                  setError(null);
                }}
                className={`rounded-md py-1.5 font-medium capitalize transition ${
                  mode === m ? "bg-violet-600 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                {m === "login" ? "Sign In" : "Create Account"}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            {mode === "register" && (
              <div>
                <label className="mb-1 block text-xs text-slate-400">Full Name</label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Reviewer Name"
                  className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
                />
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs text-slate-400">Work Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@technova.local"
                className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-400">Password</label>
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-lg border border-slate-800 bg-navy-950 px-3 py-2 text-sm text-white placeholder-slate-600 focus:border-violet-500 focus:outline-none"
              />
            </div>

            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-200">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-violet-600 py-2.5 text-sm font-semibold text-white shadow-lg shadow-violet-600/20 transition hover:bg-violet-500 disabled:opacity-50"
            >
              {submitting ? "Authenticating…" : mode === "login" ? "Sign In" : "Register & Sign In"}
            </button>
          </form>

          {mode === "login" && (
            <div className="mt-4 flex items-center justify-between rounded-lg border border-slate-800/80 bg-navy-950/70 px-3 py-2 text-[11px] text-slate-400">
              <span>Seeded SQLite reviewer: admin@technova.local</span>
              <button
                type="button"
                onClick={() => {
                  setEmail("admin@technova.local");
                  setPassword("LeadPilot@2026");
                }}
                className="font-medium text-violet-300 hover:text-violet-200"
              >
                Fill Demo
              </button>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <>
      <NavBar user={user} onLogout={handleLogout} />
      <main className="mx-auto max-w-7xl px-4 py-7 sm:px-6 lg:px-8">{children}</main>
    </>
  );
}
