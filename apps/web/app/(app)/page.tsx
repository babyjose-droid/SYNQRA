"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useShell } from "@/components/AppShell";
import Onboarding from "@/components/Onboarding";
import {
  ApiError, api, fmt, streamChat,
  type Citation, type Conversation, type FileItem, type ModelInfo, type RouteEvent, type UsageEvent,
} from "@/lib/api";

type Assistant = {
  role: "assistant"; text: string; route?: RouteEvent; usage?: UsageEvent; done: boolean; error?: string;
  citations?: Citation[]; messageId?: string | null; rated?: boolean;
};
type ChatItem = { role: "user"; text: string } | Assistant
  | { role: "compare"; results: { model_id: string; text?: string; credits?: number; latency_ms?: number; error: string | null }[] };

export default function ChatPage() {
  const { refreshBalance } = useShell();
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [files, setFiles] = useState<FileItem[]>([]);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [convId, setConvId] = useState<string | undefined>();
  const [items, setItems] = useState<ChatItem[]>([]);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"simple" | "expert">("simple");
  const [pick, setPick] = useState("");
  const [compareWith, setCompareWith] = useState<string[]>([]);
  const [attached, setAttached] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    setConvs(await api.conversations());
    await refreshBalance();
  }, [refreshBalance]);

  useEffect(() => {
    Promise.all([api.models(), api.files()]).then(([ms, fs]) => {
      setModels(ms);
      setPick(ms[0]?.id ?? "");
      setFiles(fs.filter((f) => f.status === "ready"));
    }).catch(() => undefined);
    refresh().catch(() => undefined);
  }, [refresh]);

  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight }); }, [items]);

  async function openConversation(id: string) {
    if (busy) return;
    setConvId(id);
    const msgs = await api.messages(id);
    setItems(msgs.map((m): ChatItem => (m.role === "user" ? { role: "user", text: m.content }
      : { role: "assistant", text: m.content, done: true, messageId: m.id,
          route: m.model_id ? { model_id: m.model_id, display_name: m.model_id, provider: m.provider ?? "", intent: "",
            reason: "", estimated_credits: 0, fallback_model_id: null, conversation_id: id } : undefined })));
  }

  function patchLast(fn: (a: Assistant) => Assistant) {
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
    setNotice(null);
    if (mode === "expert" && compareWith.length > 0) {
      setItems((p) => [...p, { role: "user", text }]);
      try {
        const results = await api.compare(text, [pick, ...compareWith].slice(0, 3));
        setItems((p) => [...p, { role: "compare", results }]);
      } catch (e) {
        setNotice(e instanceof ApiError ? e.message : "Comparison failed");
      } finally {
        setBusy(false);
        refreshBalance().catch(() => undefined);
      }
      return;
    }
    setItems((p) => [...p, { role: "user", text }, { role: "assistant", text: "", done: false }]);
    abort.current = new AbortController();
    try {
      await streamChat(
        { message: text, conversation_id: convId, mode, model_preference: mode === "expert" ? pick : undefined,
          file_ids: attached.length ? attached : undefined },
        {
          onRoute: (r) => { setConvId(r.conversation_id); patchLast((a) => ({ ...a, route: r, text: a.route ? "" : a.text })); },
          onCitations: (c) => patchLast((a) => ({ ...a, citations: c })),
          onToken: (t) => patchLast((a) => ({ ...a, text: a.text + t })),
          onUsage: (u) => patchLast((a) => ({ ...a, usage: u })),
          onDone: (id) => patchLast((a) => ({ ...a, done: true, messageId: id })),
          onError: (_c, m) => patchLast((a) => ({ ...a, done: true, error: m })),
        },
        abort.current.signal,
      );
    } catch (e) {
      const stopped = e instanceof DOMException && e.name === "AbortError";
      patchLast((a) => ({ ...a, done: true, error: stopped ? "Stopped." : "Connection lost. Please retry." }));
    } finally {
      setBusy(false);
      refresh().catch(() => undefined);
    }
  }

  async function rate(i: number, rating: "up" | "down") {
    const it = items[i];
    if (it.role !== "assistant" || !it.messageId) return;
    await api.feedback({ rating, message_id: it.messageId }).catch(() => undefined);
    setItems((p) => p.map((x, j) => (j === i && x.role === "assistant" ? { ...x, rated: true } : x)));
  }

  return (
    <>
      <header className="top">
        <div className="seg" role="group" aria-label="Mode">
          {(["simple", "expert"] as const).map((m) => (
            <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>{m === "simple" ? "Simple" : "Expert"}</button>
          ))}
        </div>
        {mode === "expert" && (
          <>
            <label className="mute row" style={{ fontSize: 13 }}>Model
              <select className="input" style={{ width: "auto", minHeight: 36 }} value={pick} onChange={(e) => setPick(e.target.value)}>
                {models.map((m) => <option key={m.id} value={m.id}>{m.display_name}</option>)}
              </select>
            </label>
            <label className="mute row" style={{ fontSize: 13 }}>Compare with
              <select className="input" multiple style={{ width: 180, minHeight: 36, height: 58 }} value={compareWith}
                onChange={(e) => setCompareWith([...e.target.selectedOptions].map((o) => o.value).filter((v) => v !== pick).slice(0, 2))}>
                {models.filter((m) => m.id !== pick).map((m) => <option key={m.id} value={m.id}>{m.display_name}</option>)}
              </select>
            </label>
          </>
        )}
        <span className="spacer" />
        <label className="mute row" style={{ fontSize: 13 }}>History
          <select className="input" style={{ width: 220, minHeight: 36 }} value={convId ?? ""}
            onChange={(e) => (e.target.value ? openConversation(e.target.value) : (setConvId(undefined), setItems([])))}>
            <option value="">New chat</option>
            {convs.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </label>
      </header>

      <div className="msgs" ref={scroller} aria-live="polite">
        {items.length === 0 && (
          <div className="empty">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/synqra-s.png" alt="" />
            <h2 style={{ marginTop: 10 }}>What should we get done?</h2>
            <p className="mute">{mode === "simple" ? "SYNQRA picks a suitable model for each message and shows the cost."
              : "Expert mode: choose a model, or compare up to three side by side."}</p>
            <Onboarding />
          </div>
        )}
        {items.map((it, i) => {
          if (it.role === "user") return <div key={i} className="msg u">{it.text}</div>;
          if (it.role === "compare") return (
            <div key={i} className="cmp">
              {it.results.map((r) => (
                <div key={r.model_id} className="card">
                  <div className="row" style={{ marginBottom: 6 }}><b>{r.model_id}</b><span className="spacer" />
                    {r.credits != null && <span className="mute" style={{ fontSize: 12.5 }}>{fmt(r.credits)} cr · {((r.latency_ms ?? 0) / 1000).toFixed(1)} s</span>}</div>
                  {r.error ? <p className="err">{r.error}</p> : <div className="prose" style={{ fontSize: 14 }}>{r.text}</div>}
                  {!r.error && <button className="btn" style={{ minHeight: 30, marginTop: 8, fontSize: 12.5 }}
                    onClick={() => api.feedback({ rating: "prefer", model_id: r.model_id })}>Prefer this</button>}
                </div>
              ))}
            </div>
          );
          return (
            <div key={i} className="msg">
              {it.route?.reason && (
                <div className="route">Routed to <b style={{ color: "var(--ink)" }}>{it.route.display_name}</b> — {it.route.reason}
                  {it.route.intent && <> · intent: {it.route.intent}</>} · est. {fmt(it.route.estimated_credits)} credits</div>
              )}
              <div className={it.done ? "" : "cursor"}>{it.text}</div>
              {it.citations && (
                <div className="cites">{it.citations.map((c) => <span key={c.n} className="chip p">[{c.n}] {c.filename} · {c.location}</span>)}</div>
              )}
              {it.error && <p className="err" role="alert">{it.error}</p>}
              {it.usage && (
                <div className="meta">
                  <span className="chip">{it.route?.display_name}</span>
                  <span>{fmt(it.usage.input_tokens)} in · {fmt(it.usage.output_tokens)} out · {fmt(it.usage.credits)} {it.usage.credits === 1 ? "credit" : "credits"} · {(it.usage.latency_ms / 1000).toFixed(1)} s</span>
                  {it.messageId && !it.rated && <>
                    <button className="btn" style={{ minHeight: 26, padding: "0 8px" }} onClick={() => rate(i, "up")}>Helpful</button>
                    <button className="btn" style={{ minHeight: 26, padding: "0 8px" }} onClick={() => rate(i, "down")}>Not helpful</button>
                  </>}
                  {it.rated && <span>Thanks for the feedback</span>}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {notice && <p className="err" role="alert" style={{ padding: "0 20px" }}>{notice}</p>}
      {files.length > 0 && (
        <div className="row" style={{ padding: "8px 20px 0", fontSize: 13 }}>
          <span className="mute">Use files:</span>
          {files.slice(0, 8).map((f) => (
            <button key={f.id} type="button" className={`chip ${attached.includes(f.id) ? "p" : ""}`} style={{ border: 0, cursor: "pointer" }}
              aria-pressed={attached.includes(f.id)}
              onClick={() => setAttached((a) => (a.includes(f.id) ? a.filter((x) => x !== f.id) : [...a, f.id]))}>{f.filename}</button>
          ))}
        </div>
      )}
      <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <label htmlFor="msg" style={{ position: "absolute", left: -9999 }}>Message</label>
        <textarea id="msg" className="input" rows={1} value={input} placeholder="Message SYNQRA…"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }} />
        {busy ? <button type="button" className="btn" onClick={() => abort.current?.abort()}>Stop</button>
          : <button className="btn pri" disabled={!input.trim()}>{mode === "expert" && compareWith.length ? "Compare" : "Send"}</button>}
      </form>
    </>
  );
}
