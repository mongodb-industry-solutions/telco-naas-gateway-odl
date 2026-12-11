// `/operations` for a viewer: one health card per data source, delivery health (the
// emission service's deliveries by outcome), the way into diagnostics, then exceptions with the All · Operations · Product workflow filter.
import Link from "next/link";
import Tip from "@/components/Tip";
import Region, { Grid } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import Empty from "@/components/ui/Empty";
import DocButton from "@/components/ui/DocButton";
import ExceptionsTable from "@/components/operations/ExceptionsTable";
import DeliveryHealth from "@/components/operations/DeliveryHealth";
import { backend } from "@/lib/backend";
import { age, DEP_LABEL } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

const FILTERS = [["all", "All"], ["operational", "Operations"], ["workflow", "Product workflow"]];
const KINDS = new Set(FILTERS.map(([k]) => k));
const utc16 = (s) => `${s.slice(0, 16).replace("T", " ")} UTC`;

// A request-time source has no copy to age. Its card says what the last answer read: the inventory's
// generation, how old it was, and how the call went, from the latest receipt.
function RequestTimeCard({ d }) {
  const a = d.last_answer;
  return (
    <Region title={d.name} span={3} className="dep-card" id={`dep-${d.dependency_id}`}
      actions={<DocButton collection="source_dependencies" docKey={d.dependency_id} label="" />}>
      <div><ValueBadge category="dep" value="request_time" label={DEP_LABEL.request_time} /></div>
      <div className={styles.sub}>Asked at the answer: nothing is copied, each answer carries its own as-of.</div>
      <dl className={`${styles.dl} ${styles.depDl}`}>
        <dt>Objective</dt><dd>≤ {age(d.objective_watermark_age_ms)} on the generation</dd>
        <dt>Last answer</dt><dd>{a ? utc16(a.at) : "none yet"}</dd>
        {a && <><dt>Call</dt><dd>{a.state.toLowerCase()} · {a.latency_ms} ms</dd></>}
        {a?.generation && <><dt>Generation</dt><dd className={styles.mono}>{a.generation}</dd></>}
        {a?.as_of && <><dt>As of</dt><dd>{utc16(a.as_of)}</dd></>}
        <dt>Timeout</dt><dd>{d.timeout_ms} ms</dd>
        <dt>Endpoint</dt><dd className={styles.mono}>{d.endpoint_env}</dd>
        <dt>Feeds</dt><dd>{d.families.join(", ").replaceAll("_", " ")}</dd>
      </dl>
    </Region>
  );
}

function DependencyCard({ d, proc }) {
  if (d.watermark.state === "request_time") return <RequestTimeCard d={d} />;
  const w = d.watermark;
  const ratio = w.age_ms != null && d.objective_watermark_age_ms ? Math.min(w.age_ms / d.objective_watermark_age_ms, 1) : null;
  return (
    <Region title={d.name} span={3} className="dep-card" id={`dep-${d.dependency_id}`}
      actions={<DocButton collection="source_dependencies" docKey={d.dependency_id} label="" />}>
      <div>
        <ValueBadge category="dep" value={w.state} label={DEP_LABEL[w.state]} />
      </div>
      <div className={`${styles.sub} flex items-center gap-1`}>
        Data age <Tip k="watermark" />
      </div>
      <div className={styles.depAge}>{w.age_ms == null ? <span className={styles.kpiNone}>No data yet</span> : age(w.age_ms)}</div>
      {ratio != null && (
        // a bar with no value text of its own (the age is printed above it); VIA's Meter
        // always prints a percentage, which would read as a second, different number
        <div className={`${styles.meter} ${d.within_objective === false ? styles.over : ""}`} role="img" aria-label="data age against objective">
          <span style={{ width: `${Math.max(ratio * 100, 3)}%` }} />
        </div>
      )}
      <dl className={`${styles.dl} ${styles.depDl}`}>
        <dt>Objective</dt>
        <dd>≤ {age(d.objective_watermark_age_ms)}</dd>
        <dt className="flex items-center gap-1">Offset lag <Tip k="offset_lag" /></dt>
        <dd>{proc?.kafkaTotalOffsetLag ?? "—"}</dd>
        <dt className="flex items-center gap-1">Last message <Tip k="last_message" /></dt>
        <dd>{proc?.last_message_in ? utc16(proc.last_message_in) : "—"}</dd>
        <dt className="flex items-center gap-1">Processor <Tip k="processor_state" /></dt>
        <dd>{d.processor}{proc ? ` · ${proc.state.toLowerCase()}` : " · not deployed"}</dd>
        <dt>Feeds</dt>
        <dd>{d.families.join(", ").replaceAll("_", " ")}</dd>
      </dl>
    </Region>
  );
}

// The answer service beside the data sources: products marked live can't be called if it is down, so the page
// says whether it is up, from its own /health.
function AnswerServiceCard({ s }) {
  return (
    <Region title="Answer service" span={3} className="service-card" id="answer-service">
      <div>
        <ValueBadge category="dep" value={s.reachable ? "current" : "stopped"} label={s.reachable ? "up" : "not reachable"} />
      </div>
      <div className={`${styles.sub} flex items-center gap-1`}>
        Serves the products marked live <Tip k="answer_service" />
      </div>
      <dl className={`${styles.dl} ${styles.depDl}`}>
        <dt>Where</dt>
        <dd className={styles.mono}>{s.url}</dd>
        <dt>Processor state</dt>
        <dd>{s.reachable ? (s.processors_known ? "known" : "unknown: answers refuse until it is") : "—"}</dd>
        <dt>Products</dt>
        <dd>SIM Swap, SIM Swap (premium), and the subscriptions API</dd>
      </dl>
    </Region>
  );
}

export default async function OperationsPage({ searchParams }) {
  const { kind: asked } = await searchParams;
  const kind = KINDS.has(asked) ? asked : "all";
  const v = await backend(`/api/operations?kind=${kind}`);

  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Operations</h1>
        <div className={styles.sub}>
          How current each data source is, and what needs attention. Every state names its objective, the products it
          affects, who owns it and what happens next.
        </div>
      </div>

      <Grid id="dependency-health">
        {v.dependencies.map((d) => (
          <DependencyCard key={d.dependency_id} d={d} proc={v.processors[d.processor]} />
        ))}
        {v.answer_service && <AnswerServiceCard s={v.answer_service} />}
      </Grid>

      <Grid>
        <Region id="delivery-health" title="Delivery health" tip="delivery_health" span={6}>
          <DeliveryHealth h={v.delivery_health} />
        </Region>
        <Region id="diagnostics" title="Diagnostics" span={6}>
          <div>
            The technical view for site engineers: per-event lag on two clocks, the dead-letter queue by control, the
            processor&apos;s deployment and checkpoints, and change-stream retention.
          </div>
          <div>
            <Link href="/ops">Open diagnostics →</Link>
          </div>
        </Region>
      </Grid>

      <Region id="exceptions" title="Exceptions" tip="attention">
        <nav className={styles.selector} aria-label="Filter exceptions">
          {FILTERS.map(([key, label]) => (
            <Link key={key} href={`/operations?kind=${key}`} className={kind === key ? styles.on : undefined}
              aria-current={kind === key ? "true" : undefined}>
              {label} ({v.counts[key]})
            </Link>
          ))}
        </nav>
        {v.shown.length ? <ExceptionsTable rows={v.shown} /> : <Empty>Nothing to show for this filter: no exceptions.</Empty>}
      </Region>
    </div>
  );
}
