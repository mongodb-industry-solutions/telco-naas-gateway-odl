"use client";

// Run single event: one dropdown of what this application can do once, and Run. Each option
// names a route the console already has (GET /api/app/{id}/events, services/dashboard/data/events.py): a request
// product through the Product call, a source event through its scenario or Estate-event lever, a feed pause, or one of
// Alpenmarkt's action calls. The console writes nothing: the result is one line, what was sent and where to see it; an
// action's request and response are the page's Request and Response panels, and the receipt the run wrote is
// selected in the ledger at once, even while that tile is minimized. A source event (a SIM change, a device change, a roaming
// change) makes no call to the gateway: the gateway's answer to it is the delivery it sends the application's callback, so
// after publishing, Run waits for that delivery (GET /api/app/{id}/delivery), selects its receipt and shows what was sent.
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Button } from "@via-ds/components/button";
import { Select, SelectItem } from "@via-ds/components/select";
import ValueBadge from "@/components/ui/ValueBadge";
import { useLive } from "@/components/workspace/live";
import { announceFeeds, hhmm } from "@/lib/feeds";
import { boostSummary } from "@/lib/boost";
import styles from "@/components/ui/ui.module.css";

const POLL_MS = 500;
const WAIT_MS = 45000;  // the first event after a quiet spell can take about 30 s through stream processing; a paused ingest never delivers

