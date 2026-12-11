"use client";

// The narrative subscriber on /ops: the number at the edge beside the hash in
// the store, the sim_changes clocks, legal basis per purpose and the SIM-change timeline. Re-read every 10 s.
import { useEffect, useState } from "react";
import { Badge } from "@via-ds/components/badge";
import Tip from "@/components/Tip";
import Region from "@/components/ui/Region";
import BoundedTable from "@/components/ui/BoundedTable";
import Empty from "@/components/ui/Empty";
import DocButton from "@/components/ui/DocButton";
import { ms } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

const REFRESH_MS = 10000;

const LEGAL_BASIS = [
  { key: "purpose", header: "Purpose", cell: (lb) => <span className={styles.mono}>{lb.purpose}</span> },
  { key: "basis", header: "Basis", cell: (lb) => lb.basis },
  { key: "status", header: "Status", cell: (lb) => <Badge variant={lb.status === "granted" ? "success" : "error"}>{lb.status}</Badge> },
  { key: "version", header: "Version", cell: (lb) => <span className={styles.mono}>{lb.version}</span> },
  { key: "since", header: "Since (UTC)", cell: (lb) => <span className={styles.mono} title={lb.ts}>{(lb.ts || "").slice(0, 10)}</span> },
];

export default function Narrative({ initial }) {
  const [card, setCard] = useState(initial);
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const r = await fetch("/api/narrative", { cache: "no-store" });
        if (r.ok) setCard(await r.json());
      } catch {
        /* keep the last good state; the next tick retries */
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <Region id="narrative" title={`Narrative subscriber · ${card.subscriber_id}`} tip="fact_record" span={6}
      actions={card.msisdn_hash && <DocButton collection="subscriber_facts" docKey={card.msisdn_hash} label="Fact record" />}>
      <dl className={styles.dl}>
        <dt className="flex items-center gap-1">Number at the edge <Tip k="edge_vs_store" /></dt>
        <dd className={styles.mono}>
          {card.number} <span className={styles.sub}>(synthetic, Ofcom drama range)</span>
        </dd>
        <dt>Hash in the store</dt>
        <dd className={styles.mono}>{card.msisdn_hash || "—"}</dd>
        <dt>Current ICCID hash</dt>
        <dd className={styles.mono}>{card.current_iccid_hash || "—"}</dd>
        <dt>as_of · sim_changes</dt>
        <dd className={styles.mono}>{card.as_of || "—"}</dd>
        <dt>merge_time · sim_changes</dt>
        <dd className={styles.mono}>{card.merge_time || "—"}</dd>
        <dt>source_lag_ms</dt>
        <dd>
          {ms(card.source_lag_ms)}
          {card.source_lag_ms != null && card.source_lag_ms < 0 && <> <Badge variant="warning">source clock ahead</Badge></>}{" "}
          <span className={styles.sub}>merge_time − as_of: what a receipt will record</span>
        </dd>
      </dl>

      <div className={`${styles.titleRow} mt-2`}>
        <h3 className={styles.h3}>Legal basis per purpose</h3>
        <Tip k="legal_basis" />
      </div>
      {card.legal_basis.length ? (
        <BoundedTable label="Legal basis per purpose" columns={LEGAL_BASIS} rows={card.legal_basis} rowKey={(lb) => lb.purpose} />
      ) : (
        <Empty>No legal basis on record.</Empty>
      )}

      <div className={`${styles.titleRow} mt-2`}>
        <h3 className={styles.h3}>SIM changes, newest first</h3>
        <Tip k="projection" />
      </div>
      <ol className={styles.timeline}>
        {card.sim_changes.length ? (
          card.sim_changes.map((c) => (
            <li key={c.event_id}>
              <span className={styles.mono}>{c.ts}</span> · {c.channel} · via {c.via}
              <br />
              <span className={`${styles.sub} ${styles.mono}`}>{c.event_id}</span>
            </li>
          ))
        ) : (
          <li>No SIM changes in the window yet.</li>
        )}
      </ol>
    </Region>
  );
}
