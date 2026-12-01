"use client";

import { usePathname } from "next/navigation";
import { useRef, useState } from "react";
import { ApiError, api } from "@/lib/api";

const KINDS = [["idea", "Idea"], ["bug", "Something's wrong"], ["praise", "Something I like"], ["other", "Other"]] as const;

export default function FeedbackButton({ style }: { style?: React.CSSProperties }) {
  const ref = useRef<HTMLDialogElement>(null);
  const path = usePathname();
  const [kind, setKind] = useState("idea");
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function open() {
    setMsg(null);
    ref.current?.showModal();
    void api.track("feedback_opened");
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.productFeedback(kind, text, path);
      setText("");
      setMsg("Thank you — the SYNQRA team reads every note.");
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not send. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button className="btn" style={style} onClick={open}>Send feedback</button>
      <dialog ref={ref} className="modal" aria-labelledby="fb-title">
        <form onSubmit={send} className="grid" style={{ gap: 12 }}>
          <h3 id="fb-title" style={{ margin: 0 }}>Tell us what you think</h3>
          <fieldset style={{ border: 0, padding: 0, display: "flex", flexWrap: "wrap", gap: 8 }}>
            <legend className="mute" style={{ fontSize: 13, marginBottom: 6 }}>What kind of feedback?</legend>
            {KINDS.map(([k, label]) => (
              <label key={k} className={`chip ${kind === k ? "p" : ""}`} style={{ cursor: "pointer" }}>
                <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)}
                  style={{ position: "absolute", opacity: 0, width: 1, height: 1 }} />
                {label}
              </label>
            ))}
          </fieldset>
          <label style={{ display: "grid", gap: 6, fontSize: 13, fontWeight: 600 }}>Details
            <textarea className="input" rows={5} required minLength={3} maxLength={2000} value={text}
              onChange={(e) => setText(e.target.value)} placeholder="What happened, or what would help you?" />
          </label>
          <p className="mute" style={{ fontSize: 12.5, margin: 0 }}>Please don't include passwords or confidential data.</p>
          {msg && <p role="status" style={{ margin: 0, fontSize: 14 }}>{msg}</p>}
          <div className="row">
            <span className="spacer" />
            <button type="button" className="btn" onClick={() => ref.current?.close()}>Close</button>
            <button className="btn pri" disabled={busy || text.trim().length < 3}>{busy ? "Sending…" : "Send"}</button>
          </div>
        </form>
      </dialog>
    </>
  );
}
