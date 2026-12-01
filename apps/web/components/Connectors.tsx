"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { StatusPill } from "@/components/AppShell";
import { ApiError, api, type ConnectorItem, type ConnectorSource, type Integration } from "@/lib/api";

const NAMES: Record<string, string> = { gdrive: "Google Drive", microsoft: "OneDrive & SharePoint", notion: "Notion" };

/** Import documents from connected apps and manage what is kept in sync. */
export default function Connectors({ onImported }: { onImported: () => void }) {
  const [apps, setApps] = useState<Integration[]>([]);
  const [sources, setSources] = useState<ConnectorSource[]>([]);
  const [provider, setProvider] = useState<string | null>(null);
  const [path, setPath] = useState<{ id: string | undefined; name: string }[]>([]);
  const [items, setItems] = useState<ConnectorItem[]>([]);
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Record<string, ConnectorItem>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadSources = useCallback(async () => setSources(await api.connectorSources()), []);
  useEffect(() => {
    api.integrations().then((all) => setApps(all.filter((i) => i.kind === "documents"))).catch(() => undefined);
    loadSources().catch(() => undefined);
    const t = setInterval(() => loadSources().catch(() => undefined), 5000);
    return () => clearInterval(t);
  }, [loadSources]);

  async function open(p: string, folder?: { id: string | undefined; name: string }, query?: string) {
    setMsg(null);
    setBusy(true);
    try {
      const nextPath = folder ? [...(p === provider ? path : []), folder] : [{ id: undefined, name: NAMES[p] }];
      setItems(await api.browseConnector(p, folder?.id, query));
      setProvider(p);
      setPath(query ? [{ id: undefined, name: `${NAMES[p]} — “${query}”` }] : nextPath);
      if (p !== provider) setPicked({});
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Could not open this app");
    } finally {
      setBusy(false);
    }
  }

  async function goTo(i: number) {
    if (!provider) return;
    const target = path[i];
    setBusy(true);
    try {
      setItems(await api.browseConnector(provider, target.id));
      setPath(path.slice(0, i + 1));
    } finally {
      setBusy(false);
    }
  }

  async function doImport() {
    if (!provider) return;
    const list = Object.values(picked).map((i) => ({ id: i.id, name: i.name }));
    setBusy(true);
    try {
      const r = await api.importFromConnector(provider, list);
      setMsg(`Importing ${r.queued} item${r.queued === 1 ? "" : "s"}. They'll appear below and in your files, and stay in sync nightly.`);
      setPicked({});
      await loadSources();
      onImported();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Import failed");
    } finally {
      setBusy(false);
    }
  }

  const connected = apps.filter((a) => a.status === "connected");
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="row"><h3 style={{ margin: 0 }}>Import from your apps</h3><span className="spacer" />
        {apps.length > 0 && connected.length < apps.length &&
          <Link className="mute" style={{ fontSize: 13 }} href="/admin">Connect more apps in Admin →</Link>}</div>
      {connected.length === 0 && (
        <p className="mute" style={{ fontSize: 14 }}>
          Connect Google Drive, OneDrive & SharePoint or Notion in <Link href="/admin">Admin → Integrations</Link> (owners and admins),
          then pick documents here. SYNQRA only reads what you choose, and keeps the copies up to date.
        </p>
      )}
      <div className="row" style={{ marginTop: 10 }}>
        {connected.map((a) => (
          <button key={a.provider} className={`btn ${provider === a.provider ? "pri" : ""}`} disabled={busy}
            onClick={() => void open(a.provider)}>{a.name}</button>
        ))}
      </div>
      {provider && (
        <div style={{ marginTop: 12 }}>
          <div className="row">
            <nav aria-label="Folder path" className="row" style={{ gap: 4, fontSize: 13.5 }}>
              {path.map((p, i) => (
                <span key={i}>{i > 0 && " / "}
                  <button className="link" onClick={() => void goTo(i)} disabled={i === path.length - 1}>{p.name}</button></span>
              ))}
            </nav>
            <span className="spacer" />
            <form className="row" onSubmit={(e) => { e.preventDefault(); if (q.trim()) void open(provider, undefined, q.trim()); }}>
              <input className="input" style={{ width: 220, minHeight: 34 }} placeholder="Search" aria-label="Search this app"
                value={q} onChange={(e) => setQ(e.target.value)} />
              <button className="btn" disabled={busy}>Search</button>
            </form>
          </div>
          <div className="scroll" style={{ maxHeight: 320, marginTop: 8, border: "1px solid var(--line)", borderRadius: 10 }}>
            <table><tbody>
              {items.length === 0 && <tr><td className="mute">{busy ? "Loading…" : "Nothing here."}</td></tr>}
              {items.map((it) => (
                <tr key={it.id}>
                  <td style={{ width: 36 }}>
                    {it.kind !== "folder" && (
                      <input type="checkbox" aria-label={`Select ${it.name}`} disabled={!it.importable}
                        checked={!!picked[it.id]} onChange={(e) => setPicked((p) => {
                          const n = { ...p };
                          if (e.target.checked) n[it.id] = it; else delete n[it.id];
                          return n;
                        })} />
                    )}
                  </td>
                  <td>
                    {it.kind === "folder"
                      ? <button className="link" onClick={() => void open(provider, { id: it.id, name: it.name })}>📁 {it.name}</button>
                      : <span className={it.importable ? undefined : "mute"}>{it.name}</span>}
                    {it.note && <div className="mute" style={{ fontSize: 12.5 }}>{it.note}</div>}
                  </td>
                  <td className="mute n" style={{ fontSize: 12.5 }}>{it.modified ? new Date(it.modified).toLocaleDateString() : ""}</td>
                </tr>
              ))}
            </tbody></table>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <span className="mute" style={{ fontSize: 13 }}>{Object.keys(picked).length} selected (up to 50 at a time)</span>
            <span className="spacer" />
            <button className="btn pri" disabled={busy || Object.keys(picked).length === 0 || Object.keys(picked).length > 50}
              onClick={() => void doImport()}>Import selected</button>
          </div>
        </div>
      )}
      {msg && <p role="status" style={{ fontSize: 14 }}>{msg}</p>}
      {sources.length > 0 && (
        <div className="scroll" style={{ marginTop: 12 }}>
          <table>
            <thead><tr><th>Synced document</th><th>From</th><th>Status</th><th>Last synced</th><th /></tr></thead>
            <tbody>{sources.map((s) => (
              <tr key={s.id}>
                <td><b>{s.name}</b>{s.error && <div className="err">{s.error}</div>}</td>
                <td className="mute">{NAMES[s.provider] ?? s.provider}</td>
                <td><StatusPill s={s.status} /></td>
                <td className="mute">{s.last_synced_at ? new Date(s.last_synced_at).toLocaleString() : "—"}</td>
                <td className="row" style={{ gap: 6 }}>
                  <button className="btn" style={{ minHeight: 30 }} onClick={async () => { await api.resyncSource(s.id); await loadSources(); }}>Sync now</button>
                  <button className="btn" style={{ minHeight: 30 }} onClick={async () => { await api.removeSource(s.id); await loadSources(); onImported(); }}>Remove</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </div>
  );
}
