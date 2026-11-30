// Typed client for the SYNQRA API (docs/API_CONTRACTS.md).
// Dev auth stores the access token in localStorage; production moves to OIDC with httpOnly cookies (ADR 0005).

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "synqra.token";

export type Workspace = { id: string; name: string; type: string; plan_id: string; role: string };
export type Me = { id: string; email: string; display_name: string; workspaces: Workspace[] };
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
export type Usage = { workspace_id: string; plan_id: string; balance: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

export const tokenStore = {
  get: (): string | null => (typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY)),
  set: (t: string) => window.localStorage.setItem(TOKEN_KEY, t),
  clear: () => window.localStorage.removeItem(TOKEN_KEY),
};

function headers(json = true): HeadersInit {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = tokenStore.get();
  if (t) h.Authorization = `Bearer ${t}`;
  return h;
}

async function asError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code: string; message: string } };
    return new ApiError(res.status, body.error?.code ?? "error", body.error?.message ?? res.statusText);
  } catch {
    return new ApiError(res.status, "error", res.statusText);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { ...init, headers: headers(init?.body !== undefined) });
  if (!res.ok) throw await asError(res);
  return (await res.json()) as T;
}

export const api = {
  signup: (email: string, password: string, display_name: string) =>
    request<{ access_token: string }>("/v1/auth/signup", {
      method: "POST", body: JSON.stringify({ email, password, display_name }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>("/v1/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  me: () => request<Me>("/v1/me"),
  models: () => request<ModelInfo[]>("/v1/models"),
  usage: () => request<Usage>("/v1/usage"),
  conversations: () => request<Conversation[]>("/v1/conversations"),
  messages: (id: string) => request<Message[]>(`/v1/conversations/${encodeURIComponent(id)}/messages`),
};

export type StreamHandlers = {
  onRoute: (e: RouteEvent) => void;
  onToken: (text: string) => void;
  onUsage: (e: UsageEvent) => void;
  onDone: () => void;
  onError: (code: string, message: string) => void;
};

/** POST /v1/chat/completions and dispatch Server-Sent Events. */
export async function streamChat(
  body: { message: string; conversation_id?: string; mode: "simple" | "expert"; model_preference?: string },
  h: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_URL}/v1/chat/completions`, {
    method: "POST", headers: headers(), body: JSON.stringify(body), signal,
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
      else if (event === "done") h.onDone();
      else if (event === "error") h.onError(String(payload.code), String(payload.message));
    }
  }
}
