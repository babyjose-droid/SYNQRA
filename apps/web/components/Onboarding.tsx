"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, api, type Onboarding as OnboardingData } from "@/lib/api";

/** First-run checklist shown on an empty chat until every step is done or the user hides it. */
export default function Onboarding({ onSampleReady }: { onSampleReady?: (fileId: string) => void }) {
  const [data, setData] = useState<OnboardingData | null>(null);
  const [sampleMsg, setSampleMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.onboarding().then((d) => {
      setData(d);
      if (d.show) void api.track("onboarding_viewed", { step: `${d.completed}/${d.total}` });
    }).catch(() => undefined);
  }, []);

  if (!data?.show) return null;

  async function loadSample() {
    setLoading(true);
    setSampleMsg(null);
    try {
      const r = await api.loadSample();
      setSampleMsg("Sample plan added. It will be ready to question in a few seconds — try “What is the refund policy?”");
      onSampleReady?.(r.file_id);
      setData(await api.onboarding());
    } catch (e) {
      setSampleMsg(e instanceof ApiError ? e.message : "Could not add the sample");
    } finally {
      setLoading(false);
    }
  }

  function dismiss() {
    void api.track("onboarding_dismissed");
    setData({ ...data!, show: false });
  }

  return (
    <div className="card" style={{ maxWidth: 520, margin: "18px auto 0", textAlign: "left" }}>
      <div className="row">
        <b>Get started</b>
        <span className="mute" style={{ fontSize: 13 }}>{data.completed} of {data.total} done</span>
        <span className="spacer" />
        <button className="btn" style={{ minHeight: 30, fontSize: 12.5 }} onClick={dismiss}>Hide</button>
      </div>
      <div className="bar" style={{ background: "var(--panel2)", marginTop: 8 }}>
        <i style={{ width: `${(data.completed / data.total) * 100}%` }} />
      </div>
      <div className="checklist">
        {data.steps.map((s) => (
          <Link key={s.id} href={s.href} className={s.done ? "done" : undefined}
            onClick={() => void api.track("onboarding_step_clicked", { step: s.id })}>
            <span className="tick" aria-hidden>{s.done ? "✓" : ""}</span>
            <span className="t">{s.title}</span>
            <span className="sr-only">{s.done ? "(done)" : ""}</span>
          </Link>
        ))}
      </div>
      {!data.steps.find((s) => s.id === "file")?.done && (
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn pri" disabled={loading} onClick={() => void loadSample()}>
            {loading ? "Adding…" : "Try with a sample document"}
          </button>
          <span className="mute" style={{ fontSize: 12.5 }}>A fictional company plan, so you can see cited answers.</span>
        </div>
      )}
      {sampleMsg && <p className="mute" role="status" style={{ fontSize: 13.5, marginTop: 10 }}>{sampleMsg}</p>}
    </div>
  );
}
