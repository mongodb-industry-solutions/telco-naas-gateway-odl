"use client";

// A receipt's evidence, as recorded and never reconstructed (GET /api/trace/{id}). It splits what Runtime.js
// showed in one panel: the five dimensions are the right rail's collapsible cards (`Dimensions`), and the rest (the
// receipt's header, an action's promise, a delivery's attempts, the feeds at the decision, the answer as returned) stays
// with the ledger (`Evidence`). Moved, not rewritten.
import { Fragment, useState } from "react";
import Tip from "@/components/Tip";
import ValueBadge from "@/components/ui/ValueBadge";
import JsonPreview from "@/components/ui/JsonPreview";
import DocButton from "@/components/ui/DocButton";
import { age } from "@/lib/fmt";
import styles from "@/components/ui/ui.module.css";

// One dimension: its label, ⓘ and state badge always show, with the caption; the facts fold open
function Dim({ label, tip, category, state, caption, children }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`${styles.dim} ${styles.dimCard} dim`} data-open={open ? "yes" : "no"}>
      <div className={styles.dimHead}>
        <button type="button" className={`${styles.tileToggle} dim-toggle`} aria-expanded={open} aria-label={`${open ? "Fold" : "Open"} ${label}`}
          onClick={() => setOpen((o) => !o)}>
          <span aria-hidden="true">{open ? "▾" : "▸"}</span>
        </button>
        <span className={styles.factLabel}>{label}</span> <Tip k={tip} />
        <span className={styles.dimState}><ValueBadge category={category} value={state} /></span>
      </div>
      {caption && <span className={`${styles.sub} dim-caption`}>{caption}</span>}
      <div hidden={!open} className={styles.dimFacts}>
        <dl className={styles.dl}>{children}</dl>
      </div>
    </div>
  );
}

// An action receipt: the outcome the application was given, what was promised, and what the fulfilment layer said,
// verbatim. The layer's reasons name its inventory, so they are here, on the receipt, and never on the wire.
function ActionTrace({ a }) {
  return (
    <div className={`${styles.panel} trace-action`} style={{ marginTop: 8 }}>
      <div className="flex flex-wrap items-center gap-1">
        <span className={styles.badgeLabel}>Action</span> <Tip k="action_receipt" />
        <span className={styles.mono}>{(a.event || "").replaceAll("_", " ").toLowerCase()}</span>
        {a.outcome && <ValueBadge category="outcome" value={a.outcome} />}
        {a.layer?.layer && <ValueBadge category="layer" value={a.layer.layer} />}
      </div>
      <dl className={styles.dl}>
        {a.site_order_id && <><dt>Site order</dt><dd className={styles.mono}>{a.site_order_id}</dd></>}
        {a.session_id && <><dt>Session</dt><dd className={styles.mono}>{a.session_id}</dd></>}
        <dt>Promised</dt>
        <dd className="trace-promise">{a.promised ? Object.entries(a.promised).map(([k, v]) => `${k.replaceAll("_", " ")} ${Array.isArray(v) ? v.join(", ") : v}`).join(" · ") : "nothing: the order was not delivered"}</dd>
        {a.layer && (
          <>
            <dt>Layer&apos;s references</dt>
            <dd className={styles.mono}>{["intent_ref", "plan_ref", "overlay_ref"].filter((k) => a.layer[k]).map((k) => `${k.replace("_ref", "")} ${a.layer[k]}`).join(" · ") || "—"}{a.layer.state ? ` · ${a.layer.state}` : ""}</dd>
          </>
        )}
        <dt>Layer&apos;s reasons</dt>
        <dd className="trace-reasons">
          {a.reasons.length
            ? <ul style={{ margin: 0, paddingLeft: 16 }}>{a.reasons.map((r, i) => <li key={i}><span className={styles.mono}>{r.code}</span> · {r.target}: {r.detail}</li>)}</ul>
            : "none: the layer raised no objection, or was not asked"}
        </dd>
      </dl>
    </div>
  );
}

