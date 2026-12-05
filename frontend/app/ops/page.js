// `/ops` Diagnostics: the ingest status strip, lag over time on
// two clocks (Chart.js), the narrative subscriber and the dead-letter queue by control. Each region re-reads its
// own /api/* route on the console's cadence (15 s status, 10 s the rest).
import Link from "next/link";
import { Grid } from "@/components/ui/Region";
import Status from "@/components/ops/Status";
import Lag from "@/components/ops/Lag";
import Narrative from "@/components/ops/Narrative";
import Dlq from "@/components/ops/Dlq";
import { backend } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

const RANGES = new Set(["1h", "24h", "7d"]);

export default async function OpsPage({ searchParams }) {
  const { range: asked } = await searchParams;
  const range = RANGES.has(asked) ? asked : "24h";
  const [status, lag, card, dlq] = await Promise.all([
    backend("/api/status"), backend(`/api/lag?range=${range}`), backend("/api/narrative"), backend("/api/dlq"),
  ]);

  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Diagnostics</h1>
        <div className={styles.sub}>
          The technical view for site engineers: per-event lag on two clocks, rejections by control, and the processor&apos;s
          state. <Link href="/operations">← Back to operations</Link>
        </div>
      </div>
      <Grid>
        <Status initial={status} />
        <Lag key={range} initial={lag} />
        <Narrative initial={card} />
        <Dlq initial={dlq} />
      </Grid>
    </div>
  );
}
