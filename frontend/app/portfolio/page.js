// `/portfolio` Product portfolio: the four KPI tiles, the products panel
// (master–detail: the environment pills, a product line's description, what it relies on and its sample response),
// the explainer on standard, premium and subscription, source systems and data age, and how the ODL works.
// What the operator sells, what it rests on and whether that is current. "Ask the ledger" is the widget on every page.
import Tip from "@/components/Tip";
import { Grid, spanClass } from "@/components/ui/Region";
import Explainer from "@/components/ui/Explainer";
import { Rich } from "@/components/ui/Rich";
import Dependencies from "@/components/portfolio/Dependencies";
import ProductsPanel from "@/components/portfolio/ProductsPanel";
import { backend } from "@/lib/backend";
import { PORTFOLIO } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

function Kpi({ label, tip, children, id }) {
  return (
    <div id={id} className={`${styles.kpi} ${spanClass(3)} kpi`}>
      <div className={styles.kpiLabel}>
        {label} <Tip k={tip} />
      </div>
      {children}
    </div>
  );
}

// the portfolio's products grouped by product line, in the order they came (the narrative order)
function lines(products) {
  const out = [];
  for (const pr of products) {
    const line = pr.product_line || pr.product_id;
    const found = out.find((x) => x.line === line);
    if (found) found.tiers.push(pr);
    else out.push({ line, tiers: [pr] });
  }
  return out;
}

export default async function PortfolioPage() {
  const p = await backend("/api/portfolio");
  const k = p.kpis;
  const grants = Object.values(k.grants_by_environment).reduce((a, b) => a + b, 0);
  const std = PORTFOLIO.standardPremium;

  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>{PORTFOLIO.title}</h1>
        <div className={styles.sub}>
          {PORTFOLIO.sub} <Tip k="portfolio_join" />
        </div>
      </div>

      <Grid id="kpis">
        <Kpi label="Products" tip="kpi_products">
          <div className={styles.kpiValue}>{k.products}</div>
          <div className={styles.kpiBasis}>
            {Object.entries(k.products_by_status).sort(([a], [b]) => a.localeCompare(b)).map(([s, n]) => `${n} ${s}`).join(" · ")}
          </div>
        </Kpi>
        <Kpi label="Applications" tip="kpi_applications">
          <div className={styles.kpiValue}>{k.applications}</div>
          <div className={styles.kpiBasis}>{k.applications_direct} direct · {k.applications_via_partner} via a partner</div>
        </Kpi>
        <Kpi label="Active grants" tip="kpi_grants">
          <div className={styles.kpiValue}>{grants}</div>
          <div className={styles.kpiBasis}>
            {k.grants_by_environment.production} production · {k.grants_by_environment.sandbox} sandbox (test-only)
          </div>
        </Kpi>
        <Kpi label="Sources within freshness objective" tip="kpi_sources" id="kpi-sources">
          {p.workspace_error ? (
            <>
              <div className={styles.kpiValue}>—</div>
              <div className={styles.kpiBasis}>stream processing status unavailable right now</div>
            </>
          ) : k.dependencies_connected ? (
            <>
              <div className={styles.kpiValue}>
                {k.dependencies_within_objective} <span className={styles.unit}>of {k.dependencies_connected} connected</span>
              </div>
              {k.dependencies_not_connected > 0 && (
                <div className={styles.kpiBasis}>{k.dependencies_not_connected} not yet connected</div>
              )}
            </>
          ) : (
            <>
              <div className={styles.kpiNone}>No source connected yet</div>
              <div className={styles.kpiBasis}>{k.dependencies_not_connected} not yet connected</div>
            </>
          )}
        </Kpi>
      </Grid>

      <ProductsPanel lines={lines(p.products)} />

      <Explainer id="meanings" title={std.title}>
        <ul>
          {std.items.map((item) => (
            <li key={item.name}><strong>{item.name}:</strong> <Rich parts={item.body} /></li>
          ))}
        </ul>
      </Explainer>

      <Dependencies initial={p} />

      <Explainer id="odl" title={PORTFOLIO.odl.title} diagram={PORTFOLIO.odl.diagram} diagramSrc={PORTFOLIO.odl.diagramSrc}>
        <p><Rich parts={PORTFOLIO.odl.body} /></p>
      </Explainer>
    </div>
  );
}
