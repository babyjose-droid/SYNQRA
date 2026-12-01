"use client";

import { useEffect, useState } from "react";
import { useShell } from "@/components/AppShell";
import { ApiError, api, workspaceStore, type Member } from "@/lib/api";

export default function TeamPage() {
  const { me, workspace } = useShell();
  const [members, setMembers] = useState<Member[]>([]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [link, setLink] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const admin = ["owner", "admin"].includes(workspace.role);

  const load = () => api.members().then(setMembers).catch(() => undefined);
  useEffect(() => { void load(); }, []);

  async function run(fn: () => Promise<unknown>) {
    setMsg(null);
    try { await fn(); await load(); } catch (e) { setMsg(e instanceof ApiError ? e.message : "Action failed"); }
  }

  return (
    <div className="page">
      <h1>Team</h1>
      <p className="sub">{workspace.name} · {workspace.type} workspace · your role: {workspace.role}</p>
      {msg && <p className="err" role="alert">{msg}</p>}
      {workspace.type === "personal" ? (
        <form className="card row" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          const ws = await api.createWorkspace(name); workspaceStore.set(ws.id); window.location.reload(); }); }}>
          <div style={{ flex: 1 }}><b>Create a team workspace</b><p className="mute" style={{ margin: "4px 0 0", fontSize: 13.5 }}>Shared files, agents and pooled credits. Buy the Team plan to add seats.</p></div>
          <input className="input" style={{ width: 240 }} placeholder="Team name" value={name} required onChange={(e) => setName(e.target.value)} />
          <button className="btn pri">Create</button>
        </form>
      ) : admin && (
        <form className="card row" onSubmit={(e) => { e.preventDefault(); void run(async () => { const r = await api.invite(email, role); setLink(r.accept_url ?? null); setSent(r.email_status === "sent" ? email : null); setEmail(""); }); }}>
          <input className="input" type="email" style={{ flex: 1 }} placeholder="name@company.com" value={email} required onChange={(e) => setEmail(e.target.value)} />
          <select className="input" style={{ width: 140 }} value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="member">Member</option><option value="admin">Admin</option><option value="viewer">Viewer</option>
          </select>
          <button className="btn pri">Invite</button>
        </form>
      )}
      {sent && <p className="chip g" role="status" style={{ marginTop: 12 }}>Invite emailed to {sent}</p>}
      {link && <div className="card" style={{ marginTop: 12 }}><b>Invite link</b> (valid 7 days — share it with the invitee):
        <div className="row" style={{ marginTop: 6 }}><code style={{ overflowWrap: "anywhere", flex: 1 }}>{link}</code>
          <button className="btn" onClick={() => navigator.clipboard?.writeText(link)}>Copy</button></div></div>}
      <div className="card scroll" style={{ marginTop: 16 }}>
        <table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th className="n">Monthly cap</th><th /></tr></thead>
          <tbody>{members.map((m) => (
            <tr key={m.user_id}>
              <td>{m.display_name}{m.user_id === me.id && " (you)"}</td><td className="mute">{m.email}</td>
              <td>{admin && m.user_id !== me.id ? (
                <select className="input" style={{ minHeight: 32, width: 120 }} value={m.role}
                  onChange={(e) => void run(() => api.updateMember(m.user_id, { role: e.target.value }))}>
                  {["owner", "admin", "member", "viewer"].map((r) => <option key={r}>{r}</option>)}
                </select>) : m.role}</td>
              <td className="n">{admin ? (
                <input className="input" type="number" min={0} style={{ width: 130, minHeight: 32 }} defaultValue={m.monthly_credit_cap ?? ""}
                  placeholder="No cap" onBlur={(e) => void run(() => api.updateMember(m.user_id, e.target.value === ""
                    ? { clear_cap: true } : { monthly_credit_cap: Number(e.target.value) }))} />) : (m.monthly_credit_cap ?? "—")}</td>
              <td>{workspace.type !== "personal" && (admin || m.user_id === me.id) && (
                <button className="btn" style={{ minHeight: 30 }} onClick={() => void run(() => api.removeMember(m.user_id))}>
                  {m.user_id === me.id ? "Leave" : "Remove"}</button>)}</td>
            </tr>))}</tbody></table>
      </div>
    </div>
  );
}
