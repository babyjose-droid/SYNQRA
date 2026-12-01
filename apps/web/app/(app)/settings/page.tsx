"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useShell } from "@/components/AppShell";
import { ApiError, api, tokenStore, workspaceStore } from "@/lib/api";

export default function SettingsPage() {
  const { me } = useShell();
  const router = useRouter();
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  async function exportData() {
    const data = await api.exportData();
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url; a.download = "synqra-export.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function del(e: React.FormEvent) {
    e.preventDefault();
    if (!window.confirm("Permanently delete your account and personal workspace content? This cannot be undone.")) return;
    try {
      await api.deleteAccount(me.email, pw);
      tokenStore.clear(); workspaceStore.clear();
      router.replace("/signup");
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not delete the account");
    }
  }

  return (
    <div className="page">
      <h1>Settings</h1>
      <p className="sub">{me.display_name} · {me.email}</p>
      <div className="grid cols-2">
        <div className="card"><h3>Your data</h3>
          <p className="mute">Your prompts and files are never used to train AI models. Download everything in your personal workspace as JSON.</p>
          <button className="btn" onClick={() => void exportData()}>Export my data</button></div>
        <form className="card grid" onSubmit={del}><h3>Delete account</h3>
          <p className="mute">Deletes your personal workspace content and files. Billing records are kept where the law requires.</p>
          <input className="input" type="password" placeholder="Confirm your password" value={pw} required onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
          {msg && <p className="err" role="alert">{msg}</p>}
          <button className="btn" style={{ color: "var(--bad)" }}>Delete my account</button></form>
      </div>
    </div>
  );
}
