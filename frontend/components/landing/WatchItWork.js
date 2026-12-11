"use client";

// Landing step 3, "Watch it Work" : one customer at a time. The
// customers are buttons on the left; on the right the selected customer's scenario, its tiles, the request as sent and
// the response as returned, the receipt, the gateway's round-trip time and the explainer. A tile makes a real call through
// the routes the console already has (the Product call and the action call, as the presenter acting for the
// application). Nothing here is drawn from data typed by hand: every figure is what came back.
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import DocButton from "@/components/ui/DocButton";
import JsonPreview from "@/components/ui/JsonPreview";
import { Rich } from "@/components/ui/Rich";
import ValueBadge from "@/components/ui/ValueBadge";
import { boostSummary } from "@/lib/boost";
import { requestLines } from "@/lib/requestLines";
import styles from "./landing.module.css";
import ui from "@/components/ui/ui.module.css";

const NORTHSTAR = "app-northstar-fraud";
const ALPENMARKT = "app-alpenmarkt-stores";
const RETAIL = "app-retail-instore";
const ANA = "sub-000001";  // the narrative's presenter subscriber (a test call: not billed)
const SCHWABING = "alpen-muc-schwabing";
const SCHWABING_TILL = "till-schwabing-1";
// the look-back the SIM Swap check is asked for, in hours: the contract's default (CreateCheckSimSwap.maxAge), which the
// Sandbox test's editor sends too; sent explicitly so the request shows it (a test keeps it equal)
const MAX_AGE_H = "240";
const MERGE_WAIT_MS = 1500;  // what the SIM change takes to reach the record: p50 well under a second

const qs = (o) => new URLSearchParams(o).toString();

// each tile: the route it calls (a POST), and the application whose ledger the receipt belongs to. The first of the bank's
// tiles is not a call to the gateway: it publishes one SIM change for Ana through the scenario door (the console writes
// nothing; the event goes to the source's topic), so the two SIM Swap tiles that follow have a swap, and its channel, to answer.
const CALLS = {
  "sim-swap-event": { app: NORTHSTAR, env: "production", event: true,
    url: () => `/api/scenarios/1/run?${qs({ app: NORTHSTAR, env: "production", subscriber: ANA })}` },
  "sim-swap": { app: NORTHSTAR, env: "production",
    url: () => `/api/product-call?${qs({ app: NORTHSTAR, env: "production", product: "sim-swap-standard", operation: "check", subscriber: ANA, maxAge: MAX_AGE_H })}` },
  "sim-swap-premium": { app: NORTHSTAR, env: "production",
    url: () => `/api/product-call?${qs({ app: NORTHSTAR, env: "production", product: "sim-swap-premium", operation: "check", subscriber: ANA, maxAge: MAX_AGE_H })}` },
  "site-connectivity": { app: ALPENMARKT, env: "sandbox", product: "site-connectivity",
    url: () => `/api/action-call?${qs({ app: ALPENMARKT, env: "sandbox", step: "order-site", site: SCHWABING })}` },
  qod: { app: ALPENMARKT, env: "sandbox",
    url: () => `/api/action-call?${qs({ app: ALPENMARKT, env: "sandbox", step: "boost-till", till: SCHWABING_TILL, profile: "QOS_M", duration: "300" })}` },
  fiber: { app: RETAIL, env: "sandbox",
    url: () => `/api/product-call?${qs({ app: RETAIL, env: "sandbox", product: "fiber-availability", operation: "check", location: "jundiai" })}` },
};

function ms(n) {
  return n == null ? "—" : `${n < 10 ? n.toFixed(1) : Math.round(n)} ms`;
}

// simple line icons for the customer buttons: a bank, a shopping cart, a signal tower
const ICONS = {
  bank: <path d="M3 9.5 12 4l9 5.5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20.5h18M3 9.5h18" />,
  cart: <path d="M3 4h2.5l2.2 10.2a1.5 1.5 0 0 0 1.5 1.2h7.6a1.5 1.5 0 0 0 1.4-1.1L20 8H6.2M9.5 19.5h.01M17 19.5h.01" />,
  tower: <path d="M12 12v9M8.5 21h7M12 12 8.5 21M12 12l3.5 9M9.7 17h4.6M12 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3ZM8.4 12.6a5 5 0 0 1 0-7.2M15.6 5.4a5 5 0 0 1 0 7.2M5.8 15a8.6 8.6 0 0 1 0-12M18.2 3a8.6 8.6 0 0 1 0 12" />,
};

function Icon({ name }) {
  return (
    <svg className={styles.custIcon} viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[name]}</svg>
  );
}

