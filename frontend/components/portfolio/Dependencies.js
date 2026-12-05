"use client";

// Source dependencies & data age (bounded table), refreshed every 15 s. Status strips
// may poll (≥ 15 s); the story's live regions use server-sent events instead.
import { useEffect, useState } from "react";
import Link from "next/link";
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import { age, DEP_LABEL } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

const REFRESH_MS = 15000;

const COLUMNS = [
  {
    key: "source",
    header: "Data source",
    cell: (d) => (
      <span style={{ display: "inline-block", minWidth: 220 }}>
        <strong>{d.name}</strong>
        <br />
        <span className={styles.sub}>{d.owner_system}</span>
      </span>
    ),
  },
  { key: "feeds", header: "Feeds", cell: (d) => <span className={styles.sub}>{d.families.join(", ").replaceAll("_", " ")}</span> },
  {
    key: "state",
    header: "State",
    cell: (d) => (
      <span className={styles.badges}>
        <ValueBadge category="dep" value={d.watermark.state} label={DEP_LABEL[d.watermark.state]} />
        {d.within_objective === false && <ValueBadge category="dep" value="stopped" label="over objective" />}
      </span>
    ),
  },
  { key: "age", header: "Data age", align: "right",
    cell: (d) => d.watermark.state === "request_time" ? <span className={styles.sub}>per answer</span> : age(d.watermark.age_ms) },
  { key: "objective", header: "Objective", align: "right", cell: (d) => age(d.objective_watermark_age_ms) },
  { key: "doc", header: "", cell: (d) => <DocButton collection="source_dependencies" docKey={d.dependency_id} label="" /> },
];

export default function Dependencies({ initial }) {
  const [p, setP] = useState(initial);
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const r = await fetch("/api/portfolio", { cache: "no-store" });
        if (r.ok) setP(await r.json());
      } catch {
        /* keep the last good state; the next tick retries */
      }
    }, REFRESH_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <Region
      id="dependencies"
      title="Source dependencies & data age"
      tip="watermark"
      actions={<Link href="/operations">Data-source health →</Link>}
      sub={
        <>
          Each data source the products rely on, and how complete it is right now. Data age measures completeness: it is
          not API speed, and not the time since the last event.
          {p.workspace_error && <> <ValueBadge category="dep" value="unknown" label="status unavailable" /></>}
        </>
      }
      foot="Ingest pauses outside working sessions, so a paused source's data age grows from its last checkpoint: the same signal a lagging feed would give."
      note="Sources not yet connected arrive with the next releases."
    >
      <BoundedTable label="Source dependencies" columns={COLUMNS} rows={p.dependencies} rowKey={(d) => d.dependency_id} />
    </Region>
  );
}
