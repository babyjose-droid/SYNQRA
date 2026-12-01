"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ApiError, api, tokenStore, workspaceStore } from "@/lib/api";

export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = mode === "signup" ? await api.signup(email, password, name) : await api.login(email, password);
      tokenStore.set(res.access_token);
      workspaceStore.set(res.workspace_id);
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the SYNQRA API");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <form onSubmit={submit} aria-label={mode === "signup" ? "Create account" : "Log in"}>
        <div className="brand">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/synqra-s.png" alt="" /> SYNQRA
        </div>
        <h1 style={{ fontSize: 24 }}>{mode === "signup" ? "Create your workspace" : "Welcome back"}</h1>
        {mode === "signup" && (
          <label>
            Name
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
          </label>
        )}
        <label>
          Email
          <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required
            autoComplete="email" />
        </label>
        <label>
          Password
          <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            required minLength={mode === "signup" ? 10 : 1} autoComplete={mode === "signup" ? "new-password" : "current-password"} />
        </label>
        {mode === "signup" && (
          <p className="mute" style={{ fontSize: 13, margin: 0 }}>
            Your prompts and files are never used to train models unless you opt in.
          </p>
        )}
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn pri" disabled={busy}>{busy ? "Please wait…" : mode === "signup" ? "Create account" : "Log in"}</button>
        <p className="mute" style={{ fontSize: 14, margin: 0 }}>
          {mode === "signup" ? <>Have an account? <Link href="/login">Log in</Link></> : <>New here? <Link href="/signup">Create an account</Link></>}
        </p>
      </form>
    </main>
  );
}
