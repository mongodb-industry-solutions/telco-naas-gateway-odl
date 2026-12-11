"use client";

// Preproduction access, from the application's side. The products open in preproduction (certified
// or live) this application holds no grant for: it may ask to test one. The request is the application's own act,
// simulated here and sent to the desk; it waits as a pending, test-only grant until the operator approves it on the
// line's Release page. Approved, it answers for the whitelisted lines only, and is never billed.
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import ValueBadge from "@/components/ui/ValueBadge";
import { sendDesk } from "@/lib/desk";
import ui from "@/components/ui/ui.module.css";

export default function AccessRequest({ applicationId, access }) {
  const router = useRouter();
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);

  async function ask(productId, name) {
    setBusy(productId);
    setMessage(null);
    const r = await sendDesk("access-requests", { application_id: applicationId, product_id: productId });
    setBusy(null);
    setMessage(r.ok ? { error: false, text: `Requested: ${name} waits for the operator's approval.` } : { error: true, text: r.reason });
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-2" id="access-request">
      {access.pending.map((p) => (
        <div key={p.grant_id} className="flex flex-wrap items-center gap-2" data-pending-request={p.product_id}>
          <ValueBadge category="grant" value="pending" label="awaiting approval" />
          <strong>{p.name}</strong>
          <span className={ui.sub}>asked to test it here; the operator approves on <Link href={`/studio/${p.line}/release#access`}>its Release page</Link>.</span>
        </div>
      ))}
      {access.requestable.length ? access.requestable.map((p) => (
        <div key={p.product_id} className="flex flex-wrap items-center gap-2" data-requestable={p.product_id}>
          <strong>{p.name}</strong>
          <ValueBadge category="status" value={p.status} />
          <Button size="small" isDisabled={!!busy} data-request-access={p.product_id} onPress={() => ask(p.product_id, p.name)}>
            {busy === p.product_id ? "Requesting…" : "Request preproduction access"}
          </Button>
        </div>
      )) : access.pending.length === 0 && (
        <div className={ui.sub}>Nothing open in preproduction that this application could ask for: a product opens here once certified.</div>
      )}
      {message && <div className={ui.sub} id="access-request-message" data-error={message.error ? "yes" : "no"}>{message.text}</div>}
    </div>
  );
}
