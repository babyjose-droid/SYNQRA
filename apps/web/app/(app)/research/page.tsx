"use client";

import { useEffect, useState } from "react";
import { StatusPill } from "@/components/AppShell";
import TaskView from "@/components/TaskView";
import { ApiError, api, type TaskSummary } from "@/lib/api";

export default function ResearchPage() {
  const [q, setQ] = useState("");
  const [list, setList] = useState<TaskSummary[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.tasks("research").then(setList).catch(() => undefined); }, [open]);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const t = await api.createTask({ task_type: "research", input: { question: q } });
      setOpen(t.id);
      setQ("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start research");
    }
  }

  return (
    <div className="page">
      <h1>Research</h1>
      <p className="sub">SYNQRA plans the question, searches permitted sources, and writes a brief where every claim cites a numbered source.</p>
      <form className="card row" onSubmit={start}>
        <label htmlFor="q" style={{ position: "absolute", left: -9999 }}>Research question</label>
        <input id="q" className="input" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="e.g. How are Indian SMEs adopting generative AI tools?" minLength={5} required />
        <button className="btn pri">Research</button>
      </form>
      {error && <p className="err" role="alert">{error}</p>}
      {open && <TaskView id={open} />}
      <div className="card" style={{ marginTop: 16 }}>
        <h3>Previous research</h3>
        <table style={{ marginTop: 8 }}><tbody>
          {list.length === 0 && <tr><td className="mute">None yet.</td></tr>}
          {list.map((t) => (
            <tr key={t.id}><td><button className="btn" style={{ minHeight: 30, border: 0 }} onClick={() => setOpen(t.id)}>{t.title}</button></td>
              <td><StatusPill s={t.status} /></td><td className="n mute">{new Date(t.created_at).toLocaleString()}</td></tr>
          ))}
        </tbody></table>
      </div>
    </div>
  );
}
