"use client";

// The subscriber view's live regions. An EventSource on /events?subscriber=<hash> (forwarded by Next to the
// backend, whose change stream watches this record) delivers a `fact` message per change; each one re-reads
// /api/subscriber/<hash> and highlights the new SIM-change row for 3 s. No polling for the story.
import { useEffect, useRef, useState } from "react";
import Region, { Grid } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import Empty from "@/components/ui/Empty";
import DocButton from "@/components/ui/DocButton";
import { age, DEP_LABEL } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

const FLASH_MS = 3000;
const t23 = (s) => (s ? s.slice(0, 23).replace("T", " ") : "—");

export default function LiveFacts({ initial, head }) {
  const [s, setS] = useState(initial);
  const [live, setLive] = useState(false);
  const [flash, setFlash] = useState(null);
  const timer = useRef(null);

  useEffect(() => {
    const source = new EventSource(`/events?subscriber=${encodeURIComponent(initial.msisdn_hash)}`);
    source.addEventListener("ready", () => setLive(true));
    source.addEventListener("fact", async (e) => {
      let eventId = null;
      try {
        eventId = JSON.parse(e.data).event_id;
      } catch {
        /* a message without a body still means the record changed */
      }
      const r = await fetch(`/api/subscriber/${encodeURIComponent(initial.msisdn_hash)}`, { cache: "no-store" });
      if (r.ok) setS(await r.json());
      setFlash(eventId);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setFlash(null), FLASH_MS);
    });
    source.onerror = () => setLive(false);
    return () => {
      source.close();
      clearTimeout(timer.current);
    };
  }, [initial.msisdn_hash]);

  const familyColumns = [
    { key: "family", header: "Family", cell: (f) => f.label },
    { key: "as_of", header: "As-of (source time, UTC)", cell: (f) => <span className={`${styles.mono} ${styles.nowrap}`}>{t23(f.as_of)}</span> },
    { key: "merge", header: "Merged (cluster time, UTC)", cell: (f) => <span className={`${styles.mono} ${styles.nowrap}`}>{t23(f.merge_time)}</span> },
    { key: "lag", header: "Source lag", align: "right", cell: (f) => (f.source_lag_ms == null ? "—" : `${f.source_lag_ms.toLocaleString("en-GB")} ms`) },
    { key: "source", header: "Source", cell: (f) => f.dependency || "—" },
    {
      key: "state",
      header: "Source state",
      cell: (f) => (
        <span className="flex flex-wrap items-center gap-1">
          <ValueBadge category="dep" value={f.watermark} label={DEP_LABEL[f.watermark]} />
          {f.watermark_age_ms != null && f.watermark !== "current" && <span className={styles.sub}>data age {age(f.watermark_age_ms)}</span>}
        </span>
      ),
    },
  ];
  const changeColumns = [
    { key: "ts", header: "Source time (UTC)", cell: (c) => <span className={`${styles.mono} ${styles.nowrap}`}>{t23(c.ts)}</span> },
    { key: "channel", header: "Channel", cell: (c) => c.channel || "—" },
    { key: "event", header: "Event", cell: (c) => <span className={`${styles.mono} ${styles.sub}`}>{(c.event_id || "").slice(0, 22)}…</span> },
  ];
  const basisColumns = [
    { key: "purpose", header: "Purpose", cell: (b) => b.purpose },
    { key: "basis", header: "Basis", cell: (b) => b.basis },
    { key: "status", header: "Status", cell: (b) => b.status },
    { key: "version", header: "Version", cell: (b) => <span className={styles.mono}>{b.version || "—"}</span> },
    { key: "since", header: "Since (UTC)", cell: (b) => <span className={`${styles.mono} ${styles.nowrap}`}>{(b.ts || "—").slice(0, 19).replace("T", " ")}</span> },
  ];
  const receiptColumns = [
    { key: "ts", header: "Time (UTC)", cell: (r) => <span className={styles.mono}>{r.ts ? r.ts.slice(11, 19) : "—"}</span> },
    { key: "product", header: "Product", cell: (r) => r.product },
    { key: "app", header: "Application", cell: (r) => <a href={`/app/${r.application_id}`}>{r.application_id}</a> },
    { key: "auth", header: "Authorization", cell: (r) => <ValueBadge category="auth" value={r.authorization} /> },
    { key: "transport", header: "Transport", cell: (r) => <ValueBadge category="transport" value={r.transport} /> },
  ];

  return (
    <>
      <div className={styles.pageHead}>
        <h1 className="flex items-center gap-2">
          {s.persona ? `${s.persona}'s line` : `Subscriber ${s.subscriber_id}`}
          <span className={`${styles.liveDot} ${live ? styles.on : ""}`} id="live-state" data-state={live ? "on" : "off"} title="Live updates">● live</span>
        </h1>
        {head}
      </div>

      <div id="facts" className="flex flex-col gap-4">
        <Grid>
          <Region id="identity" span={6} title="Identity: number at the edge, hash in the store" tip="edge_vs_store"
            actions={<DocButton collection="subscriber_facts" docKey={s.msisdn_hash} label="Fact record" />}>
            <div className={styles.kv}>
              <div>
                <span className={styles.factLabel}>Number (at the edge)</span>
                <strong className={styles.mono}>{s.number || "not shown: numbers live at the edge"}</strong>
                {s.number && <span className={styles.sub}>synthetic, Ofcom drama range</span>}
              </div>
              <div>
                <span className={styles.factLabel}>Record</span>
                <strong className={styles.mono}>{s.subscriber_id}</strong>
              </div>
              <div>
                <span className={styles.factLabel}>msisdn_hash (in the store)</span>
                <strong className={styles.mono}>{s.msisdn_hash}</strong>
              </div>
              <div>
                <span className={styles.factLabel}>Current ICCID hash</span>
                <strong className={styles.mono}>{s.current_iccid_hash || "—"}</strong>
              </div>
            </div>
          </Region>
          <Region id="legal-basis" span={6} title="Legal basis per purpose" tip="legal_basis">
            {s.legal_basis.length ? (
              <BoundedTable label="Legal basis per purpose" columns={basisColumns} rows={s.legal_basis} rowKey={(b) => b.purpose} />
            ) : (
              <Empty>No legal basis is recorded for this subscriber, so no product answers about them.</Empty>
            )}
          </Region>
        </Grid>

        <Region id="families" title="Fact families" tip="watermark"
          sub="Each family carries its own source time (as-of) and the cluster time it was merged. Data age is its source's watermark, never a median.">
          <BoundedTable label="Fact families" columns={familyColumns} rows={s.families} rowKey={(f) => f.family} />
        </Region>

        <Grid>
          <Region id="sim-changes" span={6} title={`SIM changes (${s.sim_changes_total}, newest first)`} tip="one_write">
            {s.sim_changes.length ? (
              <BoundedTable label="SIM changes" columns={changeColumns} rows={s.sim_changes} rowKey={(c) => c.event_id}
                rowClassName={(c) => (c.event_id === flash ? `${styles.flash} flash` : "")} />
            ) : (
              <Empty>No SIM change has been recorded for this number in the 100-day window.</Empty>
            )}
          </Region>
          <Region id="receipts" span={6} title="Answers and deliveries about this subscriber" tip="trace_dimensions">
            {s.receipts.length ? (
              <BoundedTable label="Receipts about this subscriber" columns={receiptColumns} rows={s.receipts} rowKey={(r) => r.receipt_id} />
            ) : (
              <Empty>
                Every answer and delivery about this subscriber appears here, each with its receipt.
              </Empty>
            )}
          </Region>
        </Grid>
      </div>
    </>
  );
}
