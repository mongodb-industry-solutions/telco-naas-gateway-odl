"use client";

// The portfolio's products panel: master–detail. The environment pills pick which product
// lines the list shows (those placed there, as a card's "Placed in" did); the selected line's detail beside it:
// Description (per tier: purpose and kind, provenance, price, status, the document), Relies on (its data sources and
// their state), Output format (a sample response per tier) and "Open in the studio →".
// Output format is never typed: each tier's sample is the Studio's own, from its live preview route
// (GET /api/studio/line/{line}/preview) where that route can render the product, else the saved tier's preview
// (GET /api/studio/line/{line}?tier=, read-only), else "No sample response yet" (a draft with no contract, an
// operator-defined action with no preview). Boxes scroll on their own.
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import JsonPreview from "@/components/ui/JsonPreview";
import { BuildNote } from "@/lib/buildNotes";
import { plural } from "@/lib/fmt";
import ui from "@/components/ui/ui.module.css";
import styles from "./portfolio.module.css";

const ENVS = [
  { id: "sandbox", label: "Sandbox" },
  { id: "preproduction", label: "Pre-prod" },
  { id: "production", label: "Prod" },
];

async function sampleFor(line, tier) {
  const get = async (url) => {
    try {
      const r = await fetch(url, { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch {
      return null;
    }
  };
  const live = await get(`/api/studio/line/${encodeURIComponent(line)}/preview?tier=${encodeURIComponent(tier)}`);
  if (live?.preview) return { source: "live preview", preview: live.preview };
  const saved = await get(`/api/studio/line/${encodeURIComponent(line)}?tier=${encodeURIComponent(tier)}`);
  if (saved?.preview) return { source: "saved tier", preview: saved.preview };
  return { source: "none", preview: null };
}

function Samples({ line, tiers }) {
  const [samples, setSamples] = useState({});
  const key = `${line}:${tiers.map((t) => t.product_id).join(",")}`;
  useEffect(() => {
    let live = true;
    setSamples({});
    Promise.all(tiers.map(async (t) => [t.product_id, await sampleFor(line, t.tier)])).then((rows) => {
      if (live) setSamples(Object.fromEntries(rows));
    });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <div className="flex flex-col gap-2 output-format">
      {tiers.map((t) => {
        const s = samples[t.product_id];
        return (
          <div key={t.product_id} data-sample-tier={t.product_id} data-sample-source={s?.source}>
            {!s ? <div className={ui.sub}><strong>{t.tier}</strong>: rendering…</div>
              : s.preview ? (
                <JsonPreview preview={s.preview} label={`${t.tier} · ${s.preview.operation.method} ${s.preview.operation.path}`} />
              ) : (
                <div className={ui.sub}><strong>{t.tier}</strong>: No sample response yet.</div>
              )}
          </div>
        );
      })}
    </div>
  );
}

export default function ProductsPanel({ lines }) {
  const [env, setEnv] = useState("sandbox");
  const shown = useMemo(() => lines.filter(({ tiers }) => tiers[0].environments.includes(env)), [lines, env]);
  const [picked, setPicked] = useState(lines[0]?.line);
  const current = shown.find((l) => l.line === picked) || shown[0];
  const pr = current?.tiers[0];

  return (
    <Region id="products" title="Products" tip="status_lifecycle" className="products-panel"
      actions={
        <nav className={ui.selector} aria-label="Environment" style={{ marginBottom: 0 }}>
          {ENVS.map((e) => (
            <a key={e.id} href="#products" onClick={(ev) => { ev.preventDefault(); setEnv(e.id); }}
              className={e.id === env ? ui.on : undefined} data-env={e.id}>{e.label}</a>
          ))}
        </nav>
      }
      foot="Prices and quotas are illustrative.">
      <div className={styles.master}>
        <ul className={`${styles.list} ${ui.scrollBoxTall} product-list`} aria-label="Product lines">
          {shown.map(({ line, tiers }) => (
            <li key={line}>
              <button type="button" className={`${styles.listItem} ${line === current?.line ? styles.on : ""}`}
                onClick={() => setPicked(line)} data-line={line} aria-current={line === current?.line}>
                {tiers[0].name.replace(" (premium)", "")}
              </button>
            </li>
          ))}
          {shown.length === 0 && <li className={ui.sub}>No product line is placed in this environment.</li>}
        </ul>

        {current && (
          <div className={`${styles.detail} product-detail`} data-line={current.line}>
            <div className={styles.cols}>
              <section className={`${styles.col} ${ui.scrollBoxTall}`} aria-label="Description">
                <h3>Description</h3>
                <div className={`${ui.sub} product-provenance`} data-product={pr.product_id}>{pr.provenance}</div>
                <div className={ui.sub}>
                  {pr.purpose_label} · {pr.kind}
                  {pr.camara_api ? ` · CAMARA ${pr.camara_api}` : pr.contract_mode === "operator-defined" ? " · operator-defined" : ""}
                </div>
                <BuildNote block keep>{pr.build_note}</BuildNote>
                {/* a product line's tiers, each its own catalog entry */}
                <div className="flex flex-col gap-2 product-tiers">
                  {current.tiers.map((t) => (
                    <div key={t.product_id} className={styles.tier} data-product-tier={t.product_id}>
                      <div className="flex flex-wrap items-center justify-between gap-1">
                        <strong>{t.tier}</strong>
                        <span className={ui.badges}>
                          <ValueBadge category="status" value={t.status} />
                          {t.market && <ValueBadge category="market" value={t.market} label={t.market === "live" ? "Live" : "Sandbox beta"} />}
                          <DocButton collection="products" docKey={t.product_id} label="" />
                        </span>
                      </div>
                      <div className={ui.sub}>£{t.price.amount} {t.price.unit.replaceAll("_", " ")} · {plural(t.grants_active, "active grant")}</div>
                      {t.next_step && <BuildNote block>{t.next_step}</BuildNote>}
                    </div>
                  ))}
                </div>
              </section>

              <section className={`${styles.col} ${ui.scrollBoxTall}`} aria-label="Relies on">
                <h3>Relies on</h3>
                <div className={`${ui.badges} product-relies`}>
                  {pr.dependencies.map((d) => (
                    <ValueBadge key={d.dependency_id} category="dep" value={d.state || "unknown"} label={d.name} />
                  ))}
                </div>
              </section>

              <section className={`${styles.col} ${ui.scrollBoxTall}`} aria-label="Output format">
                <h3>Output format</h3>
                <Samples line={current.line} tiers={current.tiers} />
              </section>
            </div>
            <div className={styles.detailFoot}>
              <Link href={`/studio/${current.line}/${current.tiers.every((t) => t.status === "draft") ? "product" : "release"}`}>Open in the studio →</Link>
            </div>
          </div>
        )}
      </div>
    </Region>
  );
}
