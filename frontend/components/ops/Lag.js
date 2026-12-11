"use client";

// Lag over time on /ops: range filter, headline tiles, HTML legend, the two
// charts, the assumptions, then the buckets and arrivals tables. Re-read every 10 s.
import { useEffect, useState } from "react";
import Link from "next/link";
import { Badge } from "@via-ds/components/badge";
import Tip from "@/components/Tip";
import Region, { Grid } from "@/components/ui/Region";
import BoundedTable from "@/components/ui/BoundedTable";
import Empty from "@/components/ui/Empty";
import LagCharts from "@/components/ops/LagCharts";
import { PALETTE } from "@/lib/chartPalette";
import { ms } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

const REFRESH_MS = 10000;
const RANGES = ["1h", "24h", "7d"];

const num = (header, key) => ({ key, header, align: "right", cell: (r) => ms(r[key]) });
const BUCKETS = [
  { key: "bucket", header: "Bucket (UTC)", cell: (b) => <span className={styles.mono}>{b.bucket}</span> },
  { key: "n", header: "n", align: "right", cell: (b) => b.n },
  num("p50 panel", "commit_p50"),
  num("p95 panel", "commit_p95"),
  num("p50 receipt", "merge_p50"),
  num("p95 receipt", "merge_p95"),
];
const ARRIVALS = [
  { key: "wall", header: "Arrival (wallTime, UTC)", cell: (p) => <span className={styles.mono}>{p.wall_time}</span> },
  { key: "sub", header: "Subscriber", cell: (p) => p.subscriber_id },
  num("Panel ms", "commit_lag_ms"),
  num("Receipt ms", "merge_lag_ms"),
  {
    key: "flags",
    header: "Flags",
    cell: (p) => (
      <span className={`${styles.badges} ${styles.nowrap}`}>
        {p.cold && <Badge variant="status">cold path</Badge>}
        {p.late && <Badge variant="status">late</Badge>}
        {p.induced_downtime && <Badge variant="status">induced downtime</Badge>}
        {p.source_clock_ahead && <Badge variant="warning">source clock ahead</Badge>}
      </span>
    ),
  },
];

function Tile({ label, tip, warning, children }) {
  return (
    <div className={`${styles.statTile} ${warning ? styles.warningTile : ""}`}>
      <div className={styles.kpiLabel}>
        {label} {tip && <Tip k={tip} />}
      </div>
      <div className={styles.statValue}>{children}</div>
    </div>
  );
}

function Key({ mark, children }) {
  return (
    <span className={styles.legendKey}>
      {mark}
      {children}
    </span>
  );
}

