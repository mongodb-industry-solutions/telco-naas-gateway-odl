// `/app/[id]` a customer application (the minimized console). Top to bottom:
// the header with Simulate requests; Application context (minimized); a row of three columns: the
// products enabled (their list and the selected product's context and policy) with Run single event under them, so "the list
// above" and "the drop-down below" read true; then the Request and Response panels; then the right rail (the gateway's round
// trip, the receipt and subscriber documents, the five dimensions); How does this work on MongoDB? (minimized); Watch Gateway
// Traffic Live (minimized). The same data and calls as before: the arrangement and the
// disclosure change. What `FACE.app` hides (the environment switch, the Sandbox beta list, Preproduction access) is still
// computed by the backend.
import Link from "next/link";
import { notFound } from "next/navigation";
import Tip from "@/components/Tip";
import Tile from "@/components/ui/Tile";
import StepHeading from "@/components/ui/StepHeading";
import ValueBadge from "@/components/ui/ValueBadge";
import Empty from "@/components/ui/Empty";
import DocButton from "@/components/ui/DocButton";
import Explainer, { Diagram } from "@/components/ui/Explainer";
import { Rich } from "@/components/ui/Rich";
import AccessRequest from "@/components/workspace/AccessRequest";
import RunSingleEvent from "@/components/workspace/RunSingleEvent";
import CallPanels from "@/components/workspace/CallPanels";
import RightRail from "@/components/workspace/RightRail";
import { LiveLedger, LiveProvider, SimulateRequests } from "@/components/workspace/AppLive";
import { BACKEND_URL } from "@/lib/backend";
import { age } from "@/lib/fmt";
import { BuildNote } from "@/lib/buildNotes";
import { APPLICATION } from "@/lib/const/content";
import { FACE, runOptionsFor } from "@/lib/const/face";
import styles from "@/components/ui/ui.module.css";

const INTERACTION = { request: "Request / response", subscription: "Event on change (subscription)", action: "Action (session)" };

function Fact({ label, tip, children }) {
  return (
    <div>
      <span className={styles.factLabel}>
        {label} {tip && <Tip k={tip} />}
      </span>
      <strong>{children}</strong>
    </div>
  );
}

async function read(path) {
  const r = await fetch(`${BACKEND_URL}${path}`, { cache: "no-store" });
  if (r.status === 404 || r.status === 422) notFound();
  if (!r.ok) throw new Error(`backend ${path}: HTTP ${r.status}`);
  return r.json();
}

// Direct, internal, or via the partner whose TMF931 order made the selected product's grant
function channelLabel(ch) {
  if (ch.route === "via_partner") return APPLICATION.viaPartner(ch.partner, ch.external_id);
  return APPLICATION.channel[ch.route] || APPLICATION.channel.direct;
}