// the receipt row: the receipt's five states, then the three documents one answer is made of (the product's definition,
// the runtime receipt, the subscriber's record: shown only when the answer read one, which a location or a site order does
// not), then the trace on the customer's own page
function Receipt({ r, app, env, productId, subscriberHash }) {
  const d = r.dimensions;
  return (
    <div className={`${styles.receiptRow} landing-receipt`} data-receipt-id={r.receipt_id}>
      <span className={ui.badgeLabel}>Receipt</span> <span className={ui.mono}>{r.receipt_id}</span>
      <ValueBadge category="auth" value={d.authorization.state} />
      <ValueBadge category="ready" value={d.readiness.state} />
      <ValueBadge category="result" value={d.result.state} />
      <ValueBadge category="transport" value={d.transport.state} />
      <ValueBadge category="rating" value={d.rating.state} />
      <span className={`${styles.docs} landing-docs`}>
        {productId && <DocButton collection="products" docKey={productId} label="Product Document" />}
        <DocButton collection="receipts" docKey={r.receipt_id} label="Runtime Receipt" />
        {subscriberHash && <DocButton collection="subscriber_facts" docKey={subscriberHash} label="Subscriber Record" />}
        <Link className={styles.traceLink} href={`/app/${app}?${qs({ env, receipt: r.receipt_id })}#runtime`}>Open the trace →</Link>
      </span>
    </div>
  );
}

