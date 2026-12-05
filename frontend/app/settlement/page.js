// `/settlement`: who owes what, to whom, per product, for a period, from the usage rollups.
// Read-only. Every figure opens the receipts it was counted from (/settlement/receipts).
import Link from "next/link";
import Settlement from "@/components/settlement/Settlement";
import { backend } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

const PERIODS = new Set(["today", "7d", "month"]);
const hms = (iso) => (iso ? `${iso.slice(0, 10)} ${iso.slice(11, 19)} UTC` : null);

export default async function SettlementPage({ searchParams }) {
  const { period: asked } = await searchParams;
  const period = PERIODS.has(asked) ? asked : "today";
  const v = await backend(`/api/settlement?period=${period}`);
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Settlement</h1>
        <div className={styles.sub}>
          Who owes what, to whom, per product: rolled up from the receipts. Every figure opens the receipts it was counted from.
        </div>
      </div>
      <nav className={styles.selector} aria-label="Period" id="period">
        {Object.entries(v.period.periods).map(([key, label]) => (
          <Link key={key} href={`/settlement?period=${key}`} scroll={false} className={key === period ? styles.on : undefined}
            aria-current={key === period ? "true" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      <div className="flex flex-col gap-1" id="settlement-status">
        <span id="as-of">
          {v.as_of
            ? <>As of <strong>{hms(v.as_of)}</strong>: the usage rollups, rebuilt from the receipts every minute.</>
            : "No usage rollups for this period yet."}
          {v.as_of && v.metering_stale && <> Metering isn&apos;t running, so the figures stop there.</>}
        </span>
        <span id="demo-data" className={styles.sub}>{v.demo_data}</span>
      </div>
      <Settlement v={v} />
    </div>
  );
}
