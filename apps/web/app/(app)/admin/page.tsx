"use client";

import { useEffect, useState } from "react";
import { ApiError, api, fmt } from "@/lib/api";

export default function AdminPage() {
  const [usage, setUsage] = useState<Awaited<ReturnType<typeof api.adminUsage>> | null>(null);
  const [audit, setAudit] = useState<Awaited<ReturnType<typeof api.adminAudit>>>([]);
  const [settings, setSettings] = useState<Awaited<ReturnType<typeof api.adminSettings>> | null>(null);
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [u, a, s] = await Promise.all([api.adminUsage(), api.adminAudit(), api.adminSettings()]);
    setUsage(u); setAudit(a); setSettings(s);
  };
  useEffect(() => { load().catch((e) => setMsg(e instanceof ApiError ? e.message : "Admins only")); }, []);

  async function save(body: Record<string, unknown>) {
    setMsg(null);
    try { await api.patchSettings(body); await load(); setMsg("Saved"); } catch (e) { setMsg(e instanceof ApiError ? e.message : "Save failed"); }
  }

  const maxCredits = Math.max(1, ...(usage?.by_model.map((m) => m.credits) ?? [1]));
  return (
    <div className="page">
      <h1>Admin</h1>
      <p className="sub">Usage, policies and audit for this workspace (last 30 days).</p>
      {msg && <p className="chip p" role="status">{msg}</p>}
      <div className="grid cols-2">
        <div className="card"><h3>Credits by model</h3>
          {usage?.by_model.length === 0 && <p className="mute">No usage yet.</p>}
          {usage?.by_model.map((m) => (
            <div key={m.model_id} style={{ margin: "12px 0" }}>
              <div className="row" style={{ fontSize: 14 }}><b>{m.model_id}</b><span className="mute">{m.provider}</span><span className="spacer" />
                <span>{fmt(m.credits)} credits · {m.requests} req · {(m.avg_latency_ms / 1000).toFixed(1)} s avg</span></div>
              <div className="bar" style={{ background: "var(--panel2)" }}><i style={{ width: `${(m.credits / maxCredits) * 100}%` }} /></div>
            </div>
          ))}
          <h3 style={{ marginTop: 16 }}>By member</h3>
          <table><tbody>{usage?.by_user.map((u) => <tr key={u.email}><td>{u.email}</td><td className="n">{u.requests} req</td><td className="n">{fmt(u.credits)} cr</td></tr>)}</tbody></table>
        </div>
        <div className="card"><h3>Policies</h3>
          {settings && <form className="grid" style={{ marginTop: 8 }} onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const allowed = settings.providers_available.filter((p) => f.get(`p_${p}`));
            void save({ retention_days: Number(f.get("retention")),
              monthly_budget_credits: f.get("budget") ? Number(f.get("budget")) : undefined,
              ...(allowed.length === settings.providers_available.length ? { clear_allowlist: true } : { allowed_providers: allowed }) });
          }}>
            <fieldset style={{ border: 0, padding: 0 }}><legend style={{ fontWeight: 600, fontSize: 13 }}>Allowed model providers</legend>
              {settings.providers_available.map((p) => (
                <label key={p} className="row" style={{ fontSize: 14 }}><input type="checkbox" name={`p_${p}`}
                  defaultChecked={!settings.allowed_providers || settings.allowed_providers.includes(p)} /> {p}</label>))}
            </fieldset>
            <label style={{ display: "grid", gap: 6, fontSize: 13, fontWeight: 600 }}>Retention (days)
              <input className="input" name="retention" type="number" min={7} max={3650} defaultValue={settings.retention_days} /></label>
            <label style={{ display: "grid", gap: 6, fontSize: 13, fontWeight: 600 }}>Monthly budget alert (credits)
              <input className="input" name="budget" type="number" min={0} defaultValue={settings.policy.monthly_budget_credits ?? ""} /></label>
            <p className="mute" style={{ fontSize: 12.5 }}>Customer content is never used for model training.</p>
            <button className="btn pri">Save policies</button>
          </form>}
        </div>
      </div>
      <div className="card scroll" style={{ marginTop: 16 }}>
        <div className="row"><h3>Audit log</h3><span className="spacer" />
          <form className="row" onSubmit={(e) => { e.preventDefault(); api.adminAudit(q).then(setAudit).catch(() => undefined); }}>
            <input className="input" style={{ width: 240, minHeight: 36 }} placeholder="Search actor, action, resource" value={q} onChange={(e) => setQ(e.target.value)} />
            <button className="btn">Search</button></form></div>
        <table style={{ marginTop: 8 }}><thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Resource</th></tr></thead>
          <tbody>{audit.map((a, i) => <tr key={i}><td className="mute">{new Date(a.at).toLocaleString()}</td><td>{a.actor}</td><td>{a.action}</td>
            <td className="mute">{a.resource_type} {a.resource_id?.slice(0, 12)}</td></tr>)}</tbody></table>
      </div>
    </div>
  );
}
