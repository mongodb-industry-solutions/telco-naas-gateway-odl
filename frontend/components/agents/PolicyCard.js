"use client";

// Policy (IPOE): what it may do. Its status with the kill switch (suspend and restore are the desk's: the console
// only asks), its allow-list, its rate limit this minute, and its application's grants with today's use.
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import { sendDesk } from "@/lib/desk";
import styles from "@/components/ui/ui.module.css";

export default function PolicyCard({ agent, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);
  const p = agent.policy;
  const suspended = agent.status === "suspended";

  const [rotated, setRotated] = useState(null);

  async function rotate(mode) {
    setBusy(true);
    const r = await sendDesk(`principals/${agent.principal_id}/rotate`, { mode });
    setBusy(false);
    setRotated(r.ok
      ? `New secret delivered to the agent's secret store (never shown). ${r.previous_valid_until
        ? `The previous one works until ${r.previous_valid_until.slice(11, 16)} UTC.` : "The previous one stopped working now."}`
      : r.reason);
    onChanged?.();
  }

  async function toggle() {
    setBusy(true);
    const verb = suspended ? "restore" : "suspend";
    const r = await sendDesk(`principals/${agent.principal_id}/${verb}`, { reason: `${verb === "suspend" ? "suspended" : "restored"} from the Agents view` });
    setSaid(r.ok ? null : r.reason);
    setBusy(false);
    onChanged?.();
  }

  return (
    <Region id="agent-policy" title="Policy" tip="agents_policy" span={4}>
      <div className="flex flex-wrap items-center gap-2">
        <ValueBadge category="principal" value={agent.status} />
        <Button size="small" variant={suspended ? "primary" : "danger"} onPress={toggle} isDisabled={busy}
          data-principal-action={suspended ? "restore" : "suspend"}>
          {suspended ? "Restore" : "Suspend"}
        </Button>
      </div>
      {said && <div className={styles.sub} role="alert">{said}</div>}
      {/* routine keeps the previous secret for a grace window; compromise needs the agent suspended first */}
      <div className="flex flex-wrap items-center gap-2" id="rotate-secret">
        <Button size="small" onPress={() => rotate("routine")} isDisabled={busy} data-rotate="routine">Rotate secret</Button>
        <Button size="small" variant="danger" onPress={() => rotate("compromise")} isDisabled={busy || !suspended} data-rotate="compromise">
          Rotate: compromised
        </Button>
      </div>
      {rotated && <div className={styles.sub} role="status" id="rotate-message">{rotated}</div>}
      <dl className={styles.dl}>
        <dt>Allow-list</dt>
        <dd className={styles.mono}>{p.allowed_products == null ? "no narrowing" : p.allowed_products.join(", ") || "nothing"}</dd>
        <dt>Rate limit</dt>
        <dd>{p.rate_limit ? `${p.rate_used} of ${p.rate_limit.limit} this minute` : "none (its application's quota only)"}</dd>
        <dt>Grants</dt>
        <dd>
          {p.grants.length ? p.grants.map((g) => (
            <div key={g.grant_id} className="flex flex-wrap items-center gap-1">
              <span className={styles.mono}>{g.product_id}</span> <ValueBadge category="env" value={g.environment} />
              <span className={styles.sub}>{g.used ?? "—"} of {g.limit.toLocaleString("en-GB")} a {g.window}</span>
            </div>
          )) : "sandbox only, under the implicit sandbox entitlement"}
        </dd>
      </dl>
    </Region>
  );
}
