"use client";

// Watch Gateway Traffic Live (its rows are polled by AppLive): the
// application's receipts (bounded) and, below the table, what the selected one records beyond its five dimensions
// (GET /api/trace/{id}, as recorded, never reconstructed). The selection, the receipt in the URL (?receipt=), lives in
// AppLive, so a single event selects its row here while this tile is minimized, and the right rail shows its five
// dimensions.
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import Empty from "@/components/ui/Empty";
import { Evidence } from "@/components/workspace/Trace";
import { useLive } from "@/components/workspace/live";
import styles from "@/components/ui/ui.module.css";

const COLUMNS = [
  { key: "ts", header: "Time (UTC)", cell: (r) => <span className={`${styles.mono} ${styles.nowrap}`}>{r.ts ? r.ts.slice(11, 19) : "—"}</span> },
  { key: "output", header: "Output", cell: (r) => (
    <span>
      <span className={styles.mono}>{r.output_id}</span>
      <div className={styles.sub}>{r.event ? `action · ${r.event.replaceAll("_", " ").toLowerCase()}` : r.kind}</div>
      {r.principal && <div className={`${styles.sub} ${styles.mono}`}>{r.principal}{r.traffic === "fleet" ? " · fleet" : ""}</div>}
    </span>) },
  { key: "product", header: "Product", cell: (r) => r.product },
  { key: "auth", header: "Authorization", cell: (r) => <ValueBadge category="auth" value={r.authorization} /> },
  { key: "ready", header: "Readiness", cell: (r) => <ValueBadge category="ready" value={r.readiness} /> },
  { key: "result", header: "Result", cell: (r) => <ValueBadge category="result" value={r.result} /> },
  { key: "transport", header: "Transport", cell: (r) => <ValueBadge category="transport" value={r.transport} /> },
  { key: "rating", header: "Rating", cell: (r) => <ValueBadge category="rating" value={r.rating} /> },
];

export default function Runtime({ rows }) {
  const { selected, select, trace } = useLive();

  if (!rows.length) {
    return (
      <Empty>
        Calls and deliveries appear here as this application uses its products, each with its receipt: who was allowed, how
        fresh the data was, what was answered, whether it arrived, and what it costs. Run a single event, or Simulate
        requests.
      </Empty>
    );
  }
  return (
    <>
      <BoundedTable label="Runtime activity" columns={COLUMNS} rows={rows} rowKey={(r) => r.receipt_id} onSelect={(r) => select(r.receipt_id)} selectedKey={selected} />
      <div className={`${styles.panel} detail-panel`} id="trace-detail" aria-live="polite">
        {trace ? <Evidence t={trace} /> : (
          <div className={styles.sub}>
            Select a row to see its evidence: the five dimensions (authorization, readiness, result, transport and rating) are in
            the panel beside the request. They are recorded together, in the same operation as the decision, and never updated.
          </div>
        )}
      </div>
    </>
  );
}
