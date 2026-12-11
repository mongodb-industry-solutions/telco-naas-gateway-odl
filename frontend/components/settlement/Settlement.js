"use client";

// The Settlement page's regions: the five settlement lines, customer revenue by partner then application with the
// partner's configured share, internal chargeback by cost centre, the product mix, rated answers by freshness
// disclosure, refusals by reason, and who else reads this ledger. Every figure opens its receipts (fig.js).
import Region, { Grid } from "@/components/ui/Region";
import { BuildNote } from "@/lib/buildNotes";
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import RefusalsChart from "@/components/settlement/RefusalsChart";
import { Fig, money, n } from "@/components/settlement/fig";
import styles from "@/components/ui/ui.module.css";

const pct = (x) => `${Math.round(x * 1000) / 10}%`;

function counts(period, base, label) {
  return [
    { key: "calls", header: "Calls", align: "end", cell: (r) => <Fig value={r.calls} period={period} sel={base(r)} label={`${label(r)} calls`} /> },
    { key: "answered", header: "Answered", align: "end",
      cell: (r) => <Fig value={r.answered} period={period} sel={{ ...base(r), outcome: "answered" }} label={`${label(r)} answered`} /> },
    { key: "refused", header: "Refused", align: "end",
      cell: (r) => <Fig value={r.refused} period={period} sel={{ ...base(r), outcome: "refused" }} label={`${label(r)} refused`} /> },
  ];
}

function amount(period, base, label, field, rating, header) {
  return { key: field, header, align: "end",
    cell: (r) => <Fig isMoney value={r[field]} period={period} sel={{ ...base(r), rating }} label={`${label(r)} ${header}`} /> };
}

