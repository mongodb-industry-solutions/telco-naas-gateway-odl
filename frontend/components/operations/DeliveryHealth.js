"use client";

// Operations' delivery health: the last day's deliveries by outcome, the emission service's line (its
// heartbeat), and the latest deliveries. What fails or waits also appears as an exception below.
import BoundedTable from "@/components/ui/BoundedTable";
import ValueBadge from "@/components/ui/ValueBadge";
import Empty from "@/components/ui/Empty";
import Tip from "@/components/Tip";
import styles from "@/components/ui/ui.module.css";

const OUTCOMES = [
  ["acknowledged", "Acknowledged"],
  ["retrying", "Retrying"],
  ["held", "Held for governance"],
  ["suppressed", "Suppressed (not authorized)"],
  ["dead_letter", "Dead letter"],
];

const COLUMNS = [
  { key: "at", header: "Created", cell: (r) => <span className={styles.mono}>{(r.created_at || "").slice(11, 19)}</span> },
  { key: "app", header: "Application", cell: (r) => r.application },
  { key: "product", header: "Product", cell: (r) => r.product },
  { key: "state", header: "Delivery", cell: (r) => <ValueBadge category="delivery" value={r.state} /> },
  { key: "attempts", header: "Callback", cell: (r) => <span className={styles.mono}>{r.attempts.map((s) => s ?? "no answer").join(" → ") || "not sent"}</span> },
];

export default function DeliveryHealth({ h }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2" id="emission-line">
        <ValueBadge category="dep" value={h.emission.running ? "current" : "stopped"} label={h.emission.running ? "emission running" : "emission not running"} />
        <span className={styles.sub}>
          {h.emission.alive_at ? `last seen ${h.emission.alive_at.slice(11, 19)} UTC` : "not seen yet"} <Tip k="emission_service" />
        </span>
      </div>
      <dl className={`${styles.dl} delivery-counts`} style={{ marginTop: 8 }}>
        {OUTCOMES.map(([k, label]) => (
          <div key={k} style={{ display: "contents" }}>
            <dt>{label}</dt>
            <dd data-outcome={k}>{h.counts[k]}</dd>
          </div>
        ))}
      </dl>
      <div className={styles.sub}>Last {h.window_h} h, {h.total} deliver{h.total === 1 ? "y" : "ies"}.</div>
      {h.latest.length ? (
        <BoundedTable label="Latest deliveries" columns={COLUMNS} rows={h.latest} rowKey={(r) => r.delivery_id} />
      ) : (
        <Empty>No delivery yet. Each SIM change on a subscribed line is governed and delivered here, with its receipt.</Empty>
      )}
    </>
  );
}
