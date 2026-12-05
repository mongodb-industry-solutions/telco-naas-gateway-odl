"use client";

// Every error code a product may return, as a bounded table: the CAMARA operation's codes per HTTP status, read
// from the imported spec, then the codes the product itself declares (products.extension_errors), marked. A refusal's
// reason never appears here: it lives on the receipt. A product may declare two codes for one status (429
// QUOTA_EXCEEDED and TOO_MANY_REQUESTS), so the codes are part of the key.
import BoundedTable from "@/components/ui/BoundedTable";
import styles from "@/components/ui/ui.module.css";

const COLUMNS = [
  { key: "status", header: "HTTP", cell: (e) => <span className={styles.mono}>{e.status}</span> },
  { key: "codes", header: "Codes", cell: (e) => <span className={styles.mono}>{e.codes.join(", ")}</span> },
  {
    key: "source",
    header: "Declared by",
    cell: (e) => e.source === "product"
      ? <span title={e.meaning} className={styles.extTag}>this product{e.since_release ? ` · ${e.since_release}` : ""}</span>
      : e.source === "generated" ? "generated contract" : "CAMARA spec",
  },
];

export default function WireErrors({ errors }) {
  return <BoundedTable label="Declared errors" columns={COLUMNS} rows={errors} rowKey={(e) => `${e.status}-${e.source}-${e.codes.join("+")}`} />;
}