export default function Settlement({ v }) {
  const period = { id: v.period.id, cut: v.cut };
  const totals = v.totals;
  const lineSel = (r) => ({ line: r.line });
  const lineName = (r) => r.label;

  const partnerRows = v.partners.flatMap((p) => [
    { ...p.total, key: `p:${p.partner_id || "direct"}`, kind: "partner", name: p.name, partner: p.partner_id || "direct",
      share: p.share, partner_amount: p.partner_amount, operator_amount: p.operator_amount },
    ...p.applications.map((a) => ({ ...a, key: `a:${a.application_id}`, kind: "app", partner: p.partner_id || "direct" })),
  ]);
  const partnerSel = (r) => (r.kind === "partner" ? { line: "customer", partner: r.partner } : { line: "customer", application: r.application_id });
  const centreRows = v.cost_centres.flatMap((c) => [
    { ...c, key: `c:${c.cost_centre}`, kind: "centre", name: c.cost_centre || "No cost centre" },
    ...c.applications.map((a) => ({ ...a, key: `a:${a.application_id}`, kind: "app" })),
  ]);
  const centreSel = (r) => (r.kind === "centre" ? { line: "internal" } : { line: "internal", application: r.application_id });
  const fresh = v.freshness.by_status;
  const freshRows = [
    ...["CURRENT", "STALE"].map((s) => ({ key: s, answered: fresh[s]?.answered || 0, rated: fresh[s]?.rated || 0, sel: { data_status: s } })),
    { key: "not_answered", answered: v.freshness.not_answered, sel: { outcome: "not_answered" } },
  ];

  return (
    <div className="flex flex-col gap-4">
      <Grid id="settlement-totals">
        {[["Calls", totals.calls, {}], ["Answered", totals.answered, { outcome: "answered" }],
          ["Refused", totals.refused, { outcome: "refused" }]].map(([label, value, sel]) => (
          <div key={label} className={`${styles.kpi} col-span-12 sm:col-span-6 lg:col-span-3`}>
            <div className={styles.kpiLabel}>{label}</div>
            <div className={styles.kpiValue}><Fig value={value} period={period} sel={sel} label={label} /></div>
            <div className={styles.kpiBasis}>every line, {v.period.label.toLowerCase()}</div>
          </div>
        ))}
        <div className={`${styles.kpi} col-span-12 sm:col-span-6 lg:col-span-3`} id="kpi-revenue">
          <div className={styles.kpiLabel}>{v.revenue.label}</div>
          <div className={styles.kpiValue}>
            <Fig isMoney value={v.revenue.rated} period={period} sel={{ line: "revenue", rating: "RATED" }} label={v.revenue.label} />
          </div>
          <div className={styles.kpiBasis}>{n(v.revenue.rated_quantity)} rated answers, before the partner&apos;s share</div>
        </div>
      </Grid>

      <Region id="lines" title="The five settlement lines" tip="settlement_lines"
        actions={v.sample_rollup && <DocButton collection="usage_rollups" docKey={v.sample_rollup} label="A rollup" />}
        sub="Every call is on exactly one settlement line. Console and test calls are tests; only production answers are rated.">
        <BuildNote block keep>Console and harness calls are simulated traffic, kept apart from the rated lines.</BuildNote>
        <BoundedTable label="The five settlement lines" rows={v.lines} rowKey={(r) => r.line}
          columns={[
            { key: "line", header: "Settlement line", cell: (r) => (
              <span className="flex flex-col" style={{ minWidth: 300 }}><strong>{r.label}</strong><span className={styles.caption}>{r.what}</span></span>) },
            ...counts(period, lineSel, lineName),
            { key: "not_answered", header: "Not answered", align: "end",
              cell: (r) => <Fig value={r.not_answered} period={period} sel={{ line: r.line, outcome: "not_answered" }} label={`${r.label} not answered`} /> },
            amount(period, lineSel, lineName, "rated", "RATED", "Rated"),
            amount(period, lineSel, lineName, "chargeback", "INTERNAL_CHARGEBACK", "Chargeback"),
          ]} />
      </Region>

      <Grid>
        <Region id="partners" title="Customer revenue, by partner then application" tip="settlement_partners" span={12}
          sub="The customer line only. A partner's share is a parameter on its own document, configured for the demo.">
          <BoundedTable label="Customer revenue by partner and application" rows={partnerRows} rowKey={(r) => r.key}
            rowClassName={(r) => (r.kind === "partner" ? "settlement-partner" : "settlement-app")}
            columns={[
              { key: "name", header: "Partner · application", cell: (r) => (r.kind === "partner"
                ? <strong style={{ whiteSpace: "nowrap" }}>{r.name}</strong>
                : <span style={{ paddingLeft: 16, whiteSpace: "nowrap" }}>{r.name}</span>) },
              ...counts(period, partnerSel, (r) => r.name),
              amount(period, partnerSel, (r) => r.name, "rated", "RATED", "Revenue"),
              { key: "share", header: "Partner's share", align: "end", cell: (r) => (r.kind !== "partner" ? null
                : r.share == null ? <span className={styles.sub}>none</span>
                : <span className="flex flex-col items-end" data-share={r.share}>
                    <span>{money(r.partner_amount) || "–"}</span>
                    <span className={styles.caption}>{pct(r.share)}, a configured parameter</span>
                  </span>) },
              { key: "operator", header: "Operator keeps", align: "end", cell: (r) => (r.kind !== "partner" ? null
                : <span>{money(r.share == null ? r.rated : r.operator_amount) || "–"}</span>) },
            ]} />
        </Region>
      </Grid>

      <Grid>
        <Region id="cost-centres" title="Internal chargeback, by cost centre" tip="settlement_chargeback" span={6}
          sub="The operator's own channels: charged to the cost centre, not invoiced.">
          <BoundedTable label="Internal chargeback by cost centre" rows={centreRows} rowKey={(r) => r.key}
            columns={[
              { key: "name", header: "Cost centre · application", cell: (r) => (r.kind === "centre"
                ? <strong className={styles.mono}>{r.name}</strong>
                : <span style={{ paddingLeft: 16 }}>{r.name}</span>) },
              { key: "calls", header: "Calls", align: "end",
                cell: (r) => <Fig value={r.calls} period={period} sel={centreSel(r)} label={`${r.name} calls`} /> },
              amount(period, centreSel, (r) => r.name, "chargeback", "INTERNAL_CHARGEBACK", "Charged"),
            ]} />
        </Region>
        <Region id="freshness" title="Rated answers by freshness disclosure" tip="settlement_freshness" span={6}
          sub="A marked stale answer is still rated; a call not answered is never billed.">
          <BoundedTable label="Rated answers by freshness disclosure" rows={freshRows} rowKey={(r) => r.key}
            columns={[
              { key: "status", header: "Disclosure", cell: (r) => (r.key === "not_answered"
                ? <span>Not answered, not refused</span> : <span className={styles.mono}>{r.key}</span>) },
              { key: "answered", header: "Calls", align: "end",
                cell: (r) => <Fig value={r.answered} period={period} sel={r.sel} label={`${r.key} calls`} /> },
              { key: "rated", header: "Rated", align: "end", cell: (r) => (r.key === "not_answered"
                ? <span className={styles.sub}>never billed</span>
                : <Fig value={r.rated} period={period} sel={{ ...r.sel, rating: "RATED" }} label={`${r.key} rated`} />) },
            ]} />
        </Region>
      </Grid>

      <Grid>
        <Region id="products" title="Product mix" tip="settlement_products" span={12} sub="Every line, by product.">
          <BoundedTable label="Product mix" rows={v.products} rowKey={(r) => r.product_id}
            columns={[
              { key: "name", header: "Product", cell: (r) => (
                <span className="flex flex-col" style={{ minWidth: 240 }}>
                  <span>{r.name || <span className={styles.sub}>No longer in the catalog</span>}</span>
                  <span className={`${styles.caption} ${styles.mono}`}>{r.product_id}</span>
                </span>) },
              ...counts(period, (r) => ({ product: r.product_id }), (r) => r.name),
              amount(period, (r) => ({ product: r.product_id, line: "customer" }), (r) => r.name, "customer_rated", "RATED", "Customer revenue"),
            ]} />
        </Region>
      </Grid>

      <Region id="refusals" title="Refusals by reason" tip="settlement_refusals"
        sub="Every line. A refusal with two reasons counts under each; each bar opens its receipts.">
        <RefusalsChart period={period} refusals={v.refusals} />
      </Region>

      <Region id="assistant-identity" title="Who else reads this ledger" tip="settlement_assistant">
        <div>{v.assistant.says}</div>
      </Region>
    </div>
  );
}