export default async function WorkspacePage({ params, searchParams }) {
  const { id } = await params;
  const { env: wantedEnv, product } = await searchParams;
  const env = wantedEnv || FACE.app.environment; // production unless a check asks for another with ?env=
  const query = new URLSearchParams(Object.entries({ env, product }).filter(([, v]) => v)).toString();
  let w = await read(`/api/app/${encodeURIComponent(id)}${query ? `?${query}` : ""}`);
  // the products the face never lists (Alpenmarkt's site connectivity and QoS profiles): never listed, and never the default
  // selection, so a page with no ?product= opens on the first product the face does list
  const hidden = FACE.app.hiddenProducts;
  if (!product && w.context && hidden.includes(w.context.product_id)) {
    const first = w.enabled.find((e) => !hidden.includes(e.product_id));
    if (first) w = await read(`/api/app/${encodeURIComponent(id)}?${new URLSearchParams({ env, product: first.product_id })}`);
  }
  const enabled = w.enabled.filter((e) => !hidden.includes(e.product_id));
  const [events, live] = await Promise.all([
    read(`/api/app/${encodeURIComponent(id)}/events?env=${w.environment}`),
    read(`/api/app/${encodeURIComponent(id)}/runtime?env=${w.environment}`),
  ]);
  const h = w.header;
  const c = w.context;
  const envLabel = w.environments.find((e) => e.key === w.environment).label;
  const base = `/app/${w.application_id}?env=${w.environment}`;
  const delivery = c?.kind === "subscription" ? w.subscription : null;
  // an application whose products are all actions (Alpenmarkt's Quality on Demand) has its own explainer: a session, not a record
  const explainer = enabled.length && enabled.every((e) => e.kind === "action") ? APPLICATION.onMongoDBAction : APPLICATION.onMongoDB;

  return (
    <LiveProvider key={`${w.application_id}:${w.environment}`} applicationId={w.application_id} environment={w.environment} initial={live}>
      <div className="flex flex-col gap-4">
        <div className={styles.pageHeadRow}>
          <div className={styles.pageHead}>
            <h1>{h.application}</h1>
            <div className={styles.sub}>{h.organisation} · {h.route_label}</div>
          </div>
          {FACE.app.simulateRequests && <SimulateRequests />}
        </div>

        <Tile id="identity" title={APPLICATION.context} tip="workspace_header" minimized
          actions={<><DocButton collection="buyers" docKey={w.application_id} /><ValueBadge category="route" value={h.route} label={h.route_label} /></>}
          foot="Six facts, kept apart: the principal is who authenticated, the route is how the call arrived, and the attribution basis is why the CSP names the organisation. None is inferred from another.">
          <div className={styles.facts}>
            <Fact label="Organisation">{h.organisation || "—"}</Fact>
            <Fact label="Application">{h.application}</Fact>
            <Fact label="Authenticated principal">
              {h.principal ? <span className={styles.mono}>{h.principal}</span> : <span className={styles.factNone}>No principal registered yet</span>}
            </Fact>
            <Fact label="Route">{h.route === "direct" ? "Direct, no channel partner" : `Through ${h.partner} (channel partner)`}</Fact>
            <Fact label="Attribution basis">{h.attribution_label}</Fact>
            <Fact label="Callback (CSP-visible destination)">
              {h.callback_url ? (
                <>
                  <span className={styles.mono}>{h.callback_url}</span>
                  <span className={styles.sub} style={{ fontWeight: 400 }}> · {h.callback_owner}</span>
                </>
              ) : "—"}
            </Fact>
          </div>
        </Tile>

        {FACE.app.envSwitch && (
          <nav className={`${styles.selector} ${styles.envSwitch} env-switch`} aria-label={APPLICATION.environment}>
            <span className={styles.sub}>{APPLICATION.environment}:</span>
            {w.environments.map((e) => (
              <Link key={e.key} href={`/app/${w.application_id}?env=${e.key}`} className={e.key === w.environment ? styles.on : undefined}
                aria-current={e.key === w.environment ? "true" : undefined}>
                {e.label} <span className={styles.sub}>({e.grants})</span>
              </Link>
            ))}
            <span className={`${styles.sub} flex items-center gap-1`}>
              <Tip k="environments" /> Numbers in brackets are this application&apos;s grants in each environment.
            </span>
          </nav>
        )}

        <div className={`${styles.appRow} app-row`}>
          <div className={styles.appLeft}>
          <Tile id="products-enabled" step={1} title={`${APPLICATION.products} · ${envLabel}`} tip="entitlement"
            sub={<span className={`${styles.stepOneText} products-hint`}>{APPLICATION.productsHint}</span>}>
            <div className={styles.productsGrid}>
            <div className={styles.scrollBoxShort}>
              {enabled.length ? (
                <ul className={styles.entList}>
                  {enabled.map((e) => (
                    <li key={e.product_id} className={`${styles.ent} ${c && e.product_id === c.product_id ? styles.selected : ""}`}>
                      <div className={styles.entTop}>
                        <Link href={`${base}&product=${e.product_id}`} scroll={false}><strong>{e.name}</strong></Link>
                        <span className={styles.badges}>
                          <ValueBadge category="status" value={e.status} />
                        </span>
                      </div>
                      <div className={`${styles.sub} flex flex-wrap items-center gap-1`}>
                        {e.kind} · grant active
                        {e.test_only && <ValueBadge category="grant" value="test_only" label="test-only" />}
                        · {e.quota ? `${e.quota.limit.toLocaleString("en-GB")} per ${e.quota.window}` : "no quota"}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (!FACE.app.sandboxBeta || w.sandbox_beta.length === 0) && (
                <Empty>
                  No products are enabled for this application here. A call it makes is refused for entitlement, and the refusal is
                  kept as a receipt.
                </Empty>
              )}
              {FACE.app.sandboxBeta && w.sandbox_beta.length > 0 && (
                <div id="sandbox-beta" className="flex flex-col gap-1" style={w.enabled.length ? { marginTop: 12 } : undefined}>
                  <div className={styles.sub}>
                    Sandbox beta: any registered application may call these here, under the implicit <span className={styles.mono}>sandbox-default</span>{" "}
                    entitlement (no grant document; never billed).
                  </div>
                  <ul className={styles.entList}>
                    {w.sandbox_beta.map((e) => (
                      <li key={e.product_id} className={styles.ent} data-beta-product={e.product_id}>
                        <div className={styles.entTop}>
                          <strong>{e.name}</strong>
                          <span className={styles.badges}><ValueBadge category="status" value={e.status} /></span>
                        </div>
                        <div className={styles.sub}>
                          {e.kind} · sandbox-default · {e.quota.limit.toLocaleString("en-GB")} per {e.quota.window}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div id="policy" className={styles.scrollBoxShort}>
              <div className={styles.entTop} style={{ marginBottom: 4 }}>
                <h3 style={{ margin: 0 }}>{APPLICATION.policy} <Tip k="policy_context" /></h3>
                {c && <DocButton collection="grants" docKey={c.grant.grant_id} label="Grant" />}
              </div>
              {c ? (
                <>
                  <div className={`${styles.kv} ${styles.kvOne}`}>
                    <div>
                      <span className={styles.factLabel}>Product</span>
                      <strong className={styles.productRow}>
                        <span>{c.name}</span>
                        <DocButton collection="products" docKey={c.product_id} label={APPLICATION.productDocument} />
                      </strong>
                    </div>
                    <Fact label="Channel">
                      <span id="channel">{channelLabel(c.channel)}</span>
                    </Fact>
                    <Fact label="Status">
                      <ValueBadge category="status" value={c.status} />
                      <BuildNote block>{c.next_step}</BuildNote>
                    </Fact>
                    <Fact label="Version · release"><span className={styles.mono}>{c.version || "—"} · {c.release_id || "—"}</span></Fact>
                    <Fact label="Interaction">{INTERACTION[c.kind]}</Fact>
                    <Fact label={c.kind === "subscription" ? "Event" : "CAMARA API"}>
                      <span className={styles.mono}>{c.kind === "subscription" ? c.event_type : c.camara_api || "operator-defined"}</span>
                    </Fact>
                    <Fact label="Purpose">{c.purpose}</Fact>
                    <Fact label="Legal basis required" tip="legal_basis">{c.legal_basis}</Fact>
                    <Fact label="Freshness" tip="freshness">
                      {c.freshness.objective_ms
                        ? `≤ ${age(c.freshness.objective_ms)} · ${c.freshness.behaviour.replaceAll("_", " ")}${c.freshness.set_by === "grant" ? " (this application's choice)" : ""}`
                        : "best effort · as-of on the receipt"}
                    </Fact>
                    <Fact label="Data sources">
                      <span className={styles.badges}>
                        {c.dependencies.length ? c.dependencies.map((d) => <ValueBadge key={d.name} category="dep" value={d.state} label={d.name} />) : "—"}
                      </span>
                    </Fact>
                    <Fact label="Quota (grant)">{c.grant.quota ? `${c.grant.quota.limit.toLocaleString("en-GB")} per ${c.grant.quota.window}` : "—"}</Fact>
                    <Fact label="Rating (grant)">
                      {c.grant.rating_profile || "—"}
                      {c.price && (
                        <span className={styles.sub} style={{ display: "block", fontWeight: 400 }}>
                          list price {c.price.amount} {c.price.currency} {c.price.unit.replaceAll("_", " ")} (illustrative)
                        </span>
                      )}
                    </Fact>
                    <Fact label="Grant">
                      <span className={styles.mono}>{c.grant.grant_id}</span>
                      <span className={styles.sub} style={{ display: "block", fontWeight: 400 }}>
                        from {c.grant.valid_from.slice(0, 10)}{c.grant.valid_to ? ` to ${c.grant.valid_to.slice(0, 10)}` : ""} · {c.grant.origin_label}
                      </span>
                    </Fact>
                  </div>
                  {delivery && (
                    <div id="subscription" className="flex flex-col gap-2" style={{ marginTop: 12 }}>
                      <div className={`${styles.kv} ${styles.kvOne}`}>
                        <Fact label="Destination the CSP calls">
                          <span className={styles.mono}>{h.callback_url}</span>
                          <span className={styles.sub} style={{ display: "block", fontWeight: 400 }}>{h.callback_owner}</span>
                        </Fact>
                        <Fact label="Subscriptions" tip="push_subscriptions">
                          {delivery.registered ? `${delivery.subscriptions.filter((s) => s.status === "active").length} active` : "not registered yet"}
                        </Fact>
                      </div>
                      {delivery.subscriptions.length > 0 ? (
                        <ul className={`${styles.subscriptionList} subscription-list`}>
                          {delivery.subscriptions.map((s) => (
                            <li key={s.subscription_id} data-subscription={s.subscription_id} data-status={s.status}>
                              <span className={styles.mono}>{s.subscription_id}</span> · {s.subscriber_id} · {s.product} · {s.status}
                              {s.ended ? ` (${s.ended.replaceAll("_", " ").toLowerCase()})` : ""} · {s.events_sent} sent
                              {s.max_events ? ` of ${s.max_events}` : ""} · {s.created_via === "api" ? "CAMARA API" : "seeded"}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <Empty>Events reach this application once it subscribes through the CAMARA subscriptions API.</Empty>
                      )}
                    </div>
                  )}
                  <div className={styles.foot} style={{ marginTop: 8 }} id="policy-caption">{APPLICATION.policyCaption}</div>
                </>
              ) : (
                <Empty>Choose an environment where this application has a grant to see the rules its calls are governed by.</Empty>
              )}
            </div>
            </div>
          </Tile>

          <Tile id="run-single-event" step={2} title={APPLICATION.singleEvent} tip="scenarios" bodyClassName={styles.runBody}
            sub={<span className={`${styles.stepOneText} run-hint`}>{APPLICATION.stepText.run}</span>}>
            <RunSingleEvent environment={envLabel} options={runOptionsFor(c?.product_id, events.options)} productId={c?.product_id} agentsSuspended={w.agents_suspended}
              key={`${w.application_id}:${w.environment}:${c?.product_id}`} />
          </Tile>
          </div>

          <div className={`${styles.appMid} call-panels`} id="call-panels">
            <StepHeading id="step-view" step={3} title={APPLICATION.stepTitles.view} sub={APPLICATION.stepText.view} />
            <CallPanels productId={c?.product_id} sample={w.sample} />
          </div>

          <RightRail productId={c?.product_id} kind={c?.kind} />
        </div>

        <Explainer id="on-mongodb" title={explainer.title}>
          <p><Rich parts={explainer.requestPath} /></p>
          <Diagram spec={explainer.diagram} src={explainer.diagramSrc} />
          <p><Rich parts={explainer.subscriptionPath} /></p>
        </Explainer>

        <Tile id="runtime" title={APPLICATION.runtime} tip="trace_dimensions" minimized
          sub={`One list for this application in ${envLabel.toLowerCase()}: every call and every delivery, each with its receipt. Select a row for its evidence.`}>
          <LiveLedger />
        </Tile>

        {FACE.app.preproductionAccess && w.access && (
          <Tile id="preproduction-access" title="Preproduction access" tip="access"
            sub="Ask to test a certified or live product here: the operator approves it at the desk. Test-only, whitelisted numbers, never billed.">
            <AccessRequest applicationId={w.application_id} access={w.access} />
          </Tile>
        )}
      </div>
    </LiveProvider>
  );
}
