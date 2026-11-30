"use client";

import { useEffect, useState } from "react";
import { StatusPill, useShell } from "@/components/AppShell";
import { ApiError, api, download, fmt, type TaskDetail } from "@/lib/api";

const ACTIVE = ["queued", "running"];

export default function TaskView({ id }: { id: string }) {
  const { refreshBalance } = useShell();
  const [t, setT] = useState<TaskDetail | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      const d = await api.task(id);
      if (!alive) return;
      setT(d);
      if (ACTIVE.includes(d.status)) setTimeout(() => void load(), 1500);
      else refreshBalance().catch(() => undefined);
    };
    load().catch(() => undefined);
    return () => { alive = false; };
  }, [id, refreshBalance]);

  if (!t) return <p className="mute">Loading…</p>;
  const pending = t.approvals.find((a) => a.decision === "pending");
  const output = t.output.report ?? t.output.deliverable;

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setT(await api.task(id));
      setTimeout(async () => setT(await api.task(id)), 1500);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed");
    }
  }

  return (
    <div className="grid cols-2" style={{ marginTop: 16 }}>
      <div className="card">
        <div className="row"><h2 style={{ fontSize: 18 }}>{t.title}</h2><span className="spacer" /><StatusPill s={t.status} /></div>
        <p className="mute" style={{ fontSize: 13 }}>{fmt(t.credits_used)} / {fmt(t.budget_cap)} credits used</p>
        <div className="bar" style={{ background: "var(--panel2)" }}><i style={{ width: `${Math.min(100, (t.credits_used / t.budget_cap) * 100)}%` }} /></div>
        <div className="row" style={{ margin: "10px 0" }}>
          {ACTIVE.includes(t.status) && <button className="btn" onClick={() => act(() => api.control(id, "pause"))}>Pause</button>}
          {t.status === "paused" && <button className="btn" onClick={() => act(() => api.control(id, "resume"))}>Resume</button>}
          {!["completed", "failed", "cancelled"].includes(t.status) && <button className="btn" onClick={() => act(() => api.control(id, "cancel"))}>Cancel</button>}
          {output && (["md", "docx", "pdf"] as const).map((f) => (
            <button key={f} className="btn" onClick={() => download(`/v1/tasks/${id}/export?format=${f}`, `report.${f}`)}>Export {f.toUpperCase()}</button>
          ))}
        </div>
        {error && <p className="err" role="alert">{error}</p>}
        <ol className="steps">
          {t.steps.map((s) => (
            <li key={s.id} className={s.status}>
              <div className="row"><b style={{ textTransform: "capitalize" }}>{s.agent_type}</b><span className="mute">{s.title}</span><span className="spacer" /><StatusPill s={s.status} /></div>
              {s.status === "awaiting_approval" && pending && (
                <div style={{ marginTop: 10 }}>
                  <b>Approval needed: {pending.action_type.replace("_", " ")}</b>
                  {Object.entries(pending.payload.params).map(([k, v]) => (
                    <label key={k} style={{ display: "grid", gap: 4, fontSize: 13, marginTop: 8 }}>{k}
                      {k === "text" || k === "body"
                        ? <textarea className="input" rows={4} defaultValue={v} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />
                        : <input className="input" defaultValue={v} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />}
                    </label>
                  ))}
                  <div className="row" style={{ marginTop: 10 }}>
                    <button className="btn pri" onClick={() => act(() => api.approve(id, pending.id, true,
                      Object.keys(edit).length ? { ...pending.payload.params, ...edit } : undefined))}>Approve</button>
                    <button className="btn" onClick={() => act(() => api.approve(id, pending.id, false))}>Reject</button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ol>
        {t.error && <p className="err">{t.error}</p>}
      </div>
      <div className="grid" style={{ alignContent: "start" }}>
        {output && <div className="card"><h3>Output</h3><div className="prose" style={{ marginTop: 8 }}>{output}</div></div>}
        {(t.output.artifacts?.length ?? 0) > 0 && (
          <div className="card"><h3>Deliverables</h3>
            <div className="row" style={{ marginTop: 8 }}>{t.output.artifacts!.map((a) => (
              <button key={a.name} className="btn" onClick={() => download(`/v1/tasks/${id}/artifacts/${encodeURIComponent(a.name)}`, a.name)}>{a.name}</button>
            ))}</div>
          </div>
        )}
        {t.output.actions?.map((a, i) => <div key={i} className="card"><h3>Action result</h3><p className="mute">{a.note}</p></div>)}
        {t.sources.length > 0 && (
          <div className="card"><h3>Sources</h3>
            <ol style={{ paddingLeft: 18, margin: "8px 0 0" }}>{t.sources.map((s) => (
              <li key={s.n} style={{ marginBottom: 8 }}><a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a>
                <div className="mute" style={{ fontSize: 13 }}>{s.snippet.slice(0, 200)}</div></li>
            ))}</ol>
          </div>
        )}
      </div>
    </div>
  );
}
