"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, api, fmt, tokenStore, workspaceStore, type Me, type Workspace } from "@/lib/api";
import FeedbackButton from "./FeedbackButton";

type Shell = { me: Me; workspace: Workspace; balance: number; refreshBalance: () => Promise<void> };
const ShellContext = createContext<Shell | null>(null);
export const useShell = () => {
  const s = useContext(ShellContext);
  if (!s) throw new Error("useShell outside AppShell");
  return s;
};

const NAV = [
  ["/", "Chat"], ["/files", "Files"], ["/research", "Research"], ["/agents", "Agents"], ["/studio", "Studio"],
  ["/billing", "Plans & usage"], ["/team", "Team"], ["/admin", "Admin"], ["/settings", "Settings"],
] as const;

export default function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [wsId, setWsId] = useState<string | null>(null);
  const [balance, setBalance] = useState(0);

  const refreshBalance = useCallback(async () => {
    setBalance((await api.usage()).balance);
  }, []);

  useEffect(() => {
    if (!tokenStore.get()) {
      router.replace(`/login?next=${encodeURIComponent(path)}`);
      return;
    }
    api.me().then((m) => {
      const stored = workspaceStore.get();
      const ws = m.workspaces.find((w) => w.id === stored) ?? m.workspaces.find((w) => w.type === "personal") ?? m.workspaces[0];
      workspaceStore.set(ws.id);
      setWsId(ws.id);
      setMe(m);
      return refreshBalance();
    }).catch((e) => {
      if (e instanceof ApiError && e.status === 401) {
        tokenStore.clear();
        router.replace("/login");
      }
    });
  }, [router, path, refreshBalance]);

  const workspace = me?.workspaces.find((w) => w.id === wsId);
  if (!me || !workspace) return <main className="auth"><p style={{ color: "#fff" }}>Loading…</p></main>;

  function switchWorkspace(id: string) {
    workspaceStore.set(id);
    window.location.reload();
  }

  return (
    <ShellContext.Provider value={{ me, workspace, balance, refreshBalance }}>
      <div className="app">
        <nav className="side" aria-label="Main">
          <div className="brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/synqra-s.png" alt="" /> SYNQRA
          </div>
          <label htmlFor="ws" style={{ position: "absolute", left: -9999 }}>Workspace</label>
          <select id="ws" className="ws" value={workspace.id} onChange={(e) => switchWorkspace(e.target.value)}>
            {me.workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
          {NAV.filter(([href]) => href !== "/admin" || ["owner", "admin"].includes(workspace.role)).map(([href, label]) => (
            <Link key={href} href={href} className="nav" aria-current={path === href ? "page" : undefined}>{label}</Link>
          ))}
          <div className="credit">
            <b style={{ color: "#fff", textTransform: "capitalize" }}>{workspace.plan_id} plan</b>
            <div className="bar"><i style={{ width: `${Math.min(100, balance / 5000)}%` }} /></div>
            <span>{fmt(balance)} credits left</span>
            <div style={{ marginTop: 10, display: "grid", gap: 6 }}>
              <FeedbackButton style={{ minHeight: 30, fontSize: 12.5, width: "100%", background: "transparent", color: "#CBD5E1", borderColor: "#2A3550" }} />
              <button className="btn" style={{ minHeight: 30, fontSize: 12.5, width: "100%", background: "transparent", color: "#CBD5E1", borderColor: "#2A3550" }}
                onClick={() => { tokenStore.clear(); workspaceStore.clear(); router.replace("/login"); }}>
                Log out {me.display_name}
              </button>
            </div>
          </div>
        </nav>
        <section className="main">{children}</section>
      </div>
    </ShellContext.Provider>
  );
}

export function StatusPill({ s }: { s: string }) {
  const cls = ["completed", "ready", "done", "clean", "paid", "active"].includes(s) ? "ok"
    : ["failed", "rejected", "infected", "cancelled"].includes(s) ? "bad"
    : ["awaiting_approval", "paused", "processing", "queued", "running", "uploaded", "pending", "created"].includes(s) ? "warn" : "";
  return <span className={`status ${cls}`}>{s.replace(/_/g, " ")}</span>;
}
