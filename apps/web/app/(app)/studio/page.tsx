"use client";

import { useEffect, useState } from "react";
import { useShell } from "@/components/AppShell";
import { ApiError, api, blobUrl, download, type Asset } from "@/lib/api";

function AssetImage({ a }: { a: Asset }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    blobUrl(`/v1/studio/assets/${a.id}/content`).then((u) => { url = u; setSrc(u); }).catch(() => undefined);
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [a.id]);
  // eslint-disable-next-line @next/next/no-img-element
  return src ? <img src={src} alt={a.prompt ?? a.name} /> : <div className="card" style={{ aspectRatio: "1" }} />;
}

export default function StudioPage() {
  const { refreshBalance } = useShell();
  const [tab, setTab] = useState<"image" | "document">("image");
  const [prompt, setPrompt] = useState("");
  const [assets, setAssets] = useState<Asset[]>([]);
  const [doc, setDoc] = useState({ title: "", content: "", format: "docx" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => api.assets().then(setAssets).catch(() => undefined);
  useEffect(() => { void load(); }, []);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
      await refreshBalance();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page">
      <h1>Studio</h1>
      <p className="sub">Create images and branded documents. Voice and video arrive after MVP.</p>
      <div className="seg" role="tablist" style={{ marginBottom: 16 }}>
        <button role="tab" aria-pressed={tab === "image"} onClick={() => setTab("image")}>Image</button>
        <button role="tab" aria-pressed={tab === "document"} onClick={() => setTab("document")}>Document</button>
      </div>
      {tab === "image" ? (
        <form className="card row" onSubmit={(e) => { e.preventDefault(); void run(() => api.createImage(prompt)); }}>
          <label htmlFor="p" style={{ position: "absolute", left: -9999 }}>Image prompt</label>
          <input id="p" className="input" style={{ flex: 1 }} value={prompt} onChange={(e) => setPrompt(e.target.value)} required minLength={3}
            placeholder="Abstract ribbons of light converging, deep indigo background" />
          <button className="btn pri" disabled={busy}>{busy ? "Generating…" : "Generate"}</button>
        </form>
      ) : (
        <form className="card grid" onSubmit={(e) => { e.preventDefault(); void run(() => api.saveDocument(doc.format, doc.title, doc.content)); }}>
          <div className="row">
            <input className="input" style={{ flex: 1 }} placeholder="Title" value={doc.title} required onChange={(e) => setDoc({ ...doc, title: e.target.value })} />
            <select className="input" style={{ width: 140 }} value={doc.format} onChange={(e) => setDoc({ ...doc, format: e.target.value })}>
              {["docx", "pptx", "xlsx", "pdf", "md"].map((f) => <option key={f} value={f}>{f.toUpperCase()}</option>)}
            </select>
          </div>
          <textarea className="input" rows={8} required placeholder={"# Heading\n- bullet\nParagraph text (Markdown)"} value={doc.content}
            onChange={(e) => setDoc({ ...doc, content: e.target.value })} />
          <div className="row"><span className="spacer" /><button className="btn pri" disabled={busy}>Create document</button></div>
        </form>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      <h3 style={{ margin: "20px 0 10px" }}>Images</h3>
      <div className="gallery">{assets.filter((a) => a.kind === "image").map((a) => <AssetImage key={a.id} a={a} />)}</div>
      <h3 style={{ margin: "20px 0 10px" }}>Documents</h3>
      <div className="row">{assets.filter((a) => a.kind === "document").map((a) => (
        <button key={a.id} className="btn" onClick={() => download(`/v1/studio/assets/${a.id}/content`, a.name)}>{a.name}</button>
      ))}</div>
    </div>
  );
}
