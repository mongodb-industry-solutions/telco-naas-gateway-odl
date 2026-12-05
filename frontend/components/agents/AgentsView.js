"use client";

// The Agents view: the fleet table, then the selected agent by pillar. Reusable pieces, one per pillar
// (FleetTable, IdentityCard, PolicyCard, CallFeed, EvidenceCard) plus CallNow. Polls /api/agents every 2 s: that read
// is also what keeps the fleet calling (it calls only while watched), so suspension shows within seconds. Run the fleet
// is on Customers and applications.
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import Region, { Grid } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import FleetTable from "@/components/agents/FleetTable";
import IdentityCard from "@/components/agents/IdentityCard";
import PolicyCard from "@/components/agents/PolicyCard";
import CallFeed from "@/components/agents/CallFeed";
import EvidenceCard from "@/components/agents/EvidenceCard";
import CallNow from "@/components/agents/CallNow";
import RegisterAgent from "@/components/agents/RegisterAgent";
import { CUSTOMERS } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

// under uvicorn's 5 s keep-alive (lib/feeds.js)
const POLL_MS = 2000;

function FleetLine({ fleet }) {
  if (!fleet?.reachable) {
    return <span className={styles.sub} id="fleet-line">The agent fleet isn&apos;t running: start it with make dashboard.</span>;
  }
  return (
    <span className={`${styles.sub} flex items-center gap-1`} id="fleet-line">
      <ValueBadge category="dep" value="current" label="fleet calling" /> each agent on its own cadence while this page is open
    </span>
  );
}

export default function AgentsView({ initial, selected: asked }) {
  const router = useRouter();
  const [v, setV] = useState(initial);
  const agents = v?.agents || [];
  const [selected, setSelected] = useState(asked && agents.some((a) => a.principal_id === asked) ? asked : agents[0]?.principal_id);
  const agent = agents.find((a) => a.principal_id === selected);

  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/agents", { cache: "no-store" });
      if (r.ok) setV(await r.json());
    } catch {
      // the backend is down: the shell says so; keep the last state
    }
  }, []);

  useEffect(() => {
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  function select(row) {
    setSelected(row.principal_id);
    router.replace(`/agents?agent=${row.principal_id}`, { scroll: false });
  }

  return (
    <>
      <Region id="fleet" title="The fleet" tip="agents_fleet" badge={<FleetLine fleet={v?.fleet} />}>
        <div><Link href="/customers" id="run-fleet-link">{CUSTOMERS.agentsLink}</Link></div>
        <FleetTable agents={agents} selected={selected} onSelect={select} />
      </Region>
      {agent && (
        <>
          <Grid id="agent-detail">
            <IdentityCard agent={agent} />
            <PolicyCard agent={agent} onChanged={load} />
            <CallNow agent={agent} onCalled={load} />
          </Grid>
          <CallFeed agent={agent} />
          <EvidenceCard agent={agent} />
        </>
      )}
      <RegisterAgent applications={v?.applications || []} purposes={v?.purposes || []}
        onRegistered={(pid) => { load(); select({ principal_id: pid }); }} />
    </>
  );
}
