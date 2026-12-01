"use client";

import { useEffect, useState } from "react";
import { StatusPill } from "@/components/AppShell";
import TaskView from "@/components/TaskView";
import { ApiError, api, type TaskSummary } from "@/lib/api";

const TEMPLATES = [
  { id: "market_brief", name: "Market brief → slide deck", desc: "Researches, analyses and builds a deck, then asks before sharing it.", param: ["channel", "Channel to share to", "#strategy"] },
  { id: "proposal_from_files", name: "Proposal from my files", desc: "Uses your uploaded files to draft a proposal and emails it only after approval.", param: ["email_to", "Client email", "client@example.com"] },
  { id: "weekly_summary", name: "Weekly summary from files", desc: "Computes changes with exact maths and drafts an update for your team.", param: ["channel", "Channel to post to", "#leadership"] },
  { id: "custom", name: "Custom objective", desc: "Plans, researches and writes a deliverable. No external actions.", param: null },
] as const;

export default function AgentsPage() {
  const [tpl, setTpl] = useState<(typeof TEMPLATES)[number]>(TEMPLATES[0]);
  const [objective, setObjective] = useState("");
  const [param, setParam] = useState("");
  const [budget, setBudget] = useState(15000);
  const [list, setList] = useState<TaskSummary[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.tasks("agent").then(setList).catch(() => undefined); }, [open]);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const params = tpl.param && param ? { [tpl.param[0]]: param } : {};
      const t = await api.createTask({ task_type: "agent", budget_cap: budget, input: { template: tpl.id, objective, params } });
      setOpen(t.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the agent");
    }
  }

  return (
    <div className="page">
      <h1>Agents</h1>
      <p className="sub">Give a bigger objective. A bounded workflow plans and runs the steps, and pauses for your approval before anything is sent, posted or published.</p>
      <div className="grid cols-3">
        {TEMPLATES.map((t) => (
          <button key={t.id} className="card" style={{ textAlign: "left", cursor: "pointer", borderColor: tpl.id === t.id ? "var(--purple)" : undefined }}
            aria-pressed={tpl.id === t.id} onClick={() => setTpl(t)}>
            <b>{t.name}</b><p className="mute" style={{ margin: "6px 0 0", fontSize: 13.5 }}>{t.desc}</p>
          </button>
        ))}
      </div>
      <form className="card grid" style={{ marginTop: 16 }} onSubmit={start}>
        <label style={{ display: "grid", gap: 6, fontWeight: 600, fontSize: 13 }}>Objective
          <textarea className="input" rows={2} value={objective} onChange={(e) => setObjective(e.target.value)} required minLength={5}
            placeholder="e.g. Brief on generative AI adoption among Indian SMEs for our board" /></label>
        <div className="row">
          {tpl.param && <label style={{ display: "grid", gap: 6, fontWeight: 600, fontSize: 13 }}>{tpl.param[1]}
            <input className="input" value={param} onChange={(e) => setParam(e.target.value)} placeholder={tpl.param[2]} /></label>}
          <label style={{ display: "grid", gap: 6, fontWeight: 600, fontSize: 13 }}>Budget cap (credits)
            <input className="input" type="number" min={100} max={1000000} value={budget} onChange={(e) => setBudget(Number(e.target.value))} /></label>
          <span className="spacer" />
          <button className="btn pri" style={{ alignSelf: "end" }}>Run agent</button>
        </div>
        {error && <p className="err" role="alert">{error}</p>}
      </form>
      {open && <TaskView id={open} />}
      <div className="card" style={{ marginTop: 16 }}>
        <h3>Runs</h3>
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
