"use client";

// The premium tier's extension fields: the API's candidates (from its adapter), ticked when declared. dataStatus
// brings watermarkAgeMs with it; a field-backed one needs its field selected on Sources. Saved at the desk.
import { useState } from "react";
import SaveBar from "./SaveBar";
import StepLinks from "./StepLinks";
import useSave from "./useSave";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

export default function ContractForm({ v, premium }) {
  const declared = premium.extension_fields.map((e) => e.name);
  const [names, setNames] = useState(declared.filter((n) => n !== "watermarkAgeMs"));
  const { save, busy, error } = useSave(v.line, "contract");
  const toggle = (n) => setNames(names.includes(n) ? names.filter((x) => x !== n) : [...names, n]);
  const shown = v.candidates.filter((c) => c.name !== "watermarkAgeMs");

  return (
    <div className="flex flex-col gap-3">
      <div className={styles.choices} id="extension-candidates">
        {shown.map((c) => (
          <label key={c.name} className={`${styles.choice} ${names.includes(c.name) ? styles.on : ""} ${!c.available || !v.editable ? styles.off : ""}`}
            data-candidate={c.name}>
            <input type="checkbox" checked={names.includes(c.name)} disabled={!c.available || !v.editable} onChange={() => toggle(c.name)} />
            <span className={styles.choiceText}>
              <strong className={ui.mono}>{c.name}{c.name === "dataStatus" ? " (+ watermarkAgeMs)" : ""}</strong>
              <span className={ui.sub}>{c.note}</span>
              <span className={ui.sub}>{c.field_id ? `carries ${c.field_id}${c.available ? "" : ": select it on Sources first"}` : "operator field: describes the gateway's evidence, not the subscriber"}</span>
            </span>
          </label>
        ))}
      </div>
      {v.editable
        ? <SaveBar line={v.line} step="contract" busy={busy} error={error} onSave={() => save({ extension_fields: names })} />
        : <StepLinks line={v.line} step="contract" />}
    </div>
  );
}
