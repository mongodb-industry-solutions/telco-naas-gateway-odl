"use client";

// One source's fields on the registry page (Stage 0): treatment, forms, readers, whether data is flowing. An
// opportunity row (exposable, flowing, read by nothing) is tinted and offers "Compose from this field".
import Link from "next/link";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

const COLUMNS = [
  { key: "field", header: "Field", cell: (f) => (
    <span>
      <span className={`${ui.mono} ${ui.fieldName}`}>{f.field_id}</span>
      <div className={ui.sub}>{f.description}</div>
    </span>
  ) },
  { key: "treatment", header: "Treatment", cell: (f) => <ValueBadge category="treatment" value={f.treatment} /> },
  { key: "forms", header: "Leaves as", cell: (f) => (f.exposure_forms || []).join(", ") || "never" },
  { key: "readers", header: "Read by", cell: (f) => (f.readers.length ? f.readers.map((r) => r.name).join(", ") : <span className={ui.sub}>nothing</span>) },
  { key: "flowing", header: "Data", cell: (f) => (
    <span className="field-holding" data-holding={f.holding ? "yes" : "no"}>{f.holding ? "in the records" : "none yet"}</span>
  ) },
  { key: "act", header: "", cell: (f) => (f.opportunity ? (
    <Link href={`/studio/new?field=${encodeURIComponent(f.field_id)}`} className="compose-from" data-field={f.field_id}>
      Compose from this field →
    </Link>
  ) : null) },
];

export default function RegistryTable({ fields }) {
  return (
    <BoundedTable label="Registry fields" columns={COLUMNS} rows={fields} rowKey={(f) => f.field_id}
      rowClassName={(f) => [f.treatment === "restricted" && `${ui.restricted} restricted`, f.opportunity && `${styles.opportunity} opportunity`]
        .filter(Boolean).join(" ")} />
  );
}
