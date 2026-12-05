"use client";

// Access beyond the sandbox, on Release. Every preproduction and production grant on the line's
// tiers, pending requests first with Approve; and, once a tier is live, "Grant production access": application, tier,
// quota and rating. Each is a desk call, recorded in the line's history. Sandbox needs none: it is a public beta.
// A channel partner's TMF931 orders for the line's tiers are listed with what each item became.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { TextField } from "@via-ds/components/text-field";
import { Select, SelectItem } from "@via-ds/components/select";
import ValueBadge from "@/components/ui/ValueBadge";
import { sendDesk } from "@/lib/desk";
import { BuildNote } from "@/lib/buildNotes";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

const RATING = { "per-call": "per call", "per-successful-answer": "per successful answer", "non-billable": "non-billable" };

export default function AccessPanel({ access, desk }) {
  const router = useRouter();
  const live = access.production_tiers;
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);
  const [app, setApp] = useState(access.applications[0]?.application_id ?? null);
  const [tier, setTier] = useState(live[0]?.product_id ?? null);
  const chosen = live.find((t) => t.product_id === tier);
  const [limit, setLimit] = useState(String(chosen?.quota_default?.limit ?? 1000));
  const [window, setWindow] = useState(chosen?.quota_default?.window ?? "day");

  async function act(name, path, body, done) {
    setBusy(name);
    setMessage(null);
    const r = await sendDesk(path, body);
    setBusy(null);
    setMessage(r.ok ? { error: false, text: done(r) } : { error: true, text: r.reason });
    router.refresh();
  }

  const pending = access.grants.filter((g) => g.status === "pending");
  const rest = access.grants.filter((g) => g.status !== "pending");
  return (
    <div className="flex flex-col gap-3" id="access-panel">
      {pending.length > 0 && (
        <ul className={styles.checkList} id="access-pending" aria-label="Access requests awaiting approval">
          {pending.map((g) => (
            <li key={g.grant_id} data-pending={g.grant_id} data-application={g.application_id}>
              <ValueBadge category="grant" value="pending" label="request" />
              <strong>{g.application}</strong>
              <span>asks to test the {g.tier} tier in {g.environment}{g.requested_at ? `, ${new Date(g.requested_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : ""}: test-only, whitelisted numbers, never billed.</span>
              <Button size="small" variant="primary" isDisabled={!!busy || !desk.reachable} data-approve={g.grant_id}
                onPress={() => act(`approve-${g.grant_id}`, `grants/${g.grant_id}/approve`, {}, () => `Approved: ${g.application} may test in ${g.environment}.`)}>
                {busy === `approve-${g.grant_id}` ? "Approving…" : "Approve"}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {rest.length > 0 ? (
        <ul className={styles.checkList} id="access-grants" aria-label="Grants beyond the sandbox">
          {rest.map((g) => (
            <li key={g.grant_id} data-grant={g.grant_id} data-environment={g.environment} data-application={g.application_id}>
              <ValueBadge category="grant" value={g.status} />
              <strong>{g.application}</strong>
              <span>
                {g.environment} · {g.tier}{g.test_only ? " · test-only" : ""}
                {g.quota ? ` · ${g.quota.limit.toLocaleString("en-GB")} per ${g.quota.window}` : ""}
                {g.rating_profile ? ` · rated ${RATING[g.rating_profile] || g.rating_profile}` : ""} · {g.origin_label}
              </span>
            </li>
          ))}
        </ul>
      ) : pending.length === 0 && (
        <div className={ui.sub} id="access-none">
          No grants beyond the sandbox yet.{" "}
          {access.preproduction_tiers.length ? "An application asks for preproduction from its workspace; the request appears here to approve."
            : "Preproduction opens once the product line is certified."}
        </div>
      )}
      {access.orders.length > 0 && (
        <ul className={styles.checkList} id="partner-orders-received" aria-label="Partner orders (TMF931)">
          {access.orders.map((o) => (
            <li key={o.order_id} data-order={o.order_id} data-state={o.state}>
              <ValueBadge category="order" value={o.state} label={`order ${o.state}`} />
              <strong>{o.partner}</strong>
              <span>
                TMF931 order {o.order_id}{o.external_id ? ` (theirs: ${o.external_id})` : ""}:{" "}
                {o.items.map((i) => `${i.tier} for ${i.application}${i.state === "completed" ? `, granted (${i.grant_id})` : `, rejected: ${i.reason}`}`).join("; ")}
                {" · "}{o.notified.status ? `their listener told (HTTP ${o.notified.status})` : `their listener not told: ${o.notified.reason}`}
              </span>
            </li>
          ))}
        </ul>
      )}
      {live.length > 0 && (
        <div className={`${ui.panel} flex flex-wrap items-end gap-3`} id="grant-production" style={{ margin: 0 }}>
          <Select label="Application" selectedKey={app} onSelectionChange={(k) => k != null && setApp(String(k))} id="grant-application">
            {access.applications.map((a) => <SelectItem key={a.application_id} id={a.application_id} textValue={a.label}>{a.label}</SelectItem>)}
          </Select>
          <Select label="Tier" selectedKey={tier} onSelectionChange={(k) => k != null && setTier(String(k))} id="grant-tier">
            {live.map((t) => <SelectItem key={t.product_id} id={t.product_id} textValue={t.tier}>{t.tier}</SelectItem>)}
          </Select>
          <TextField label="Quota (calls)" value={limit} onChange={setLimit} id="grant-quota" />
          <Select label="per" selectedKey={window} onSelectionChange={(k) => k != null && setWindow(String(k))} id="grant-window">
            {["minute", "hour", "day"].map((w) => <SelectItem key={w} id={w} textValue={w}>{w}</SelectItem>)}
          </Select>
          <Button variant="primary" isDisabled={!!busy || !desk.reachable || !app || !tier} id="grant-submit"
            onPress={() => act("grant", "grants", { application_id: app, product_id: tier, quota: { limit: Number(limit), window } },
              (r) => `Production access granted: ${r.grant_id}.`)}>
            {busy === "grant" ? "Granting…" : "Grant production access"}
          </Button>
          <span className={ui.sub}>
            Rated {RATING[chosen?.rating_profile] || chosen?.rating_profile || "per the offer"}, as the Offer says.
            <BuildNote keep>Billing is simulated.</BuildNote>
          </span>
        </div>
      )}
      {message && <div className={`${styles.message} ${message.error ? styles.error : styles.ok}`} id="access-message">{message.text}</div>}
    </div>
  );
}
