// `/studio` the catalog: product lines, their tiers stacked, each tier's status, where each came from.
// One job: choose a line, or compose a new one. A draft line opens on its first incomplete step; anything further
// along opens on Release. `/studio?product=x` (older links, the portfolio's story) lands on that product's line.
import Link from "next/link";
import { redirect } from "next/navigation";
import Tip from "@/components/Tip";
import Region from "@/components/ui/Region";
import BaselineButton from "@/components/studio/BaselineButton";
import StudioExplainer from "@/components/studio/StudioExplainer";
import ValueBadge from "@/components/ui/ValueBadge";
import { backend } from "@/lib/backend";
import { BuildNote } from "@/lib/buildNotes";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

function money(price) {
  return price ? `${price.currency === "GBP" ? "£" : ""}${price.amount} ${price.unit.replaceAll("_", " ")}` : "";
}

export default async function StudioCatalogPage({ searchParams }) {
  const { product, op } = await searchParams;
  if (product) {
    const s = await backend(`/api/studio?product=${encodeURIComponent(product)}`);
    const tier = s.product?.tier;
    const q = new URLSearchParams(Object.entries({ tier, op }).filter(([, v]) => v)).toString();
    redirect(`/studio/${s.line}/contract${q ? `?${q}` : ""}`);
  }
  const { lines, desk } = await backend("/api/studio/lines");

  return (
    <div className="flex flex-col gap-4">
      <div className={ui.pageHead}>
        <h1>Product studio</h1>
        <div className={ui.sub}>
          A product is a selection of governed fields, a contract and an offer, composed here and promoted through
          sandbox, preproduction and production. <Tip k="studio" />
        </div>
      </div>

      <Region id="catalog" title="Product lines" tip="product_line"
        sub="One product line per product; each tier is its own catalog entry, with its own address, price and freshness behaviour."
        actions={
          <>
            <Link href="/studio/registry" className={styles.actionLink} id="open-registry">Registry: what we have →</Link>
            <Link href="/studio/new" id="compose-line" className={styles.primaryLink}>Compose a product line</Link>
          </>
        }>
        {!desk.reachable && (
          <div className={`${styles.message} ${styles.error}`} id="desk-down">
            The desk isn&apos;t reachable at {desk.url}, so nothing can be composed or saved. Start it with make desk.
          </div>
        )}
        <div className={styles.lines}>
          {lines.map((l) => (
            <div key={l.line} className={`${styles.lineCard} line-card`} data-line={l.line} data-origin={l.origin}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3>{l.name}</h3>
                <span className={ui.sub}>{l.api_label}</span>
              </div>
              {l.tiers.map((t) => (
                <div key={t.product_id} className={styles.tierRow} data-product={t.product_id}>
                  <span>{t.tier} <span className={ui.sub}>{money(t.price)}</span></span>
                  <span className="flex items-center gap-1">
                    {t.market && <ValueBadge category="market" value={t.market} label={t.market === "live" ? "Live" : "Sandbox beta"} />}
                    <ValueBadge category="status" value={t.status} />
                  </span>
                </div>
              ))}
              <div className={ui.sub}>
                <span className="line-provenance" data-kept={l.kept ? "yes" : "no"}>{l.provenance}</span>
                {l.delivery === "push" ? " · push" : ""}
              </div>
              <Link href={l.href} className="line-open">Open →</Link>
            </div>
          ))}
        </div>
        <BaselineButton />
        <BuildNote block>Validate and promote arrive with the release tools; the offer becomes editable with the offer tools.</BuildNote>
      </Region>
      <StudioExplainer k="catalog" />
    </div>
  );
}
