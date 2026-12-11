"use client";

// The receipts behind a Settlement figure, newest first; each opens as the stored document.
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import { money } from "@/components/settlement/fig";
import styles from "@/components/ui/ui.module.css";

export default function ReceiptList({ rows }) {
  if (!rows.length) return <div className={styles.sub}>No receipts.</div>;
  return (
    <BoundedTable label="Receipts" rows={rows} rowKey={(r) => r.receipt_id}
      columns={[
        { key: "at", header: "At (UTC)", cell: (r) => <span className={styles.mono}>{r.at?.slice(0, 19).replace("T", " ")}</span> },
        { key: "receipt", header: "Receipt", cell: (r) => <DocButton collection="receipts" docKey={r.receipt_id} label={r.receipt_id} /> },
        { key: "application", header: "Application", cell: (r) => <span className={styles.mono}>{r.application_id}</span> },
        { key: "product", header: "Product", cell: (r) => <span className={styles.mono}>{r.product_id}</span> },
        { key: "env", header: "Environment", cell: (r) => r.environment },
        { key: "decision", header: "Decision", cell: (r) => (
          <span>{r.decision}{r.reasons.length ? <span className={styles.mono}> {r.reasons.join(", ")}</span> : null}</span>) },
        { key: "rating", header: "Rating", cell: (r) => (
          <span className="flex flex-col">
            <span className={styles.mono}>{r.rating}</span>
            {r.amount != null && <span className={styles.caption}>{money([{ currency: r.currency, amount: r.amount }])}</span>}
          </span>) },
      ]} />
  );
}