// The five dimensions, in the right rail's order
export function Dimensions({ t }) {
  const d = t.dimensions;
  return (
    <div className={`${styles.dimStack} dimensions`}>
      <Dim label="Result" tip="dim_result" category="result" state={d.result.state} caption={d.result.caption}>
        <dt>Data status</dt><dd>{(d.result.data_status || "—").toLowerCase()}</dd>
      </Dim>
      <Dim label="Authorization" tip="dim_authorization" category="auth" state={d.authorization.state} caption={d.authorization.caption}>
        <dt>Reasons</dt><dd>{d.authorization.reasons.join(", ") || "none"}</dd>
        <dt>Policy</dt><dd className={styles.mono}>{d.authorization.policy_version || "—"}</dd>
        {d.authorization.legal_basis && <><dt>Legal basis</dt><dd>{d.authorization.legal_basis.replaceAll("_", " ")} (the product&apos;s)</dd></>}
      </Dim>
      <Dim label="Readiness" tip="dim_readiness" category="ready" state={d.readiness.state} caption={d.readiness.caption}>
        <dt>Data age</dt><dd>{age(d.readiness.watermark_age_ms)}{d.readiness.objective_ms ? ` / ≤ ${age(d.readiness.objective_ms)}` : ""}</dd>
        <dt>Source lag</dt><dd>{d.readiness.source_lag_ms ?? "—"} ms</dd>
        {Object.entries(d.readiness.as_of).map(([fam, ts]) => (
          <Fragment key={fam}><dt>as-of {fam}</dt><dd className={styles.mono}>{ts}</dd></Fragment>
        ))}
        {d.readiness.held_ms != null && <><dt>Held</dt><dd>{age(d.readiness.held_ms)} (governance)</dd></>}
        {d.readiness.late && <><dt>Late</dt><dd>behind a newer fact</dd></>}
        {d.readiness.inventory_version && <><dt>Generation</dt><dd className={styles.mono}>{d.readiness.inventory_version}</dd></>}
      </Dim>
      <Dim label="Transport" tip="dim_transport" category="transport" state={d.transport.state} caption={d.transport.caption}>
        <dt>HTTP</dt><dd>{d.transport.http_status || "—"}{d.transport.error_code ? ` · ${d.transport.error_code}` : ""}</dd>
        <dt>Attempt</dt><dd>{d.transport.attempt || "—"}</dd>
        <dt>Correlation</dt><dd className={styles.mono}>{d.transport.correlation_id || "—"}</dd>
        {d.transport.source && (
          <>
            <dt>Source call</dt>
            <dd className="trace-source-call">
              {d.transport.source.state.toLowerCase()} · HTTP {d.transport.source.http_status ?? "none"} · {d.transport.source.latency_ms} ms
              {d.transport.source.attempts > 1 ? ` · ${d.transport.source.attempts} attempts` : ""}
              {d.transport.source.error ? ` · ${d.transport.source.error}` : ""}
            </dd>
          </>
        )}
      </Dim>
      <Dim label="Rating" tip="dim_rating" category="rating" state={d.rating.state} caption={d.rating.caption}>
        <dt>Unit</dt><dd>{(d.rating.unit || "—").replaceAll("_", " ")}</dd>
        <dt>Amount</dt><dd>{d.rating.amount != null ? `${d.rating.amount} ${d.rating.currency}` : "—"}</dd>
        {d.rating.reason && <><dt>Reason</dt><dd>{d.rating.reason}</dd></>}
        {d.rating.cost_centre && <><dt>Cost centre</dt><dd className={styles.mono}>{d.rating.cost_centre}</dd></>}
      </Dim>
    </div>
  );
}

// Everything else the receipt records, shown with the ledger
export function Evidence({ t }) {
  const d = t.dimensions;
  return (
    <>
      <div>
        <h3 style={{ margin: "0 0 4px" }}>
          <span className={styles.mono}>{t.receipt_id}</span> · {t.kind} <span className={styles.mono}>{t.output_id}</span>
        </h3>
        <div className={`${styles.sub} flex flex-wrap items-center gap-1`}>
          {t.product} · <span className={styles.mono}>{t.api_version || "—"}{t.release_id ? ` · ${t.release_id}` : ""}</span> ·
          <ValueBadge category="env" value={t.environment} />· principal <span className={styles.mono}>{t.principal || "—"}</span>
          {t.caller ? ` (${t.caller})` : ""}{t.token_id ? <> · token <span className={styles.mono}>{t.token_id}</span></> : null} ·{" "}
          {t.route === "direct" ? "direct" : t.route === "internal" ? "internal channel" : `via ${t.partner || "partner"}`} · {(t.attribution_basis || "unknown").replaceAll("_", " ")} · {t.ts}
          <DocButton collection="receipts" docKey={t.receipt_id} label="Receipt" />
        </div>
      </div>
      {t.action && <ActionTrace a={t.action} />}
      {t.delivery && (
        <div className={`${styles.sub} trace-delivery`} style={{ marginTop: 8 }}>
          <span className={styles.badgeLabel}>Delivery</span> <Tip k="delivery_transport" />{" "}
          to <span className={styles.mono}>{t.delivery.callback}</span> ({t.delivery.owner}) · attempts{" "}
          <span className={styles.mono}>{t.delivery.attempts.map((a) => `${a.http_status ?? "no answer"} at ${(a.at || "").slice(11, 19)}`).join(" → ") || "none"}</span>
          {" "}· states <span className={styles.mono}>{t.delivery.history.map((h) => h.state).join(" → ")}</span>
        </div>
      )}
      {(d.readiness.dependencies || []).length > 0 && (
        <div className={`${styles.sub} flex flex-wrap items-center gap-1 trace-feeds`} style={{ marginTop: 8 }}>
          <span className={styles.badgeLabel}>Feeds at the decision</span> <Tip k="readiness_feeds" />
          {d.readiness.dependencies.map((f, i) => (
            <span key={f.dependency_id}>
              {i > 0 && "· "}<span className={styles.mono}>{f.dependency_id}</span>{f.role === "authorization" ? " (consent: the subscriber's protection)" : " (facts)"}{" "}
              {f.state}{f.age_ms != null ? `, ${age(f.age_ms)}` : ""}{f.objective_ms ? ` of ≤ ${age(f.objective_ms)}` : ""}{f.caption ? ` (${f.caption})` : ""}
            </span>
          ))}
        </div>
      )}
      <div className="grid grid-cols-12 gap-4" style={{ marginTop: 12 }}>
        <div className="col-span-12 lg:col-span-6">
          {t.answer ? <JsonPreview preview={t.answer} label="Answer as returned (the allow-listed fields)" />
            : <div className={styles.sub}>No answer body: nothing was returned beyond the status and code above.</div>}
        </div>
        <div className="col-span-12 lg:col-span-6">
          <dl className={styles.dl}>
            <dt>Sources read</dt><dd>{t.sources_read.join(", ") || "—"}</dd>
            <dt className="flex items-center gap-1">Subscriber <Tip k="edge_vs_store" /></dt><dd className={styles.mono}>{t.subscriber_ref || "—"}</dd>
          </dl>
        </div>
      </div>
    </>
  );
}
