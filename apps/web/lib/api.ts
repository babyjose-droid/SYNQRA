// Typed client for the SYNQRA API (docs/API_CONTRACTS.md).
// Dev auth stores the access token in localStorage; production moves to OIDC with httpOnly cookies (ADR 0005).

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "synqra.token";
const WS_KEY = "synqra.workspace";

export type Workspace = { id: string; name: string; type: string; plan_id: string; role: string };
export type Me = { id: string; email: string; display_name: string; is_platform_admin?: boolean; workspaces: Workspace[] };
export type Conversation = { id: string; title: string; mode: string; created_at: string };
export type Message = {
  id: string; role: "user" | "assistant"; content: string;
  provider: string | null; model_id: string | null; input_tokens: number; output_tokens: number; created_at: string;
};
export type ModelInfo = { id: string; provider: string; display_name: string; context_tokens: number };
export type RouteEvent = {
  conversation_id: string; model_id: string; provider: string; display_name: string; intent: string;
  reason: string; estimated_credits: number; fallback_model_id: string | null;
};
export type UsageEvent = {
  input_tokens: number; output_tokens: number; credits: number; balance_after: number; latency_ms: number;
};
export type Citation = { n: number; file_id: string; filename: string; location: string };
export type Usage = {
  workspace_id: string; plan_id: string; balance: number;
  events: { id: string; model_id: string; intent: string; credits: number; created_at: string; outcome: string }[];
  ledger: { event_type: string; credits_delta: number; balance_after: number; reference_id: string | null; created_at: string }[];
};
export type FileItem = {
  id: string; knowledge_base_id: string; filename: string; mime_type: string; size_bytes: number; status: string;
  scan_status: string; error: string | null; page_count: number; chunk_count: number; created_at: string;
};
export type KnowledgeBase = { id: string; name: string; visibility: string; embedding_model: string };
export type TaskSummary = {
  id: string; task_type: "research" | "agent"; template: string | null; title: string; status: string;
  budget_cap: number; credits_used: number; error: string | null; created_at: string; updated_at: string;
};
export type TaskDetail = TaskSummary & {
  input: Record<string, unknown>;
  output: { report?: string; deliverable?: string; artifacts?: { name: string; format: string; size: number }[];
    actions?: { status: string; note: string }[]; plan?: string[]; citation_check?: { invalid: number[] } };
  steps: { id: string; seq: number; agent_type: string; title: string; status: string; output: Record<string, unknown> }[];
  sources: { n: number; title: string; url: string; snippet: string }[];
  approvals: { id: string; action_type: string; payload: { params: Record<string, string> }; decision: string }[];
};
export type Asset = { id: string; kind: string; name: string; mime_type: string; prompt: string | null; created_at: string };
export type Plan = { id: string; name: string; price: number | null; monthly_credits: number | null; seats: number | null; features: string[] };
export type Member = { user_id: string; email: string; display_name: string; role: string; monthly_credit_cap: number | null };

export type Integration = { provider: string; name: string; kind: "action" | "documents"; available: boolean; status: string;
  account: string | null; connected_at: string | null };
export type ConnectorItem = { id: string; name: string; kind: "folder" | "file" | "page"; modified: string | null;
  size: number | null; importable: boolean; note: string | null };
export type ConnectorSource = { id: string; provider: string; name: string; status: string; error: string | null;
  file_id: string | null; last_synced_at: string | null };

export type OnboardingStep = { id: string; title: string; done: boolean; href: string };
export type Onboarding = { steps: OnboardingStep[]; completed: number; total: number; dismissed: boolean; show: boolean };
export type Kpis = { window_days: number; signups: number; activation_rate_pct: number | null; wau: number; mau: number;
  stickiness_pct: number | null; d7_retention_pct: number | null; d7_cohort_size: number; paid_workspaces: number;
  funnel_users: Record<string, number> };
export type ProductFeedbackItem = { id: string; at: string; kind: string; text: string; page: string | null; status: string;
  user: string; workspace: string };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

const store = (key: string) => ({
  get: (): string | null => (typeof window === "undefined" ? null : window.localStorage.getItem(key)),
  set: (v: string) => window.localStorage.setItem(key, v),
  clear: () => window.localStorage.removeItem(key),
});
export const tokenStore = store(TOKEN_KEY);
export const workspaceStore = store(WS_KEY);

function headers(json: boolean, extra?: Record<string, string>): HeadersInit {
  const h: Record<string, string> = { ...extra };
  if (json) h["Content-Type"] = "application/json";
  const t = tokenStore.get();
  if (t) h.Authorization = `Bearer ${t}`;
  const ws = workspaceStore.get();
  if (ws) h["X-Workspace-Id"] = ws;
  return h;
}