// the delivery the published events caused for this product, once it has its receipt (or the last answer, when none came)
async function awaitDelivery(applicationId, environment, productId, ids, alive) {
  const q = new URLSearchParams({ env: environment, product: productId, events: ids.join(",") });
  const until = Date.now() + WAIT_MS;
  let last = { found: false };
  while (alive.current && Date.now() < until) {
    try {
      const r = await fetch(`/api/app/${encodeURIComponent(applicationId)}/delivery?${q}`, { cache: "no-store" });
      if (r.ok) {
        last = await r.json();
        if (last.found && last.receipt_id) return last;
      }
    } catch {
      // the backend is down: the shell says so; keep asking until the wait is over
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  return last;
}

function Delivered({ delivery, onOpen }) {
  if (!delivery) return null;
  if (delivery.waiting) return <> Waiting for the gateway&apos;s delivery…</>;
  if (delivery.receipt_id) {
    return (
      <>
        {" "}
        The gateway delivered it to the application&apos;s callback: receipt <span className={styles.mono}>{delivery.receipt_id}</span>, in the ledger.{" "}
        <Button size="small" onPress={() => onOpen(delivery.receipt_id)} data-open-trace={delivery.receipt_id}>Open the receipt</Button>
      </>
    );
  }
  return delivery.found
    ? <> The delivery is {delivery.state.replaceAll("_", " ").toLowerCase()}: its receipt follows when it is decided.</>
    : <> No delivery was recorded for this product: either the event has not landed yet (is ingest running?) or the application has no active subscription for it.</>;
}

function Line({ option, body, delivery, onOpen }) {
  if (!body.ok) return <div className={`${styles.scenarioResult} ${styles.refused} scenario-result`} data-ok="no">{body.reason}</div>;
  const ids = body.event_ids || (body.event_id ? [body.event_id] : []);
  const attrs = { "data-ok": "yes", "data-kind": option.kind, "data-receipt-id": body.receipt_id || undefined,
    "data-event-ids": ids.join(",") || undefined, "data-status": option.kind === "lever" ? body.status : undefined,
    "data-version": body.version || undefined, "data-delivery-receipt": delivery?.receipt_id || undefined };
  const record = body.subscriber_hash && <a href={`/subscriber/${body.subscriber_hash}`} target="_blank" rel="noopener">Watch the record →</a>;
  let text;
  if (option.kind === "product_call" || option.kind === "action") {
    text = (
      <>
        Sent <span className={styles.mono}>{body.request.method} {body.request.path}</span>: HTTP {body.status}.{" "}
        {option.kind === "action" && boostSummary(body.response) && <><strong className="boost-summary">{boostSummary(body.response)}</strong>{" "}</>}
        {body.receipt_id ? (
          <>Receipt <span className={styles.mono}>{body.receipt_id}</span>, in the ledger.{" "}
            <Button size="small" onPress={() => onOpen(body.receipt_id)} data-open-trace={body.receipt_id}>Open the receipt</Button></>
        ) : "No receipt was written: the gateway refused before attributing the call."}
      </>
    );
  } else if (option.kind === "scenario") {
    text = <>Published one SIM change (<span className={styles.mono}>{body.event_id}</span>), channel <span className={styles.mono}>{body.channel}</span>, to{" "}
      <span className={styles.mono}>{body.topic}</span>.{" "}
      {body.ingest_running === true && "It lands in the fact record in well under a second."}
      {body.ingest_running === false && "Ingest is paused, so the event waits on the topic and lands, in order, when an operator resumes it."}{" "}
      {record}<Delivered delivery={delivery} onOpen={onOpen} /></>;
  } else if (option.kind === "lever") {
    text = <>Sent {ids.length === 1 ? "one event" : `${ids.length} events`} through <span className={styles.mono}>{body.door}</span>
      {body.version && <> (legal basis <span className={styles.mono}>{body.status}</span>, version <span className={styles.mono}>{body.version}</span>)</>}:{" "}
      <span className={styles.mono}>{ids.join(", ")}</span>. {record}<Delivered delivery={delivery} onOpen={onOpen} /></>;
  } else {
    text = <>The {body.label.toLowerCase()} is paused since {hhmm(body.paused_at)}; it resumes by itself at {hhmm(body.resume_at)}. The banner above says so on every page.</>;
  }
  return <div className={`${styles.scenarioResult} ${styles.ok} scenario-result`} {...attrs}>{text}</div>;
}

export default function RunSingleEvent({ environment, options, productId, agentsSuspended = [] }) {
  const { setCall, select, applicationId, environment: envKey } = useLive();
  const alive = useRef(true);
  const resultBox = useRef(null);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const [choice, setChoice] = useState(options[0]?.id);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState(null);
  // the tile's body scrolls: a run's line is brought into view
  useEffect(() => {
    if (result) resultBox.current?.scrollIntoView({ block: "nearest" });
  }, [result]);
  const option = options.find((o) => o.id === choice) || options[0];

  // the ledger is minimized on load: this opens it, with the receipt already selected
  function open(receiptId) {
    select(receiptId);
    window.dispatchEvent(new CustomEvent("tile-open", { detail: "runtime" }));
    setTimeout(() => document.getElementById("runtime")?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50);
  }

  async function run() {
    setRunning(true);
    setResult(null);
    const fail = (why) => ({ ok: false, reason: `The event could not be sent: ${why}.` });
    let body;
    try {
      const r = await fetch(`${option.run.path}?${new URLSearchParams(option.run.query)}`, { method: option.run.method });
      body = r.ok ? await r.json() : fail(`HTTP ${r.status}`);
      if (option.kind === "feed") {
        const all = await fetch("/api/feeds", { cache: "no-store" });
        if (all.ok) announceFeeds((await all.json()).feeds);
      }
    } catch (e) {
      body = fail(e.message || e);
    }
    setResult({ option, body });
    setCall({ option, body, productId });  // the Request and Response panels and the rail's pill read it
    if (body.receipt_id) select(body.receipt_id);  // its ledger row is selected now, minimized or not
    const ids = body.event_ids || (body.event_id ? [body.event_id] : []);
    // a paused ingest never delivers, so the wait is skipped only when the console says so (false); an unknown (null) waits
    if ((option.kind === "scenario" || option.kind === "lever") && body.ok && productId && ids.length && body.ingest_running !== false) {
      // a source event: the receipt is the delivery's, which the gateway writes a moment later
      setResult({ option, body, delivery: { waiting: true } });
      setCall({ option, body, productId, delivery: { waiting: true } });
      const delivery = await awaitDelivery(applicationId, envKey, productId, ids, alive);
      if (!alive.current) return;
      setResult({ option, body, delivery });
      setCall({ option, body, productId, delivery, receiptId: delivery.receipt_id || null });
      if (delivery.receipt_id) select(delivery.receipt_id);
    }
    setRunning(false);
  }

  if (!options.length) {
    return <div className={styles.sub}>There is nothing to run once for this product in {environment}.</div>;
  }
  return (
    <div className="flex flex-col gap-2" id="single-event">
      {agentsSuspended.length > 0 && (
        // the presenter calls as itself, so this keeps answering while the application's agent is
        // suspended; the agent's own calls are refused, on the Agents view
        <div className={styles.sub} id="presenter-note">
          <ValueBadge category="principal" value="suspended" />{" "}
          The presenter is calling, not the agent: {agentsSuspended.map((a) => a.name).join(", ")}{" "}
          {agentsSuspended.length === 1 ? "is" : "are"} suspended, and {agentsSuspended.length === 1 ? "its" : "their"} own
          calls are refused (<Link href="/agents">Agents</Link>).
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-[240px] flex-1">
          <Select label="Available events" selectedKey={choice} onSelectionChange={(k) => k != null && setChoice(String(k))} id="single-event-select">
            {options.map((o) => <SelectItem key={o.id} id={o.id} textValue={o.label}>{o.label}</SelectItem>)}
          </Select>
        </div>
        <Button variant="primary" size="small" isDisabled={running} onPress={run} data-single-event="run">{running ? "Running…" : "Run"}</Button>
      </div>
      <div aria-live="polite" id="single-event-result" ref={resultBox}>
        {result && <Line option={result.option} body={result.body} delivery={result.delivery} onOpen={open} />}
      </div>
    </div>
  );
}
