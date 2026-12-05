"use client";

// The fleet, one row per agent: who, under which application, its door, its state, its policy at a glance
// and what its own calls did in the last minutes. Selecting a row opens the agent below (never inline).
import BoundedTable from "@/components/ui/BoundedTable";
import ValueBadge from "@/components/ui/ValueBadge";
import styles from "@/components/ui/ui.module.css";

const purpose = (p) => (p || "").replace("dpv:", "").replace(/([a-z])([A-Z])/g, "$1 $2");

const COLUMNS = [
  { key: "agent", header: "Agent", cell: (a) => (
    <div>
      <strong>{a.name}</strong>
      <div className={`${styles.sub} ${styles.mono}`}>{a.principal_id}</div>
    </div>
  ) },
  { key: "application", header: "Application", cell: (a) => (
    <div>
      {a.identity.application}
      <div className={styles.sub}>{a.identity.organisation}{a.identity.partner ? ` · via ${a.identity.partner}` : ""}</div>
    </div>
  ) },
  { key: "purpose", header: "Purpose", cell: (a) => a.identity.purposes.map(purpose).join(", ") },
  { key: "door", header: "Door", cell: (a) => (a.identity.interface ? <ValueBadge category="interface" value={a.identity.interface} label={a.identity.interface.toUpperCase()} /> : <span className={styles.sub}>its own</span>) },
  { key: "status", header: "Status", cell: (a) => <ValueBadge category="principal" value={a.status} /> },
  { key: "allowed", header: "Allow-list", cell: (a) => <span className={styles.mono}>{(a.policy.allowed_products || []).join(", ") || "nothing"}</span> },
  { key: "rate", header: "This minute", align: "right", cell: (a) => (a.policy.rate_limit ? `${a.policy.rate_used} / ${a.policy.rate_limit.limit}` : "—") },
  { key: "calls", header: "Calls (15 min)", align: "right", cell: (a) => {
    const o = a.observability;
    return (
      <span className="nowrap">
        {o.answered} answered{o.refused ? <> · <strong>{o.refused} refused</strong></> : null}
      </span>
    );
  } },
];

export default function FleetTable({ agents, selected, onSelect }) {
  return (
    <BoundedTable label="Agents" columns={COLUMNS} rows={agents} rowKey={(a) => a.principal_id} selectedKey={selected} onSelect={onSelect} />
  );
}
