"use client";

import { useEffect, useState } from "react";
import { api, type Kpis, type ProductFeedbackItem } from "@/lib/api";

const FUNNEL: [string, string][] = [
  ["signup", "Signed up"], ["chat_completed", "Got an answer"], ["file_ready", "Uploaded a file"],
  ["task_completed", "Finished a task"], ["invite_sent", "Invited someone"], ["payment_captured", "Paid"],
];
const pct = (v: number | null) => (v == null ? "—" : `${v}%`);

/** Pilot KPIs and feedback for SYNQRA operators (platform admins only; the API enforces this). */
export default function PlatformPanel() {
  const [days, setDays] = useState(30);
  const [k, setK] = useState<Kpis | null>(null);
  const [fb, setFb] = useState<ProductFeedbackItem[]>([]);

  useEffect(() => { api.platformKpis(days).then(setK).catch(() => undefined); }, [days]);
  useEffect(() => { api.platformFeedback().then(setFb).catch(() => undefined); }, []);

  const tiles: [string, string, string][] = k ? [
    ["Sign-ups", String(k.signups), `last ${k.window_days} days`],
    ["Activation", pct(k.activation_rate_pct), "got value within 7 days"],
    ["Weekly active", String(k.wau), `${pct(k.stickiness_pct)} of monthly`],
    ["D7 retention", pct(k.d7_retention_pct), `cohort of ${k.d7_cohort_size}`],
    ["Paid workspaces", String(k.paid_workspaces), "active now"],
  ] : [];
  const top = Math.max(1, k?.funnel_users.signup ?? 1);

  return (
    <section style={{ marginTop: 24 }} aria-labelledby="platform-h">
      <div className="row"><h2 id="platform-h" style={{ margin: 0 }}>Platform — pilot KPIs</h2><span className="spacer" />
        <label className="mute" style={{ fontSize: 13 }}>Window{" "}
          <select className="input" style={{ width: "auto", minHeight: 34, display: "inline-block" }} value={days}
            onChange={(e) => setDays(Number(e.target.value))}>
            {[7, 30, 90].map((d) => <option key={d} value={d}>{d} days</option>)}
          </select></label></div>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", marginTop: 12 }}>
        {tiles.map(([label, value, sub]) => (
          <div key={label} className="card"><div className="mute" style={{ fontSize: 13 }}>{label}</div>
            <div style={{ fontSize: 28, fontWeight: 800, margin: "4px 0" }}>{value}</div>
            <div className="mute" style={{ fontSize: 12.5 }}>{sub}</div></div>
        ))}
      </div>
      {k && <div className="card" style={{ marginTop: 16 }}><h3>Funnel (unique users)</h3>
        {FUNNEL.map(([key, label]) => {
          const n = k.funnel_users[key] ?? 0;
          return (
            <div key={key} style={{ margin: "10px 0" }}>
              <div className="row" style={{ fontSize: 14 }}><span>{label}</span><span className="spacer" /><b>{n}</b></div>
              <div className="bar" style={{ background: "var(--panel2)" }} title={`${label}: ${n}`}>
                <i style={{ width: `${(n / top) * 100}%` }} /></div>
            </div>
          );
        })}
      </div>}
      <div className="card scroll" style={{ marginTop: 16 }}><h3>Feedback from users</h3>
        {fb.length === 0 && <p className="mute">No feedback yet.</p>}
        {fb.length > 0 && <table style={{ marginTop: 8 }}><thead><tr><th>When</th><th>Kind</th><th>Feedback</th><th>From</th><th>Page</th></tr></thead>
          <tbody>{fb.map((f) => <tr key={f.id}><td className="mute">{new Date(f.at).toLocaleDateString()}</td>
            <td><span className="chip">{f.kind}</span></td><td style={{ whiteSpace: "pre-wrap" }}>{f.text}</td>
            <td className="mute">{f.user}<br />{f.workspace}</td><td className="mute">{f.page}</td></tr>)}</tbody></table>}
      </div>
    </section>
  );
}
