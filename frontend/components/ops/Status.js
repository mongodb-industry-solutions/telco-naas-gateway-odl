"use client";

// The ingest status strip on /ops: processor state, message counts, Kafka offset
// lag, deployed pipeline against the repo, lag observer, seeded records and pre-images. Re-read every 15 s.
import { useEffect, useState } from "react";
import { Badge } from "@via-ds/components/badge";
import Tip from "@/components/Tip";
import { Card } from "@via-ds/components/card";
import styles from "@/components/ui/ui.module.css";

const REFRESH_MS = 15000;
const dash = (v) => (v === null || v === undefined ? "—" : v);

function Item({ label, tip, children }) {
  return (
    <span className={styles.stripItem}>
      <span className={styles.stripLabel}>
        {label} {tip && <Tip k={tip} />}
      </span>
      {children}
    </span>
  );
}

export default function Status({ initial }) {
  const [status, setStatus] = useState(initial);
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const r = await fetch("/api/status", { cache: "no-store" });
        if (r.ok) setStatus(await r.json());
      } catch {
        /* keep the last good state; the next tick retries */
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, []);

  const w = status.workspace;
  return (
    <Card id="status" className={`${styles.region} col-span-12`}>
      <div className={styles.strip} aria-label="Ingest status">
        <Item label="Processor">
          <span className={styles.mono}>{status.processor}</span>
          {w.error ? <Badge variant="error">unreachable</Badge>
            : w.state === "STARTED" ? <Badge variant="success">STARTED</Badge>
            : <Badge variant="warning">{w.state || "absent"}</Badge>}
          {w.tier && <span className={styles.sub}>{w.tier}</span>}
        </Item>
        <Item label="in / out / DLQ">{dash(w.inputMessageCount)} / {dash(w.outputMessageCount)} / {dash(w.dlqMessageCount)}</Item>
        <Item label="Kafka offset lag">{dash(w.kafkaTotalOffsetLag)}</Item>
        <Item label="Pipeline" tip="status_pipeline">
          <span className={styles.mono}>{status.deployed_sha || "—"}</span>
          {status.matches_repo ? <Badge variant="success">matches repo</Badge> : <Badge variant="warning">repo has {status.repo_sha}</Badge>}
          <span className={styles.sub}>{status.deployed_commit || ""}</span>
        </Item>
        <Item label="Lag observer">
          {status.observer_idle_s == null ? "never ran"
            : status.observer_idle_s < 60 ? <Badge variant="success">active</Badge>
            : `last active ${Math.floor(status.observer_idle_s / 60)} min ago`}
        </Item>
        <Item label="Seeded records">{status.seeded.toLocaleString("en-US")}</Item>
        <Item label="Pre-images" tip="status_images">
          {status.pre_images ? <Badge variant="success">on</Badge> : <Badge variant="error">off</Badge>}
          <span className={styles.sub}>oplog window {status.oplog_window_h} h · {status.preimages_kb} KB</span>
        </Item>
      </div>
      {w.error && <div className={styles.sub}>Workspace: {w.error}</div>}
    </Card>
  );
}
