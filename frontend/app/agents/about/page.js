// `/agents/about`: why agents are governed at the network gateway, the four IPOE pillars with the ledger's own
// live counts, and what the demo proves (the last fleet check's report, or a recorded reference run when none ran here).
// Every number is read, none is written into this page; what the demo doesn't claim is said as plainly as what it does.
import Link from "next/link";
import Region, { Grid } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import { backend } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

const n = (x) => (x ?? 0).toLocaleString("en-GB");
const CHECKS = {
  zero_misattributed_receipts_every_call_matched_by_trace: "Every call's receipt found by its trace id, naming the agent that made it",
  every_receipts_token_was_issued_to_its_agent: "Every receipt's token issued to that agent",
  quota_exact_in_every_minute_window_under_concurrency: "Quotas exact in every minute window, across gateway replicas",
  suspension_effective_from_the_next_call: "A suspension effective from the agent's next call",
  the_rogue_each_misbehaviour_refused_with_its_own_reason: "Each of the rogue agent's misbehaviours refused with its own reason",
  no_agent_affected_by_another: "No agent affected by another",
  every_receipt_of_the_run_validates: "Every receipt valid against its schema",
};
// a recorded reference run (31 Oct 2026), shown when no fleet check has run on this machine
const ADR = { at: "2026-10-31", calls: 3066, rate: 49.2, seconds: 62.3, agents: 8, replicas: 3, passed: 18, total: 18,
  steps_p50: { identity: 28.5, grant: 27.5, quota: 59.9, receipt: 31.7 }, gateway_p50: 276.8 };

function Pillar({ id, title, tip, claim, children }) {
  return (
    <Region id={id} title={title} tip={tip} span={3}>
      <div>{claim}</div>
      <div className={`${styles.sub} flex flex-col gap-1`}>{children}</div>
    </Region>
  );
}

export default async function AgentsAboutPage() {
  const v = await backend("/api/agents/about");
  const r = v.fleet_check || ADR;
  const live = Boolean(v.fleet_check);
  const steps = r.steps_p50 || {};
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Agents at the network gateway</h1>
        <div className={styles.sub}>
          Operators are opening their network APIs to AI agents. The gateway is where an agent&apos;s identity is proven, its
          authority decided at every call, and each call recorded. <Link href="/agents">Open the live fleet →</Link>
        </div>
      </div>

      <Region id="why-here" title="Why govern agents here">
        <ul className="flex flex-col gap-2">
          <li><strong>The operator owns the resource.</strong> Whatever platform runs an agent, the gateway is the operator&apos;s
            own door: it decides what each call may do and keeps the evidence.</li>
          <li><strong>Agents don&apos;t call like people.</strong> Many of them, fast, at any hour, across products: each needs its
            own identity and its own limits, not its application&apos;s shared key.</li>
          <li><strong>Attribution is the gap today.</strong> The operator MCP servers we reviewed give every agent one
            application credential, so the record cannot say which agent acted. Here every call names its agent.</li>
        </ul>
      </Region>

      <Grid id="pillars">
        <Pillar id="pillar-identity" title="Identity" tip="agents_identity"
          claim="Who is acting, proven: each agent its own secret, kept hashed, exchanged for a ten-minute token for one application, one environment and one purpose.">
          <span>{n(v.identity.agents)} agents under {n(v.identity.applications)} applications of {n(v.identity.organisations)} organisations.</span>
          <span>{n(v.identity.tokens_issued)} tokens issued, {n(v.identity.tokens_refused)} refused.</span>
        </Pillar>
        <Pillar id="pillar-policy" title="Policy" tip="agents_policy"
          claim="What it may do, decided at every call in a fixed order: suspended, environment, purpose, grant, the agent's own allow-list, its rate limit, the quota.">
          <span>Refusals in the last 24 hours, by reason:</span>
          <span className="flex flex-wrap gap-1" id="refused-by-reason">
            {Object.entries(v.policy.refused_24h).length
              ? Object.entries(v.policy.refused_24h).map(([k, c]) => <span key={k} className={styles.mono}>{k} {n(c)}</span>)
              : "none"}
          </span>
          <span>{n(v.policy.suspended)} agent{v.policy.suspended === 1 ? "" : "s"} suspended now.</span>
        </Pillar>
        <Pillar id="pillar-observability" title="Observability" tip="agents_observability"
          claim="What it is doing: every agent's own calls, answered or refused, through REST or MCP, as they happen.">
          <span>{n(v.observability.calls_24h)} agent calls in the last 24 hours: {n(v.observability.by_door_24h.mcp)} over MCP,
            {" "}{n(v.observability.by_door_24h.rest)} over REST; {n(v.observability.refused_24h)} refused.</span>
        </Pillar>
        <Pillar id="pillar-evidence" title="Evidence" tip="agents_evidence"
          claim="What happened, on record: a receipt for every call, naming the agent and its token, and a credential history of every decision about it. Both append-only.">
          <span className="flex flex-wrap gap-1">
            {Object.entries(v.evidence.credential_events).map(([k, c]) => (
              <span key={k} className="flex items-center gap-1"><ValueBadge category="cev" value={k} /> {n(c)}</span>
            ))}
          </span>
        </Pillar>
      </Grid>

      <Grid>
        <Region id="what-it-proves" title="What the demo proves" tip="agents_run" span={8}
          sub={live ? `The last fleet check on this machine, ${r.at.slice(0, 16).replace("T", " ")} UTC.` : "A recorded reference run, 31 Oct 2026 (no fleet check has run on this machine yet)."}>
          <div>
            {r.agents} agents at <strong>{r.rate} calls a second</strong> for {Math.round(r.seconds)} s ({n(r.calls)} calls, over MCP and
            REST, in sandbox and production) against {r.replicas} gateway replicas: <strong>{r.passed} of {r.total} checks passed</strong>.
          </div>
          <ul className="flex flex-col gap-1" id="proven">
            {(live ? r.checks.filter((c) => CHECKS[c]) : Object.keys(CHECKS)).map((c) => <li key={c}>{CHECKS[c]}</li>)}
          </ul>
          <div className={styles.sub} id="governance-cost">
            The cost of governance per call (median): identity {steps.identity} ms, grant {steps.grant} ms, quota {steps.quota} ms,
            receipt {steps.receipt} ms, of the gateway&apos;s {r.gateway_p50} ms. Each step is one round trip from a laptop to the
            database; beside the database, each is a few milliseconds.
          </div>
        </Region>
        <Region id="not-claimed" title="What it doesn't claim" span={4}>
          <ul className="flex flex-col gap-1">
            <li>Conformance to an agent standard: TM Forum, CAMARA and GSMA have none yet. It is built from published pieces
              (OAuth client credentials, RFC 8693, RFC 9728, MCP&apos;s authorization).</li>
            <li>Acting for a subscriber: agents act for their application, not for an end user.</li>
            <li>Tamper-evident receipts: they are append-only by design, not cryptographically chained.</li>
            <li>Shared secrets in production: the production path is a signed client assertion (private_key_jwt), no shared secret.</li>
          </ul>
        </Region>
      </Grid>
    </div>
  );
}
