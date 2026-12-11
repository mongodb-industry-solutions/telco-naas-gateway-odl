"use client";

// Component ownership: for each part of an operator's estate, whether the gateway
// leaves it alone, sits beside it, replaces it or introduces it. Rows come from public/architecture/component-ownership.json.
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import styles from "@/components/ui/ui.module.css";

const COLUMNS = [
  { key: "component", header: "Component", cell: (r) => <strong>{r.component}</strong> },
  { key: "typical", header: "Typically", cell: (r) => <span className={styles.sub}>{r.typical}</span> },
  { key: "stance", header: "Stance", cell: (r) => <ValueBadge category="stance" value={r.stance} label={r.stance} /> },
  { key: "how", header: "How", cell: (r) => r.how },
];

export default function OwnershipTable({ rows }) {
  return <BoundedTable label="Component ownership" columns={COLUMNS} rows={rows} rowKey={(r) => r.component} />;
}
