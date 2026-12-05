"use client";

// Exceptions on /operations: one bounded table row per exception, with state
// against its objective, the products it affects, the owner (deep link into the owning system) and the next action.
import Tip from "@/components/Tip";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import { BuildNote } from "@/lib/buildNotes";
import styles from "@/components/ui/ui.module.css";

const COLUMNS = [
  {
    key: "exception",
    header: "Exception",
    cell: (e) => (
      <span style={{ display: "inline-block", minWidth: 260 }}>
        <ValueBadge category="kind" value={e.kind} label={e.kind === "operational" ? "operations" : "workflow"} />{" "}
        <strong>{e.title}</strong> <span className={styles.inlineTip}><Tip k={`exc_${e.type}`} /></span>
        {e.since && (
          <>
            <br />
            <span className={styles.sub}>since {e.since.slice(0, 16).replace("T", " ")} UTC</span>
          </>
        )}
      </span>
    ),
  },
  {
    key: "state",
    header: "State vs objective",
    cell: (e) => (
      <>
        <strong>{e.state}</strong>
        <br />
        <span className={styles.sub}>objective {e.objective}</span>
      </>
    ),
  },
  { key: "affects", header: "Affects", cell: (e) => <span className={styles.sub}>{e.affected?.products?.join(", ") || e.affected?.dependency || "—"}</span> },
  { key: "owner", header: "Owner", cell: (e) => <a href={e.owner.link}>{e.owner.system}</a> },
  {
    key: "next",
    header: "Next action",
    cell: (e) => (
      <>
        <a href={e.next_action.route}>{e.next_action.label} →</a>
        <BuildNote block>{e.note}</BuildNote>
      </>
    ),
  },
];

export default function ExceptionsTable({ rows }) {
  return <BoundedTable label="Exceptions" columns={COLUMNS} rows={rows} rowKey={(e) => `${e.type}:${e.title}:${e.since || ""}`} />;
}