async function asError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code: string; message: string }; detail?: unknown };
    return new ApiError(res.status, body.error?.code ?? "error", body.error?.message ?? res.statusText);
  } catch {
    return new ApiError(res.status, "error", res.statusText);
  }
}

async function request<T>(path: string, init?: RequestInit & { extraHeaders?: Record<string, string> }): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const res = await fetch(`${API_URL}${path}`, {
    ...init, headers: headers(init?.body !== undefined && !isForm, init?.extraHeaders),
  });
  if (!res.ok) throw await asError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetch a binary download with auth and hand it to the browser. */
export async function download(path: string, fallbackName: string): Promise<void> {
  const res = await fetch(`${API_URL}${path}`, { headers: headers(false) });
  if (!res.ok) throw await asError(res);
  const blob = await res.blob();
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function blobUrl(path: string): Promise<string> {
  const res = await fetch(`${API_URL}${path}`, { headers: headers(false) });
  if (!res.ok) throw await asError(res);
  return URL.createObjectURL(await res.blob());
}

const post = <T,>(path: string, body?: unknown, extraHeaders?: Record<string, string>) =>
  request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body), extraHeaders });
const patch = <T,>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export const api = {
  signup: (email: string, password: string, display_name: string) =>
    post<{ access_token: string; workspace_id: string }>("/v1/auth/signup", { email, password, display_name }),
  login: (email: string, password: string) =>
    post<{ access_token: string; workspace_id: string }>("/v1/auth/login", { email, password }),
  me: () => request<Me>("/v1/me"),
  models: () => request<ModelInfo[]>("/v1/models"),
  usage: () => request<Usage>("/v1/usage"),
  conversations: () => request<Conversation[]>("/v1/conversations"),
  messages: (id: string) => request<Message[]>(`/v1/conversations/${encodeURIComponent(id)}/messages`),
  compare: (message: string, model_ids: string[]) =>
    post<{ model_id: string; text?: string; credits?: number; latency_ms?: number; error: string | null }[]>(
      "/v1/chat/compare", { message, model_ids }),
  feedback: (body: { rating: "up" | "down" | "prefer"; message_id?: string; task_id?: string; model_id?: string }) =>
    post<{ id: string }>("/v1/feedback", body),
  // files
  files: () => request<FileItem[]>("/v1/files"),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<FileItem>("/v1/files", { method: "POST", body: fd });
  },
  deleteFile: (id: string) => request<void>(`/v1/files/${id}`, { method: "DELETE" }),
  knowledgeBases: () => request<KnowledgeBase[]>("/v1/knowledge-bases"),
  // tasks
  tasks: (type?: string) => request<TaskSummary[]>(`/v1/tasks${type ? `?task_type=${type}` : ""}`),
  task: (id: string) => request<TaskDetail>(`/v1/tasks/${id}`),
  createTask: (body: { task_type: "research" | "agent"; input: Record<string, unknown>; budget_cap?: number }) =>
    post<TaskSummary>("/v1/tasks", body),
  control: (id: string, action: "pause" | "resume" | "cancel") => post<TaskSummary>(`/v1/tasks/${id}/${action}`),
  approve: (id: string, approval_id: string, approved: boolean, edited_parameters?: Record<string, string>) =>
    post<TaskSummary>(`/v1/tasks/${id}/approve`, { approval_id, approved, edited_parameters }),
  // studio
  imageModels: () => request<{ id: string; provider: string; credits_per_image: number }[]>("/v1/studio/image-models"),
  createImage: (prompt: string) => post<Asset>("/v1/studio/images", { prompt }),
  assets: () => request<Asset[]>("/v1/studio/assets"),
  saveDocument: (format: string, title: string, content: string) =>
    post<Asset>("/v1/studio/export", { format, title, content, save: true }),
  // billing
  plans: () => request<{ currency: string; plans: Plan[]; topups: { id: string; credits: number; price: number }[]; provider: string }>("/v1/billing/plans"),
  subscription: () => request<{ plan_id: string; subscription: { plan_id: string; period_end: string } | null;
    payments: { id: string; kind: string; item_id: string; amount: number; status: string; created_at: string }[] }>("/v1/billing/subscription"),
  checkout: (kind: "plan" | "topup", item_id: string) =>
    post<{ order_id: string; provider: string; amount: number; key_id: string | null }>(
      "/v1/billing/checkout", { kind, item_id }, { "Idempotency-Key": crypto.randomUUID() }),
  mockComplete: (order_id: string) => post<{ fulfilled: boolean }>(`/v1/billing/mock/complete/${order_id}`),
  // teams
  createWorkspace: (name: string) => post<Workspace>("/v1/workspaces", { name }),
  members: () => request<Member[]>("/v1/workspace/members"),
  updateMember: (userId: string, body: { role?: string; monthly_credit_cap?: number; clear_cap?: boolean }) =>
    patch<{ status: string }>(`/v1/workspace/members/${userId}`, body),
  removeMember: (userId: string) => request<void>(`/v1/workspace/members/${userId}`, { method: "DELETE" }),
  invite: (email: string, role: string) => post<{ email_status: string; accept_url?: string }>("/v1/workspace/invites", { email, role }),
  acceptInvite: (token: string) => post<{ workspace_id: string; role: string }>("/v1/invites/accept", { token }),
  // admin
  adminUsage: () => request<{ balance: number; by_model: { model_id: string; provider: string; requests: number; credits: number; avg_latency_ms: number }[];
    by_user: { email: string; requests: number; credits: number }[]; by_intent: { intent: string; credits: number }[] }>("/v1/admin/workspace/usage"),
  adminAudit: (q?: string) => request<{ at: string; actor: string; action: string; resource_type: string; resource_id: string | null }[]>(
    `/v1/admin/workspace/audit${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  adminSettings: () => request<{ retention_days: number; allowed_providers: string[] | null; providers_available: string[];
    policy: { monthly_budget_credits?: number } }>("/v1/admin/workspace/settings"),
  patchSettings: (body: Record<string, unknown>) => patch<unknown>("/v1/admin/workspace/settings", body),
  integrations: () => request<{ data: Integration[] }>("/v1/integrations").then((r) => r.data),
  connectIntegration: (provider: string) => post<{ authorize_url: string }>(`/v1/integrations/${provider}/connect`),
  disconnectIntegration: (provider: string) => request<{ status: string }>(`/v1/integrations/${provider}`, { method: "DELETE" }),
  // document connectors
  browseConnector: (provider: string, folder?: string, q?: string) => {
    const p = new URLSearchParams();
    if (folder) p.set("folder", folder);
    if (q) p.set("q", q);
    return request<{ items: ConnectorItem[] }>(`/v1/connectors/${provider}/browse?${p}`).then((r) => r.items);
  },
  importFromConnector: (provider: string, items: { id: string; name: string }[]) =>
    post<{ queued: number }>(`/v1/connectors/${provider}/import`, { items }),
  connectorSources: () => request<ConnectorSource[]>("/v1/connectors/sources"),
  resyncSource: (id: string) => post<ConnectorSource>(`/v1/connectors/sources/${id}/sync`),
  removeSource: (id: string) => request<void>(`/v1/connectors/sources/${id}`, { method: "DELETE" }),
  // onboarding & feedback
  onboarding: () => request<Onboarding>("/v1/onboarding"),
  loadSample: () => post<{ file_id: string; status: string; created: boolean }>("/v1/onboarding/sample"),
  track: (name: string, properties: Record<string, string | number | boolean> = {}) =>
    post<{ status: string }>("/v1/events", { name, properties }).catch(() => undefined),
  productFeedback: (kind: string, text: string, page: string) =>
    post<{ status: string }>("/v1/feedback/product", { kind, text, page }),
  platformKpis: (days = 30) => request<Kpis>(`/v1/admin/platform/kpis?days=${days}`),
  platformFeedback: () => request<ProductFeedbackItem[]>("/v1/admin/platform/feedback"),
  // account
  exportData: () => request<unknown>("/v1/me/export"),
  deleteAccount: (email: string, password: string) =>
    post<{ status: string }>("/v1/me/delete", { email, password, confirm: "DELETE" }),
};

export type StreamHandlers = {
  onRoute: (e: RouteEvent) => void;
  onToken: (text: string) => void;
  onUsage: (e: UsageEvent) => void;
  onCitations?: (c: Citation[]) => void;
  onDone: (messageId: string | null) => void;
  onError: (code: string, message: string) => void;
};

/** POST /v1/chat/completions and dispatch Server-Sent Events. */
export async function streamChat(
  body: { message: string; conversation_id?: string; mode: "simple" | "expert"; model_preference?: string; file_ids?: string[] },
  h: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_URL}/v1/chat/completions`, {
    method: "POST", headers: headers(true), body: JSON.stringify(body), signal,
  });
  if (!res.ok || !res.body) {
    const err = await asError(res);
    h.onError(err.code, err.message);
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      const payload = JSON.parse(data) as Record<string, unknown>;
      if (event === "route") h.onRoute(payload as unknown as RouteEvent);
      else if (event === "token") h.onToken(String(payload.text ?? ""));
      else if (event === "usage") h.onUsage(payload as unknown as UsageEvent);
      else if (event === "citations") h.onCitations?.(payload.sources as Citation[]);
      else if (event === "done") h.onDone((payload.message_id as string | null) ?? null);
      else if (event === "error") h.onError(String(payload.code), String(payload.message));
    }
  }
}

export const fmt = (n: number) => n.toLocaleString("en-IN");
export const inr = (paise: number | null) => (paise == null ? "Custom" : `₹${fmt(Math.round(paise / 100))}`);
