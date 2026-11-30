"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ApiError, api, tokenStore, workspaceStore } from "@/lib/api";

function Accept() {
  const params = useSearchParams();
  const router = useRouter();
  const [msg, setMsg] = useState("Joining workspace…");

  useEffect(() => {
    const token = params.get("token");
    if (!token) { setMsg("This invite link is incomplete."); return; }
    if (!tokenStore.get()) { router.replace(`/login?next=${encodeURIComponent(`/invite?token=${token}`)}`); return; }
    api.acceptInvite(token).then((r) => { workspaceStore.set(r.workspace_id); router.replace("/"); })
      .catch((e) => setMsg(e instanceof ApiError ? e.message : "Could not accept the invite"));
  }, [params, router]);

  return <main className="auth"><div className="card" style={{ maxWidth: 420 }}><p>{msg}</p></div></main>;
}

export default function InvitePage() {
  return <Suspense fallback={null}><Accept /></Suspense>;
}
