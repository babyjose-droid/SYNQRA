"use client";

import { useCallback, useEffect, useState } from "react";
import { StatusPill } from "@/components/AppShell";
import Connectors from "@/components/Connectors";
import { ApiError, api, type FileItem } from "@/lib/api";

const ACCEPT = ".pdf,.docx,.xlsx,.pptx,.csv,.txt,.md";

export default function FilesPage() {
  const [files, setFiles] = useState<FileItem[]>([]);
  const [over, setOver] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => setFiles(await api.files()), []);
  useEffect(() => {
    load().catch(() => undefined);
    const t = setInterval(() => load().catch(() => undefined), 4000);
    return () => clearInterval(t);
  }, [load]);

  async function add(list: FileList | null) {
    if (!list) return;
    setError(null);
    for (const f of Array.from(list)) {
      try {
        await api.upload(f);
      } catch (e) {
        setError(`${f.name}: ${e instanceof ApiError ? e.message : "upload failed"}`);
      }
    }
    await load();
  }

  return (
    <div className="page">
      <h1>Files</h1>
      <p className="sub">Upload PDF, Word, Excel, PowerPoint, CSV, text or Markdown (up to 25 MB). Files are scanned, read and indexed for this workspace only. Then ask about them in Chat.</p>
      <label className={`drop card ${over ? "over" : ""}`} htmlFor="fi"
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); void add(e.dataTransfer.files); }}>
        <b>Drop files here or click to browse</b>
        <p className="mute" style={{ margin: "6px 0 0" }}>Scanned PDFs are read with OCR when it is enabled for your deployment.</p>
        <input id="fi" type="file" multiple accept={ACCEPT} style={{ position: "absolute", left: -9999 }}
          onChange={(e) => void add(e.target.files)} />
      </label>
      {error && <p className="err" role="alert">{error}</p>}
      <Connectors onImported={() => void load()} />
      <div className="card scroll" style={{ marginTop: 16 }}>
        <table>
          <thead><tr><th>File</th><th>Status</th><th className="n">Size</th><th className="n">Sections</th><th className="n">Chunks</th><th /></tr></thead>
          <tbody>
            {files.length === 0 && <tr><td colSpan={6} className="mute">No files yet.</td></tr>}
            {files.map((f) => (
              <tr key={f.id}>
                <td><b>{f.filename}</b>{f.error && <div className="err">{f.error}</div>}</td>
                <td><StatusPill s={f.status} /></td>
                <td className="n">{(f.size_bytes / 1024).toFixed(1)} KB</td>
                <td className="n">{f.page_count}</td>
                <td className="n">{f.chunk_count}</td>
                <td><button className="btn" style={{ minHeight: 30 }} onClick={async () => { await api.deleteFile(f.id); await load(); }}>Delete</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