export default function Lag({ initial }) {
  const [lag, setLag] = useState(initial);
  useEffect(() => {
    setLag(initial);
    const timer = setInterval(async () => {
      try {
        const r = await fetch(`/api/lag?range=${initial.range}`, { cache: "no-store" });
        if (r.ok) setLag(await r.json());
      } catch {
        /* keep the last good state; the next tick retries */
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [initial]);

  const h = lag.headline;
  const unit = (s) => <span className={styles.unit}>{s}</span>;
  const line = (color) => <span className={styles.keyLine} style={{ background: color }} />;
  const dot = (style) => <span className={styles.keyDot} style={style} />;

  return (
    <Region id="lag" title="Lag over time" tip="two_clocks"
      sub={<>Source event time to merge, per fact arrival. Every arrival comes from one atomic write <Tip k="one_write" /></>}>
      <nav className={styles.selector} aria-label="Time range">
        {RANGES.map((key) => (
          <Link key={key} href={`/ops?range=${key}`} scroll={false} className={key === lag.range ? styles.on : undefined}
            aria-current={key === lag.range ? "true" : undefined}>
            Last {key}
          </Link>
        ))}
      </nav>

      <div className={styles.statTiles}>
        <Tile label="p50 · panel clock · excl. cold, late, induced">{ms(h.commit_p50)} {unit("ms")}</Tile>
        <Tile label="p95 · panel clock · excl. cold, late, induced">{ms(h.commit_p95)} {unit("ms")}</Tile>
        <Tile label="p50 · receipt clock · excl. cold, late, induced">{ms(h.merge_p50)} {unit("ms")}</Tile>
        <Tile label="p95 · receipt clock · excl. cold, late, induced">{ms(h.merge_p95)} {unit("ms")}</Tile>
        <Tile label="Latest cold path" tip="cold_path">{h.latest_cold ? <>{ms(h.latest_cold.commit_lag_ms)} {unit("ms")}</> : "—"}</Tile>
        <Tile label="Arrivals · late" tip="late">
          {h.n} {unit(`· ${h.late} late · ${h.induced_downtime} induced downtime`)}
        </Tile>
        <Tile label="Source clock ahead" tip="clock_ahead" warning={h.source_clock_ahead > 0}>{h.source_clock_ahead}</Tile>
      </div>

      <div className={styles.legend} aria-label="Legend">
        <Key mark={line(PALETTE.p50)}>p50 per bucket</Key>
        <Key mark={line(PALETTE.p95)}>p95 per bucket</Key>
        <Key mark={dot({ background: PALETTE.point })}>arrival</Key>
        <Key mark={dot({ background: PALETTE.cold })}>cold path</Key>
        <Key mark={dot({ border: `2px solid ${PALETTE.point}`, background: "transparent" })}>late</Key>
        <Key mark={dot({ background: PALETTE.warning })}>source clock ahead (below 0)</Key>
        <Key mark={dot({ background: "transparent", border: `2px solid ${PALETTE.induced}`, borderRadius: 1, transform: "rotate(45deg)" })}>
          induced downtime (harness)
        </Key>
        <span className={`${styles.legendKey} flex items-center gap-1`}>percentiles <Tip k="percentiles" /></span>
      </div>

      <LagCharts data={lag} />

      <ul className={styles.assumptions}>
        <li>
          Panel clock = change-stream <code>wallTime</code> (commit time of the merge) − source <code>event_time</code>. Receipt clock ={" "}
          <code>merge_time</code> (cluster <code>$$NOW</code> in the same write) − <code>event_time</code>. Both cluster clocks; the source
          clock is NTP-synced (skew limit ±250 ms).
        </li>
        <li>
          Percentiles are nearest-rank per {lag.bin} bucket, excluding cold-path, late and induced-downtime arrivals, which are drawn as
          points. Each bucket is drawn as a segment across its window. A cold point is the first arrival after ≥{" "}
          {Math.floor(lag.cold_gap_s / 60)} min without one (a proxy for ingest idle).
        </li>
        <li>
          Arrivals are recorded only while the lag observer runs. Traffic from the propagation test is sequential at about 10
          events/s: a test rate, not a production rate.
        </li>
        <li>Negative lags are shown as they are, never clamped, and labelled &quot;source clock ahead&quot;.</li>
        <li>
          Lag is measured as experienced. Arrivals tagged <em>induced downtime</em> waited out a deliberate processor stop in{" "}
          the propagation test&apos;s resume phase: they are drawn (diamonds) and listed, but excluded from the headline percentiles.
          An untagged stop (an outage) counts in full.
        </li>
      </ul>

      <Grid className="mt-4">
        <div className="col-span-12 lg:col-span-6" id="lag-buckets">
          <h3 className={styles.h3}>Buckets ({lag.buckets.length})</h3>
          {lag.buckets.length ? (
            <BoundedTable label="Buckets" columns={BUCKETS} rows={lag.buckets} rowKey={(b) => b.bucket} />
          ) : (
            <Empty>
              No arrivals in this range. Run <code>make lag-observer</code> and some test traffic.
            </Empty>
          )}
        </div>
        <div className="col-span-12 lg:col-span-6" id="lag-arrivals">
          <h3 className={styles.h3}>Arrivals ({lag.points.length}, newest first)</h3>
          <BoundedTable label="Arrivals" columns={ARRIVALS} rows={[...lag.points].reverse().slice(0, 50)}
            rowKey={(p) => p.event_id} />
        </div>
      </Grid>
    </Region>
  );
}
