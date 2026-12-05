"use client";

// The Offer's tiers side by side: price, unit, freshness behaviour, the application's refuse-if-stale option, and
// what each choice puts on the wire and on the bill. Editable while the line is a draft or validated (saved at the
// desk); read here from sandbox on, and for seeded lines.
import { useState } from "react";
import { Select, SelectItem } from "@via-ds/components/select";
import { TextField } from "@via-ds/components/text-field";
import SaveBar from "./SaveBar";
import StepLinks from "./StepLinks";
import useSave from "./useSave";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

const UNITS = { per_call: "per call", per_successful_answer: "per successful answer" };
const BEHAVIOUR = {
  best_effort: "Best effort: always answers; nothing beyond the contract on the wire; the as-of and readiness on the receipt.",
  answer_marked: "Answer marked: always answers; dataStatus on every answer, STALE with watermarkAgeMs beyond the objective. Billed: the application always knows how current it is.",
  refuse_if_stale: "Refuse if stale: beyond the objective it refuses with the declared 503 DATA_FRESHNESS_UNAVAILABLE, never billed.",
};
const WIRE = {
  best_effort: "the contract's body, nothing added",
  answer_marked: 'the body + "dataStatus": "CURRENT" | "STALE" (+ "watermarkAgeMs" when STALE)',
  refuse_if_stale: "beyond the objective: 503 DATA_FRESHNESS_UNAVAILABLE",
};

function declaresRefusal(t) {
  return (t.extension_errors || []).some((e) => e.status === 503 && e.code === "DATA_FRESHNESS_UNAVAILABLE");
}

export default function OfferForm({ v }) {
  const [tiers, setTiers] = useState(Object.fromEntries(v.tiers.map((t) => [t.tier, {
    amount: String(t.price.amount), unit: t.price.unit, behaviour: t.freshness.behaviour,
    buyer_may_refuse: declaresRefusal(t), marked: (t.extension_fields || []).length > 0,
  }])));
  const { save, busy, error } = useSave(v.line, "offer");
  const set = (tier, key, value) => setTiers({ ...tiers, [tier]: { ...tiers[tier], [key]: value } });
  const editable = v.editable;

  return (
    <div className="flex flex-col gap-3">
      <div className={styles.lines} id="offer-tiers">
        {v.tiers.map((t) => {
          const s = tiers[t.tier];
          const behaviours = s.marked ? ["answer_marked", "refuse_if_stale"] : ["best_effort"];
          return (
            <div key={t.product_id} className={`${styles.lineCard} offer-tier`} data-tier={t.tier}>
              <h3>{t.name}</h3>
              {editable ? (
                <>
                  <div className="flex flex-wrap gap-2">
                    <TextField label="Price (£)" value={s.amount} onChange={(x) => set(t.tier, "amount", x)} id={`offer-${t.tier}-amount`} />
                    <Select label="per" selectedKey={s.unit} onSelectionChange={(k) => k != null && set(t.tier, "unit", String(k))} id={`offer-${t.tier}-unit`}>
                      {Object.entries(UNITS).map(([k, label]) => <SelectItem key={k} id={k} textValue={label}>{label}</SelectItem>)}
                    </Select>
                  </div>
                  <Select label="Freshness behaviour" selectedKey={s.behaviour} isDisabled={behaviours.length === 1}
                    onSelectionChange={(k) => k != null && set(t.tier, "behaviour", String(k))} id={`offer-${t.tier}-behaviour`}>
                    {behaviours.map((b) => <SelectItem key={b} id={b} textValue={b.replaceAll("_", " ")}>{b.replaceAll("_", " ")}</SelectItem>)}
                  </Select>
                  {s.marked && s.behaviour === "answer_marked" && (
                    <label className="flex items-center gap-2" data-buyer-option={t.tier}>
                      <input type="checkbox" checked={s.buyer_may_refuse} onChange={(e) => set(t.tier, "buyer_may_refuse", e.target.checked)} />
                      <span>The buyer may choose refuse-if-stale (declares 503 DATA_FRESHNESS_UNAVAILABLE)</span>
                    </label>
                  )}
                </>
              ) : (
                <dl className={ui.dl}>
                  <dt>Price</dt><dd className="offer-price">£{t.price.amount} {UNITS[t.price.unit] || t.price.unit.replaceAll("_", " ")}</dd>
                  <dt>Freshness</dt><dd>{t.freshness.behaviour.replaceAll("_", " ")}</dd>
                  {declaresRefusal(t) && t.freshness.behaviour === "answer_marked" && (<><dt>Buyer&apos;s option</dt><dd>refuse if stale (503, never billed)</dd></>)}
                </dl>
              )}
              <div className={ui.sub}>{BEHAVIOUR[s.behaviour] || ""}</div>
              <div className={ui.mono} style={{ fontSize: 12 }} data-wire={t.tier}>On the wire: {WIRE[s.behaviour] || "—"}</div>
            </div>
          );
        })}
      </div>
      {editable ? (
        <SaveBar line={v.line} step="offer" busy={busy} error={error}
          onSave={() => save({ tiers: Object.fromEntries(Object.entries(tiers).map(([tier, s]) => [tier, {
            amount: Number(s.amount), unit: s.unit, behaviour: s.behaviour, buyer_may_refuse: s.buyer_may_refuse }])) })} />
      ) : <StepLinks line={v.line} step="offer" />}
    </div>
  );
}
