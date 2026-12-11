"use client";

// Run the fleet (on Customers and applications): the fleet process at load for 60 s, about 25 calls a second against the console's one
// answer service, while the rogue works through its script. The page's own polling shows the counters fill; suspend
// the rogue mid-run and its next calls are refused. the fleet check proves it at 50 a second.
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import Tip from "@/components/Tip";
import { CUSTOMERS } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

export default function RunFleet({ fleet, onStarted }) {
  const [said, setSaid] = useState(null);
  const run = fleet?.run || {};

  async function start() {
    setSaid(null);
    try {
      const r = await fetch("/api/agents/run", { method: "POST" });
      const body = r.ok ? await r.json() : { ok: false, reason: `The fleet could not be asked: HTTP ${r.status}.` };
      if (!body.ok) setSaid(body.reason);
    } catch (e) {
      setSaid(`The fleet could not be asked: ${e.message || e}.`);
    }
    onStarted?.();
  }

  const outcomes = Object.entries(run.outcomes || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k.replaceAll("_", " ")} ${n}`);
  return (
    <div className="flex flex-wrap items-center gap-2" id="run-fleet">
      <Button size="small" onPress={start} isDisabled={!fleet?.reachable || run.running} data-run-fleet>
        {run.running ? "Running…" : CUSTOMERS.runFleet}
      </Button>
      <Tip k="agents_run" />
      {run.calls > 0 && (
        <span className={styles.sub} id="run-status">
          {run.running ? "running" : `last run, ${run.elapsed_s} s`}: {run.calls} calls · {outcomes.join(" · ")}
        </span>
      )}
      {said && <span className={styles.sub} role="alert">{said}</span>}
    </div>
  );
}
