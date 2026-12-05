"use client";

// The dead-letter queue by control on /ops: a tile per control, the recent
// rejections in a bounded table, and the selected entry's envelope in a panel below it (never inline). Re-read every
// 10 s while nothing is selected, as the console's region was.
import { useEffect, useState } from "react";
import { Badge } from "@via-ds/components/badge";
import { Button } from "@via-ds/components/button";
import { CopyButton } from "@via-ds/components/copyable";
import Tip from "@/components/Tip";
import Region from "@/components/ui/Region";
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import styles from "@/components/ui/ui.module.css";

const REFRESH_MS = 10000;
const CHECK_TIP = { envelope: "check_envelope", known_subscriber: "check_known_subscriber", projection: "check_projection" };

const COLUMNS = [
  {
    key: "when",
    header: "When (UTC)",
    cell: (r) => (
      // time over date: VIA's roomier cells leave the half-width card no space for both on one line
      <span className={`${styles.mono} ${styles.nowrap}`} title={r.dlq_time}>
        {(r.dlq_time || "").slice(11, 19)}
        <br />
        <span className={styles.sub}>{(r.dlq_time || "").slice(0, 10)}</span>
      </span>
    ),
  },
  { key: "check", header: "Control", cell: (r) => <Badge variant="warning">{r.check || "—"}</Badge> },
  { key: "offset", header: "Offset", cell: (r) => <span className={styles.mono} title={`${r.topic} partition ${r.partition}`}>p{r.partition}@{r.offset}</span> },
  {
    key: "event",
    header: "Event",
    cell: (r) => <span className={`${styles.mono} ${styles.sub}`} style={{ display: "inline-block", minWidth: 180, overflowWrap: "anywhere" }}>{r.event_id || "(no event_id)"} · v{r.schema_version || "—"}</span>,
  },
];

function Entry({ id }) {
  const [state, setState] = useState({ id: null });
  useEffect(() => {
    let live = true;
    fetch(`/api/dlq/entry?id=${encodeURIComponent(id)}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((r) => live && setState({ id, r }))
      .catch(() => live && setState({ id, r: null }));
    return () => {
      live = false;
    };
  }, [id]);
  if (state.id !== id) return <div className={styles.sub}>Reading the entry…</div>;
  const r = state.r;
  if (!r) return <div className={styles.sub}>That entry is no longer in the dead-letter queue.</div>;
  return (
    <>
      <div className={styles.regionHead}>
        <h3 className={styles.h3}>
          {r.check || "unlabelled"} · <span className={styles.mono}>{r.topic} p{r.partition}@{r.offset}</span>
        </h3>
        <DocButton collection="ingest_dlq" docKey={r.id} />
      </div>
      <div>
        {r.reason} <span className={styles.sub}>({r.operator}, {r.dlq_time})</span>
      </div>
      <div className={`${styles.code} mt-2`}>
        <div className={styles.codeTop}>
          <span>Envelope at the failing stage</span>
          <CopyButton copyText={r.envelope}>
            <Button size="small">Copy</Button>
          </CopyButton>
        </div>
        <pre>{r.envelope}</pre>
      </div>
    </>
  );
}

export default function Dlq({ initial }) {
  const [dlq, setDlq] = useState(initial);
  const [selected, setSelected] = useState(null);
  useEffect(() => {
    if (selected) return undefined; // a selected row holds the region still, as in the console
    const timer = setInterval(async () => {
      try {
        const r = await fetch("/api/dlq", { cache: "no-store" });
        if (r.ok) setDlq(await r.json());
      } catch {
        /* keep the last good state; the next tick retries */
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [selected]);

  return (
    <Region id="dlq" title="Dead-letter queue by control" tip="dlq" span={6}
      sub={<>{dlq.total} rejected events in <code>ingest_dlq</code>. Each names the control that stopped it. Select a row for the offending envelope.</>}>
      <div className={styles.statTiles}>
        {dlq.by_check.length ? (
          dlq.by_check.map((b) => (
            <div key={b.check} className={styles.statTile}>
              <div className={styles.kpiLabel}>
                {b.check} {CHECK_TIP[b.check] && <Tip k={CHECK_TIP[b.check]} />}
              </div>
              <div className={styles.statValue}>{b.n}</div>
            </div>
          ))
        ) : (
          <div className={styles.statTile}>
            <div className={styles.kpiLabel}>No rejections</div>
            <div className={styles.statValue}>0</div>
          </div>
        )}
      </div>
      <BoundedTable label="Dead-letter queue" columns={COLUMNS} rows={dlq.recent} rowKey={(r) => r.id}
        onSelect={(r) => setSelected(r.id)} selectedKey={selected} />
      <div className={`${styles.panel} dlq-entry`} id="dlq-entry">
        {selected ? <Entry id={selected} /> : (
          <div className={styles.sub}>Select a rejected event to see its reason and the envelope as it was at the failing stage.</div>
        )}
      </div>
    </Region>
  );
}
