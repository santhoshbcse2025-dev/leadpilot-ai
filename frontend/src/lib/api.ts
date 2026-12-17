export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export interface SystemStatus {
  mode: string;
  provider: string | null;
  model: string | null;
  prompt_version: string;
  detail?: string;
}

export interface DemoCase {
  id: string;
  tag: "HOT" | "WARM" | "COLD" | "ADVERSARIAL";
  title: string;
  description: string;
  source: "instagram" | "website";
  name: string | null;
  email: string | null;
  handle: string | null;
  message: string;
}

export interface WorkflowTraceStep {
  step: string;
  status: string;
  detail: string;
}

export interface EnquiryResponse {
  lead_id: number;
  action: string;
  status: string;
  category: "HOT" | "WARM" | "COLD";
  score: number;
  confidence: number;
  reason: string;
  extracted: Record<string, unknown>;
  evidence?: Record<string, string>;
  signals?: Record<string, number>;
  missing?: string[];
  offered_slots?: Array<{ id: string; label: string }>;
  booking?: { slot_label: string; meet_link: string; simulated: boolean };
  simulation_mode: boolean;
  model: string;
  prompt_version: string;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  latency_ms?: number;
  injection_detected?: boolean;
  sensitive?: string | null;
  error_queued?: boolean;
  workflow_trace?: WorkflowTraceStep[];
}

export interface LeadSummary {
  id: number;
  source: "instagram" | "website";
  name: string | null;
  contact: { email: string | null; phone: string | null; handle: string | null };
  location: string | null;
  status: string;
  owner: string;
  category: "HOT" | "WARM" | "COLD" | null;
  score: number | null;
  confidence: number | null;
  reason: string | null;
  model: string | null;
  prompt_version: string | null;
  simulation_mode: boolean;
  created_at: string;
  updated_at: string;
}

export interface LeadDetail extends LeadSummary {
  extracted_data: Record<string, unknown>;
  activities: Array<{ type: string; detail: string; at: string }>;
  score_history: Array<{
    id: number;
    score: number;
    category: string;
    confidence: number;
    reason: string;
    at: string;
  }>;
  bookings: Array<{
    id: number;
    slot_label: string;
    meet_link: string;
    simulated: number;
    status: string;
    created_at: string;
  }>;
  outbound: Array<{
    id: number;
    template: string;
    body: string;
    status: string;
    created_at: string;
  }>;
  audit: Array<{
    event_id: string;
    action: string;
    model: string;
    prompt_version: string;
    total_tokens: number;
    latency_ms: number;
    at: string;
  }>;
}

export interface ReviewItem {
  id: number;
  lead_id: number;
  reason: string;
  state: string;
  actor: string | null;
  notes: string | null;
  created_at: string | null;
  resolved_at: string | null;
  lead_name: string | null;
  source: string;
  lead_status: string;
  category: "HOT" | "WARM" | "COLD" | null;
  score: number | null;
  confidence: number | null;
  owner: string;
  email: string | null;
  phone: string | null;
  handle: string | null;
  lead_reason: string | null;
  lead_model: string | null;
  lead_prompt_version: string | null;
  lead_simulation_mode: number | boolean;
}

export interface EvalRunSummary {
  file: string;
  dataset: string;
  run_label: string;
  prompt_version: string;
  model: string;
  score_accuracy: number;
  hot_recall_count: string;
  hot_recall_pct: number;
  field_accuracy: number;
  routing_correctness: number;
  duplicate_correctness: number;
  cost_per_lead_usd: number;
}

export interface AuthUser {
  id: number;
  email: string;
  name: string;
  role: string;
}

export interface MLMetrics {
  trained: boolean;
  model_file: string;
  kaggle_csv_present?: boolean;
  expected_kaggle_path?: string;
  kaggle_dataset_url?: string;
  expected_mix?: string;
  algorithm?: string;
  kaggle_rows?: number;
  synthetic_rows?: number;
  kaggle_share_pct?: number;
  synthetic_share_pct?: number;
  test_accuracy?: number;
  test_precision?: number;
  test_recall?: number;
  test_f1?: number;
  test_auc?: number;
  confusion_matrix?: { tp: number; fp: number; tn: number; fn: number };
  history?: { accuracy: number[]; val_accuracy: number[]; loss: number[]; val_loss: number[] };
}

export interface TimelineItem {
  kind: string;
  lead_id: number | null;
  lead_name: string;
  lead_category: string | null;
  lead_status: string | null;
  title: string;
  detail: string;
  at: string;
}

export interface DatabaseHistoryResponse {
  db_path: string;
  table_counts: Record<string, number>;
  timeline: TimelineItem[];
  tables: Record<string, Array<Record<string, unknown>>>;
}

export interface AnalyticsData {
  total_leads: number;
  category_counts: Record<string, number>;
  status_counts: Record<string, number>;
  source_counts: Record<string, number>;
  model_counts: Record<string, number>;
  avg_score: number | null;
  avg_confidence: number | null;
  total_tokens: number;
  avg_latency_ms: number;
  bookings_count: number;
  open_reviews: number;
  open_errors: number;
  eval_runs: EvalRunSummary[];
  ml_metrics?: MLMetrics;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const token = typeof window !== "undefined" ? localStorage.getItem("leadpilot_token") : null;
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    req<{ token: string; user: AuthUser }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (name: string, email: string, password: string) =>
    req<{ token: string; user: AuthUser }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ name, email, password }),
    }),
  me: () => req<{ user: AuthUser }>("/auth/me"),
  logout: () => req<{ logged_out: boolean }>("/auth/logout", { method: "POST" }),
  getMLMetrics: () => req<MLMetrics>("/ml/metrics"),
  getHistory: (params?: { limit?: number; event_type?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.event_type && params.event_type !== "all") qs.set("event_type", params.event_type);
    if (params?.search) qs.set("search", params.search);
    const query = qs.toString() ? `?${qs.toString()}` : "";
    return req<DatabaseHistoryResponse>(`/history${query}`);
  },
  getSystemStatus: () => req<SystemStatus>("/system/status"),
  getDemoCases: () => req<DemoCase[]>("/demo-cases"),
  getAnalytics: () => req<AnalyticsData>("/analytics"),
  submitEnquiry: (body: {
    source: "instagram" | "website";
    event_id: string;
    message: string;
    name?: string | null;
    email?: string | null;
    phone?: string | null;
    handle?: string | null;
  }) =>
    req<EnquiryResponse>("/webhooks/enquiry", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listLeads: (params?: { search?: string; category?: string; status?: string; source?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.category) qs.set("category", params.category);
    if (params?.status) qs.set("status", params.status);
    if (params?.source) qs.set("source", params.source);
    const query = qs.toString() ? `?${qs.toString()}` : "";
    return req<LeadSummary[]>(`/leads${query}`);
  },
  getLead: (id: number) => req<LeadDetail>(`/leads/${id}`),
  listReviews: (state?: string) => req<ReviewItem[]>(`/reviews${state ? `?state=${encodeURIComponent(state)}` : ""}`),
  actOnReview: (
    id: number,
    payload: {
      action: "accept" | "reject" | "edit" | "escalate";
      actor: string;
      notes: string;
      edits?: Record<string, unknown>;
    }
  ) =>
    req<{ review_state: string; status: string; category: string; score: number }>(`/reviews/${id}/action`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
