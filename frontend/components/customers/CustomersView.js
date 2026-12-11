"use client";

// Customers and applications: one tile per customer application (organisation, application,
// channel, its agents with their pace, its products by environment) and, beside the tiles, the latest fleet receipts
// across all applications, polled every 2 s while the page is visible. Reading the runtime also reads the fleet's
// status, which is what keeps its agents calling (they call only while watched). Run the fleet starts here.
// The tiles are the applications the face shows (lib/const/face.js); the other three answer by URL.
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Region, { Grid, spanClass } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import Empty from "@/components/ui/Empty";
import RunFleet from "@/components/agents/RunFleet";
import { CUSTOMERS } from "@/lib/const/content";
import { faceApplications } from "@/lib/const/face";
import styles from "@/components/ui/ui.module.css";

// under uvicorn's 5 s keep-alive (lib/feeds.js)
const POLL_MS = 2000;
const ENVIRONMENTS = [["sandbox", "Sandbox"], ["preproduction", "Preproduction"], ["production", "Production"]];

const COLUMNS = [
  { key: "ts", header: "Time (UTC)", cell: (r) => <span className={`${styles.mono} ${styles.nowrap}`}>{r.ts ? r.ts.slice(11, 19) : "—"}</span> },
  { key: "agent", header: "Agent · application", cell: (r) => (
    <span>{r.agent}<div className={styles.sub}><Link href={`/app/${r.application_id}?env=${r.environment}&receipt=${r.receipt_id}`}>{r.application}</Link></div></span>) },
  { key: "product", header: "Product", cell: (r) => r.product },
  { key: "decision", header: "Decision", cell: (r) => (
    <span><ValueBadge category="auth" value={r.decision} />{r.reason && <div className={styles.sub}>{r.reason}</div>}</span>) },
  { key: "doc", header: "", cell: (r) => <DocButton collection="receipts" docKey={r.receipt_id} label="" /> },
];

function channelLabel(t) {
  return t.channel === "via_partner" ? `via ${t.partner}` : CUSTOMERS.channel[t.channel] || t.channel;
}

function pace(a) {
  return a.pace_s ? `every ${a.pace_s} s` : "on request";
}

function Tile({ t }) {
  return (
    <div className={`${styles.tile} customer-tile`} data-application={t.application_id}>
      <div className={styles.kpiLabel}>{t.organisation}</div>
      <div className={styles.tileName}>
        <Link href={`/app/${t.application_id}`}>{t.application} →</Link>
      </div>
      <div className={styles.sub}>channel · <strong>{channelLabel(t)}</strong></div>
      <div className={styles.sub}>
        Agents:{" "}
        {t.agents.map((a, i) => (
          <span key={a.principal_id} className="customer-agent" data-agent={a.principal_id}>
            {i > 0 && "; "}{a.name} · {pace(a)}
            {a.status && a.status !== "active" && <> <ValueBadge category="principal" value={a.status} /></>}
          </span>
        ))}
      </div>
      <div className={styles.sub}>
        Products:{" "}
        {ENVIRONMENTS.map(([env, label]) => t.products_by_environment[env].length > 0 && (
          <span key={env} data-environment={env}>{label}: {t.products_by_environment[env].join(", ")}. </span>
        ))}
      </div>
    </div>
  );
}

export default function CustomersView({ customers, initial }) {
  const [v, setV] = useState(initial);

  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/customers/runtime", { cache: "no-store" });
      if (r.ok) setV(await r.json());
    } catch {
      // the backend is down: the shell says so; keep the last rows
    }
  }, []);

  useEffect(() => {
    const timer = setInterval(() => document.visibilityState === "visible" && load(), POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className={styles.sub}>{v.fleet?.reachable ? <ValueBadge category="dep" value="current" label="fleet calling" /> : <>The agent fleet isn&apos;t running: start it with make dashboard.</>}</div>
        <RunFleet fleet={v.fleet} onStarted={load} />
      </div>
      <Grid id="customers-grid">
        <div className={`${spanClass(7)} grid grid-cols-1 gap-4 md:grid-cols-2 content-start`} id="customer-tiles">
          {faceApplications(customers).map((t) => <Tile key={t.application_id} t={t} />)}
        </div>
        <Region id="runtime-all" span={5} title={CUSTOMERS.runtime}>
          {v.runtime.length ? (
            <div className={styles.scrollBoxTall}>
              <BoundedTable label="Runtime activity, all agents" columns={COLUMNS} rows={v.runtime} rowKey={(r) => r.receipt_id} />
            </div>
          ) : (
            <Empty>Run the fleet and the agents&apos; calls appear here, each with its receipt.</Empty>
          )}
        </Region>
      </Grid>
    </>
  );
}