export default function WatchItWork({ page }) {
  const customers = page.customers;
  const [current, setCurrent] = useState(customers[0].id);
  const [open, setOpen] = useState({ known: false, active: false, receipt_id: null });
  const [busy, setBusy] = useState(null);
  const [shownBy, setShownBy] = useState({});  // each customer's latest result, kept when another customer is chosen
  const [how, setHow] = useState(false);
  const calls = useRef(0);  // the n-th result on screen (the page's checks wait on it)

  const customer = customers.find((c) => c.id === current);
  const shown = shownBy[current] || null;
  const b = shown?.body;
  const show = (value) => setShownBy((all) => ({ ...all, [current]: value }));

  // Munich Schwabing's order, read from Alpenmarkt's own page data (the console's existing route)
  const readSchwabing = useCallback(async () => {
    try {
      const r = await fetch(`/api/app/${ALPENMARKT}?env=sandbox`, { cache: "no-store" });
      if (!r.ok) return;
      const site = (await r.json()).actions?.sites?.find((s) => s.site_ref === SCHWABING);
      const order = site?.order;
      setOpen({ known: true, active: order?.state === "ACTIVE", receipt_id: order?.receipt_id || null });
    } catch {
      // the backend is down: the tiles say so when clicked
    }
  }, []);
  useEffect(() => { readSchwabing(); }, [readSchwabing]);

  async function run(tile) {
    setBusy(tile);
    const call = CALLS[tile];
    try {
      // a second order for Schwabing is not made: its first order's receipt is shown, as "already open"
      if (tile === "site-connectivity" && open.active && open.receipt_id) {
        const t = await fetch(`/api/trace/${open.receipt_id}`, { cache: "no-store" });
        show({ tile, app: call.app, env: call.env, already: true, receipt: t.ok ? await t.json() : null, n: ++calls.current });
        return;
      }
      const r = await fetch(call.url(), { method: "POST" });
      const body = r.ok ? await r.json() : { ok: false, reason: `The call could not be made: HTTP ${r.status}.` };
      if (call.event) {
        // the swap lands in the subscriber's record in well under a second: the next tile is held until it has
        if (body.ok && body.ingest_running !== false) await new Promise((done) => setTimeout(done, MERGE_WAIT_MS));
        show({ tile, app: call.app, env: call.env, body, event: true, n: ++calls.current });
        return;
      }
      show({ tile, app: call.app, env: call.env, body, n: ++calls.current });
      if (tile === "site-connectivity") await readSchwabing();
    } catch (e) {
      show({ tile, app: call.app, env: call.env, body: { ok: false, reason: `The call could not be made: ${e.message || e}.` }, n: ++calls.current });
    } finally {
      setBusy(null);
    }
  }

  const receipt = shown?.already ? shown.receipt : b?.receipt;
  const gatewayMs = b?.timings?.gateway;
  const timed = shown && !shown.event && !shown.already && b;  // a gateway call was made
  return (
    <div className={styles.watch}>
      <nav className={styles.custList} aria-label="Customers">
        {customers.map((c) => (
          <button
            key={c.id}
            type="button"
            className={`${styles.custBtn} ${c.id === current ? styles.custOn : ""} landing-customer`}
            data-customer={c.id}
            aria-pressed={c.id === current}
            disabled={busy != null}
            onClick={() => setCurrent(c.id)}
          >
            <Icon name={c.icon} />
            <span>{page.customerLabel} {c.name}</span>
          </button>
        ))}
      </nav>
      <div className={styles.divider} aria-hidden="true" />

      <section className={`${styles.pane} landing-card`} data-card={customer.id}>
        <p className={styles.brief}><strong>{page.scenarioLabel}</strong> <Rich parts={customer.scenario} /></p>
        <p className={styles.brief}><strong>{page.requiredLabel}</strong> <Rich parts={customer.required} /></p>

        <div className={styles.work} aria-live="polite" data-call-no={shown?.n ?? 0} data-tile-shown={shown?.tile ?? ""}>
          <div className={styles.tiles}>
            {customer.tiles.map((t) => {
              const gated = t.id === "qod" && !open.active;
              return (
                <div key={t.id} className={styles.tileCell}>
                  <button
                    type="button"
                    className={`${styles.tile} ${t.kind === "step" ? styles.tileStep : styles.tileProduct}`}
                    disabled={busy != null || gated}
                    onClick={() => run(t.id)}
                    data-tile={t.id}
                  >
                    {busy === t.id ? "Calling…" : t.label}
                  </button>
                  {gated && <span className={ui.caption}>Open the store first</span>}
                </div>
              );
            })}
          </div>

          <div className={`${styles.ioPanel} landing-request`} id="landing-request">
            {!shown ? <div className={ui.sub}>Request: choose a tile.</div>
              : shown.already ? <div className={ui.sub}>Request: none. Munich Schwabing is already open, so no second order is made.</div>
              : shown.event ? <div className={ui.sub}>Event: one SIM change for the subscriber, channel retail, sent to the provisioning topic as the source system would.</div>
              : b?.request ? (
                <JsonPreview label={`Request · ${b.request.method} ${b.request.path}`}
                  preview={{ raw: JSON.stringify({ method: b.request.method, path: b.request.path, headers: b.request.headers, body: b.request.body }, null, 2),
                    ...requestLines({ ...b.request, body: b.request.body || {} }) }} />
              ) : <div className={ui.sub}>Request: none was sent.</div>}
          </div>
          <div className={`${styles.ioPanel} landing-output`} id="landing-output">
            {!shown ? <div className={ui.sub}>Output: the response, as returned.</div>
              : shown.already ? (
                <div className={ui.sub}>
                  <strong>Already open.</strong> The order&apos;s own receipt is below.
                </div>
              ) : shown.event ? (
                b?.ok ? (
                  <div className={`${ui.scenarioResult} ${ui.ok}`} id="landing-event-result" data-event-id={b.event_id}>
                    Published one SIM change (<span className={ui.mono}>{b.event_id}</span>) to <span className={ui.mono}>{b.topic}</span>.{" "}
                    {b.ingest_running === null ? "It lands in the subscriber's record shortly." : b.ingest_running ? (
                      b.subscriber_hash ? (
                        // the unified subscriber document the products answer from, in a new tab
                        <>It is in the <a href={`/subscriber/${b.subscriber_hash}`} target="_blank" rel="noopener" id="landing-subscriber-record">subscriber&apos;s record</a> now.</>
                      ) : "It is in the subscriber's record now."
                    ) : "Ingest is paused, so the event waits on the topic and lands when an operator resumes it."}
                  </div>
                ) : <div className={`${ui.scenarioResult} ${ui.refused}`}>{b?.reason}</div>
              ) : b?.ok ? (
                <>
                  <JsonPreview label={`Response · HTTP ${b.status}`} preview={{ lines: b.response_lines || [], raw: JSON.stringify(b.response, null, 2) }} />
                  {shown.tile === "qod" && boostSummary(b.response) && <div className={`${ui.scenarioResult} ${ui.ok}`} id="landing-boost">{boostSummary(b.response)}</div>}
                </>
              ) : <div className={`${ui.scenarioResult} ${ui.refused}`}>{b?.reason}</div>}
          </div>
        </div>

        <div className={styles.proof}>
          {receipt && <Receipt r={receipt} app={shown.app} env={shown.env}
            productId={b?.product_id || CALLS[shown.tile].product} subscriberHash={receipt.subscriber_ref} />}
          {timed && (
            <div className={`${styles.pill} landing-roundtrip`} id="landing-roundtrip">
              Round trip time (gateway): <strong id="landing-gateway-ms">{gatewayMs != null ? ms(gatewayMs) : "not reported"}</strong>
            </div>
          )}
        </div>

        <div className={`${styles.how} ${how ? styles.howOpen : ""}`}>
          <button type="button" className={styles.howBar} id="landing-how" aria-expanded={how} aria-controls="landing-how-panel" onClick={() => setHow(!how)}>
            <span>{page.explainerBar}</span>
            <span className={styles.chevron} aria-hidden="true">{how ? "⌃" : "⌄"}</span>
          </button>
          {how && (
            <div className={styles.howPanel} id="landing-how-panel">
              <h2>{page.explainerTitle}</h2>
              <p><strong>Today:</strong> {customer.today}</p>
              <p><strong>With MongoDB:</strong> <Rich parts={customer.withMongo} /></p>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
