"use client";

import Script from "next/script";
import { useEffect, useState } from "react";
import { StatusPill, useShell } from "@/components/AppShell";
import { ApiError, api, fmt, inr, type Plan, type Usage } from "@/lib/api";

declare global { interface Window { Razorpay?: new (o: Record<string, unknown>) => { open: () => void } } }

export default function BillingPage() {
  const { workspace, refreshBalance } = useShell();
  const [plans, setPlans] = useState<{ plans: Plan[]; topups: { id: string; credits: number; price: number }[]; provider: string } | null>(null);
  const [sub, setSub] = useState<Awaited<ReturnType<typeof api.subscription>> | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [p, s, u] = await Promise.all([api.plans(), api.subscription(), api.usage()]);
    setPlans(p); setSub(s); setUsage(u);
  };
  useEffect(() => { load().catch(() => undefined); }, []);

  async function buy(kind: "plan" | "topup", id: string) {
    setMsg(null);
    try {
      const order = await api.checkout(kind, id);
      if (order.provider === "mock") {
        await api.mockComplete(order.order_id);
        setMsg("Payment simulated (development mode — no money taken).");
        window.location.reload();
      } else if (window.Razorpay) {
        new window.Razorpay({ key: order.key_id, order_id: order.order_id, amount: order.amount, currency: "INR",
          name: "SYNQRA", handler: () => setTimeout(() => window.location.reload(), 2500) }).open();
      } else {
        setMsg("Payment window could not load. Check your connection and try again.");
      }
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : "Checkout failed");
    }
    await refreshBalance();
  }

  const owner = workspace.role === "owner";
  return (
    <div className="page">
      <Script src="https://checkout.razorpay.com/v1/checkout.js" strategy="lazyOnload" />
      <h1>Plans & usage</h1>
      <p className="sub">Current plan: <b style={{ textTransform: "capitalize" }}>{sub?.plan_id}</b>
        {sub?.subscription && <> · renews {new Date(sub.subscription.period_end).toLocaleDateString()}</>}
        {usage && <> · {fmt(usage.balance)} credits left</>}</p>
      {msg && <p className="chip p" role="status">{msg}</p>}
      {!owner && <p className="mute">Only the workspace owner can change plans or buy credits.</p>}
      <div className="grid cols-3">
        {plans?.plans.map((p) => (
          <div key={p.id} className="card" style={{ borderColor: sub?.plan_id === p.id ? "var(--purple)" : undefined }}>
            <h3>{p.name}</h3>
            <p style={{ font: "800 28px Manrope, Inter, sans-serif", margin: "8px 0" }}>{inr(p.price)}{p.price ? <span className="mute" style={{ fontSize: 13 }}> / month</span> : null}</p>
            <p className="mute" style={{ fontSize: 13.5 }}>{p.monthly_credits ? `${fmt(p.monthly_credits)} credits / month` : "Custom terms"} · {p.seats ?? "Custom"} seat(s)</p>
            <p className="mute" style={{ fontSize: 13 }}>{p.features.join(", ")}</p>
            {sub?.plan_id === p.id ? <span className="status ok">Current plan</span>
              : p.price ? <button className="btn pri" disabled={!owner} onClick={() => buy("plan", p.id)}>Choose {p.name}</button>
              : p.id === "enterprise" ? <span className="mute">Contact sales</span> : null}
          </div>
        ))}
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <h3>Top up credits</h3>
        <div className="row" style={{ marginTop: 8 }}>{plans?.topups.map((t) => (
          <button key={t.id} className="btn" disabled={!owner} onClick={() => buy("topup", t.id)}>+{fmt(t.credits)} credits · {inr(t.price)}</button>
        ))}</div>
        <p className="mute" style={{ fontSize: 12.5, marginTop: 8 }}>Indicative prices; GST as applicable. Payments by Razorpay.</p>
      </div>
      <div className="grid cols-2" style={{ marginTop: 16 }}>
        <div className="card scroll"><h3>Recent usage</h3>
          <table style={{ marginTop: 8 }}><thead><tr><th>When</th><th>What</th><th>Model</th><th className="n">Credits</th></tr></thead><tbody>
            {usage?.events.slice(0, 20).map((e) => (
              <tr key={e.id}><td className="mute">{new Date(e.created_at).toLocaleString()}</td><td>{e.intent}</td><td>{e.model_id}</td><td className="n">{fmt(e.credits)}</td></tr>
            ))}</tbody></table></div>
        <div className="card scroll"><h3>Credit ledger</h3>
          <table style={{ marginTop: 8 }}><thead><tr><th>When</th><th>Type</th><th className="n">Change</th><th className="n">Balance</th></tr></thead><tbody>
            {usage?.ledger.slice(0, 20).map((l, i) => (
              <tr key={i}><td className="mute">{new Date(l.created_at).toLocaleString()}</td><td>{l.event_type}</td>
                <td className="n">{l.credits_delta > 0 ? "+" : ""}{fmt(l.credits_delta)}</td><td className="n">{fmt(l.balance_after)}</td></tr>
            ))}</tbody></table></div>
      </div>
      <div className="card" style={{ marginTop: 16 }}><h3>Payments</h3>
        <table style={{ marginTop: 8 }}><tbody>{sub?.payments.length === 0 && <tr><td className="mute">No payments yet.</td></tr>}
          {sub?.payments.map((p) => <tr key={p.id}><td>{p.kind} · {p.item_id}</td><td className="n">{inr(p.amount)}</td><td><StatusPill s={p.status} /></td>
            <td className="n mute">{new Date(p.created_at).toLocaleDateString()}</td></tr>)}</tbody></table></div>
    </div>
  );
}
