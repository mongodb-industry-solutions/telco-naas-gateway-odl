"use client";

// Observability (IPOE): the agent's own calls, from the receipts by principal, newest first. Refused calls show the
// reason the receipt records; the wire said only PERMISSION_DENIED.
import Region from "@/components/ui/Region";
import BoundedTable from "@/components/ui/BoundedTable";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import Empty from "@/components/ui/Empty";
import styles from "@/components/ui/ui.module.css";

const COLUMNS = [
  { key: "at", header: "At (UTC)", cell: (r) => <span className={styles.mono}>{r.at?.slice(11, 19)}</span> },
  { key: "door", header: "Door", cell: (r) => (
    <span className="flex flex-wrap items-center gap-1">
      {r.interface && <ValueBadge category="interface" value={r.interface} label={r.interface.toUpperCase()} />}
      <span className={styles.mono}>{r.tool || r.product_id}</span>
    </span>
  ) },
  { key: "env", header: "Environment", cell: (r) => <ValueBadge category="env" value={r.environment} /> },
  { key: "decision", header: "Decision", cell: (r) => (
    <span className="flex flex-wrap items-center gap-1">
      <ValueBadge category="auth" value={r.decision} />
      {r.reasons.length > 0 && <span className={styles.mono}>{r.reasons.join(", ")}</span>}
    </span>
  ) },
  { key: "http", header: "HTTP", align: "right", cell: (r) => r.http_status ?? "—" },
  { key: "receipt", header: "Receipt", cell: (r) => <DocButton collection="receipts" docKey={r.receipt_id} label="" /> },
];

export default function CallFeed({ agent }) {
  const o = agent.observability;
  const reasons = Object.entries(o.reasons).map(([k, n]) => `${k} ${n}`).join(" · ");
  return (
    <Region id="agent-calls" title="Its own calls" tip="agents_observability"
      sub={`${o.calls} in the last ${o.window_min} minutes: ${o.answered} answered, ${o.refused} refused${reasons ? ` (${reasons})` : ""}.`}>
      {agent.recent.length ? (
        <BoundedTable label="Its own calls" columns={COLUMNS} rows={agent.recent} rowKey={(r) => r.receipt_id}
          rowClassName={(r) => (r.decision === "DENY" ? "refused" : undefined)} />
      ) : (
        <Empty>No calls in the last {o.window_min} minutes. The fleet calls while this page is open; or use Call now.</Empty>
      )}
    </Region>
  );
}
