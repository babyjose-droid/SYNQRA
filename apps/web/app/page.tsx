"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, api, streamChat, tokenStore,
  type Conversation, type Me, type ModelInfo, type RouteEvent, type UsageEvent,
} from "@/lib/api";

type ChatItem =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; route?: RouteEvent; usage?: UsageEvent; done: boolean; error?: string };

const fmt = (n: number) => n.toLocaleString("en-IN");
const PLAN_CREDITS: Record<string, number> = { free: 20000, starter: 100000, pro: 500000, team: 2000000 };

export default function ChatPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [balance, setBalance] = useState(0);
  const [plan, setPlan] = useState("free");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [convId, setConvId] = useState<string | undefined>();
  const [items, setItems] = useState<ChatItem[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"simple" | "expert">("simple");
  const [pick, setPick] = useState("");
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    const [u, c] = await Promise.all([api.usage(), api.conversations()]);
    setBalance(u.balance);
    setPlan(u.plan_id);
    setConvs(c);
  }, []);

  useEffect(() => {
    if (!tokenStore.get()) {
      router.replace("/login");
      return;
    }
    Promise.all([api.me(), api.models()])
      .then(([m, ms]) => {
        setMe(m);
        setModels(ms);
        setPick(ms[0]?.id ?? "");
        return refresh();
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          tokenStore.clear();
          router.replace("/login");
        }
      });
  }, [router, refresh]);

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [items]);

  async function openConversation(id: string) {
    if (busy) return;
    setConvId(id);
    const msgs = await api.messages(id);
    setItems(msgs.map((m) => (m.role === "user"
      ? { role: "user", text: m.content }
      : { role: "assistant", text: m.content, done: true,
          route: m.model_id ? { model_id: m.model_id, display_name: m.model_id, provider: m.provider ?? "",
            intent: "", reason: "", estimated_credits: 0, fallback_model_id: null, conversation_id: id } : undefined })));
  }

  function newChat() {
    if (busy) return;
    setConvId(undefined);
    setItems([]);
  }

  function patchLast(fn: (a: Extract<ChatItem, { role: "assistant" }>) => Extract<ChatItem, { role: "assistant" }>) {
    setItems((prev) => {
      const next = [...prev];
      const last = next[next.length - 1];
      if (last && last.role === "assistant") next[next.length - 1] = fn(last);
      return next;
    });
  }

  async function send() {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setBusy(true);
    setItems((p) => [...p, { role: "user", text }, { role: "assistant", text: "", done: false }]);
    abort.current = new AbortController();
    try {
      await streamChat(
        { message: text, conversation_id: convId, mode, model_preference: mode === "expert" ? pick : undefined },
        {
          onRoute: (r) => {
            setConvId(r.conversation_id);
            patchLast((a) => ({ ...a, route: r, text: a.route ? "" : a.text }));
          },
          onToken: (t) => patchLast((a) => ({ ...a, text: a.text + t })),
          onUsage: (u) => {
            setBalance(u.balance_after);
            patchLast((a) => ({ ...a, usage: u }));
          },
          onDone: () => patchLast((a) => ({ ...a, done: true })),
          onError: (_code, message) => patchLast((a) => ({ ...a, done: true, error: message })),
        },
        abort.current.signal,
      );
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) {
        patchLast((a) => ({ ...a, done: true, error: "Connection lost. Please retry." }));
      } else {
        patchLast((a) => ({ ...a, done: true, error: "Stopped." }));
      }
    } finally {
      setBusy(false);
      refresh().catch(() => undefined);
    }
  }

  const total = PLAN_CREDITS[plan] ?? Math.max(balance, 1);

  return (
    <div className="app">
      <nav className="side" aria-label="Conversations">
        <div className="brand">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/synqra-s.png" alt="" /> SYNQRA
        </div>
        <button className="btn pri" onClick={newChat} disabled={busy}>+ New chat</button>
        <p style={{ fontSize: 12, color: "#8b95b3", margin: "12px 8px 2px" }}>Recent</p>
        {convs.map((c) => (
          <button key={c.id} className="conv" aria-current={c.id === convId} onClick={() => openConversation(c.id)}>
            {c.title}
          </button>
        ))}
        <div className="credit">
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <b style={{ color: "#fff", textTransform: "capitalize" }}>{plan} plan</b>
          </div>
          <div className="bar"><i style={{ width: `${Math.min(100, (balance / total) * 100)}%` }} /></div>
          <span>{fmt(balance)} credits left</span>
        </div>
      </nav>

      <section className="main">
        <header className="top">
          <div className="seg" role="group" aria-label="Mode">
            {(["simple", "expert"] as const).map((m) => (
              <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
                {m === "simple" ? "Simple" : "Expert"}
              </button>
            ))}
          </div>
          {mode === "expert" && (
            <label className="mute" style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
              Model
              <select className="input" style={{ width: "auto", minHeight: 36 }} value={pick}
                onChange={(e) => setPick(e.target.value)}>
                {models.map((m) => <option key={m.id} value={m.id}>{m.display_name}</option>)}
              </select>
            </label>
          )}
          <span style={{ flex: 1 }} />
          <span className="chip">{fmt(balance)} credits</span>
          <span className="chip p">{me?.display_name ?? "…"}</span>
          <button className="btn" style={{ minHeight: 34 }} onClick={() => { tokenStore.clear(); router.replace("/login"); }}>
            Log out
          </button>
        </header>

        <div className="msgs" ref={scroller} aria-live="polite">
          {items.length === 0 ? (
            <div className="empty">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/synqra-s.png" alt="" />
              <h2 style={{ marginTop: 10 }}>What should we get done?</h2>
              <p className="mute">
                {mode === "simple" ? "SYNQRA picks a suitable model for each message and shows the cost."
                  : "Expert mode: choose the model yourself."}
              </p>
            </div>
          ) : items.map((it, i) => it.role === "user" ? (
            <div key={i} className="msg u">{it.text}</div>
          ) : (
            <div key={i} className="msg">
              {it.route && it.route.reason && (
                <div className="route">
                  Routed to <b style={{ color: "var(--ink)" }}>{it.route.display_name}</b> — {it.route.reason}
                  {it.route.intent && <> · intent: {it.route.intent}</>} · est. {fmt(it.route.estimated_credits)} credits
                </div>
              )}
              <div className={it.done ? "" : "cursor"}>{it.text}</div>
              {it.error && <p className="err" role="alert">{it.error}</p>}
              {it.usage && (
                <div className="meta">
                  <span className="chip">{it.route?.display_name}</span>
                  <span>{fmt(it.usage.input_tokens)} in · {fmt(it.usage.output_tokens)} out</span>
                  <span>· {fmt(it.usage.credits)} {it.usage.credits === 1 ? "credit" : "credits"}</span>
                  <span>· {(it.usage.latency_ms / 1000).toFixed(1)} s</span>
                </div>
              )}
            </div>
          ))}
        </div>

        <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <label htmlFor="msg" style={{ position: "absolute", left: -9999 }}>Message</label>
          <textarea id="msg" className="input" rows={1} value={input} placeholder="Message SYNQRA…"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }} />
          {busy
            ? <button type="button" className="btn" onClick={() => abort.current?.abort()}>Stop</button>
            : <button className="btn pri" disabled={!input.trim()}>Send</button>}
        </form>
      </section>
    </div>
  );
}
