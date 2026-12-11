// The state rail: on every step of a line, what is decided so far (built on, tiers and their status,
// fields chosen, the freshness objective, the offer) and what is missing before Validate, each item linking to its
// step. Read from the same GET as the page; every save refreshes it.
import Link from "next/link";
import ValueBadge from "@/components/ui/ValueBadge";
import Tip from "@/components/Tip";
import { age } from "@/lib/fmt";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

const KIND = {
  composed: "composed", edited: "edited", returned_to_draft: "returned to draft", removed: "removed",
  validated: "validated", promoted: "promoted", kept: "kept", deleted: "deleted",
};

export default function StateRail({ v }) {
  const head = v.tiers[0];
  const objective = v.tiers.map((t) => t.freshness.objective_watermark_age_ms).find((x) => x != null);
  const last = v.events[0];
  return (
    <aside className={`${styles.rail} state-rail`} id="state-rail" aria-label="State of this product line">
      <div>
        <h2>{v.name}</h2>
        <div className={ui.sub} id="rail-provenance">{v.provenance}</div>
        <div className={ui.sub}>
          {v.adapter?.contract_root === "gateway" ? `Operator API ${v.adapter.contract.pin}, asked at the answer: not a CAMARA API`
            : v.adapter?.contract ? `CAMARA ${v.adapter.name} ${v.adapter.contract.pin}` : v.api == null ? "Operator-defined: not a CAMARA API" : v.api}
        </div>
      </div>
      <div>
        <h3>Tiers</h3>
        {v.tiers.map((t) => (
          <div key={t.product_id} className={styles.tierRow} data-rail-tier={t.tier}>
            <span>{t.tier}</span>
            <ValueBadge category="status" value={t.status} />
          </div>
        ))}
      </div>
      <div id="rail-fields">
        <h3>Fields</h3>
        {v.fields.length ? (
          <ul>{v.fields.map((f) => <li key={f} className={ui.mono}>{f}</li>)}</ul>
        ) : <div className={ui.sub}>None selected yet.</div>}
      </div>
      <div>
        <h3>Policy</h3>
        <div>{head.purpose_label} · {head.legal_basis_required.replaceAll("_", " ")}</div>
        <div className={ui.sub}>freshness objective {objective != null ? age(objective) : "none (best effort)"}</div>
      </div>
      <div>
        <h3>Offer</h3>
        {v.tiers.map((t) => (
          <div key={t.product_id} className={ui.sub}>
            {t.tier}: £{t.price.amount} {t.price.unit.replaceAll("_", " ")} · {t.freshness.behaviour.replaceAll("_", " ")}
          </div>
        ))}
      </div>
      <div id="rail-missing">
        <h3>Before Validate <Tip k="before_validate" /></h3>
        {v.missing.length ? (
          <ul className={styles.missingList}>
            {v.missing.map((m, i) => (
              <li key={i} data-missing-step={m.step}><Link href={`/studio/${v.line}/${m.step}`}>{m.text}</Link></li>
            ))}
          </ul>
        ) : <div className={ui.sub}>Nothing missing in the composition.</div>}
      </div>
      {last && (
        <div id="rail-last-event">
          <h3>Last decision</h3>
          <div className={ui.sub}>
            {KIND[last.kind] || last.kind.replaceAll("_", " ")}{last.step ? ` (${last.step})` : ""} · {last.actor} ·{" "}
            {new Date(last.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
          </div>
        </div>
      )}
      {!v.desk.reachable && (
        <div className={`${styles.message} ${styles.error}`} id="rail-desk-down">The desk isn&apos;t reachable: changes can&apos;t be saved.</div>
      )}
    </aside>
  );
}
