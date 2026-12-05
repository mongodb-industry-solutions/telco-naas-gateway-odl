"use client";

// Step 4's form. A purpose some selected field doesn't allow is offered but marked (Validate refuses it); the
// objective applies to the tiers that promise one (best effort promises none). Saved at the desk.
import { useState } from "react";
import { Select, SelectItem } from "@via-ds/components/select";
import { TextField } from "@via-ds/components/text-field";
import SaveBar from "./SaveBar";
import useSave from "./useSave";
import styles from "./studio.module.css";

const WINDOWS = ["minute", "hour", "day"];

export default function PolicyForm({ v }) {
  const head = v.tiers[0];
  const promising = v.tiers.some((t) => t.freshness.behaviour !== "best_effort");
  const objective = v.tiers.map((t) => t.freshness.objective_watermark_age_ms).find((x) => x != null);
  const [purpose, setPurpose] = useState(head.purpose);
  const [basis, setBasis] = useState(head.legal_basis_required);
  const [ms, setMs] = useState(objective != null ? String(objective) : "2000");
  const [limit, setLimit] = useState(String(head.quota_default?.limit ?? 1000));
  const [window, setWindow] = useState(head.quota_default?.window ?? "day");
  const { save, busy, error } = useSave(v.line, "policy");

  return (
    <div className={styles.form}>
      <Select label="Purpose" selectedKey={purpose} onSelectionChange={(k) => k != null && setPurpose(String(k))} id="policy-purpose">
        {v.purposes.map((p) => (
          <SelectItem key={p.purpose} id={p.purpose} textValue={p.label}>
            {p.label}{p.allowed_by_all ? "" : " (a selected field doesn't allow it)"}
          </SelectItem>
        ))}
      </Select>
      <Select label="Legal basis required" selectedKey={basis} onSelectionChange={(k) => k != null && setBasis(String(k))} id="policy-basis">
        {v.legal_bases.map((b) => <SelectItem key={b} id={b} textValue={b.replaceAll("_", " ")}>{b.replaceAll("_", " ")}</SelectItem>)}
      </Select>
      {promising && (
        <TextField label="Freshness objective (ms)" value={ms} onChange={setMs} id="policy-objective"
          description="How far behind the facts may be before a premium answer is marked STALE. Standard is best effort and promises none." />
      )}
      <div className="flex flex-wrap gap-3">
        <TextField label="Default quota" value={limit} onChange={setLimit} id="policy-quota-limit" />
        <Select label="per" selectedKey={window} onSelectionChange={(k) => k != null && setWindow(String(k))} id="policy-quota-window">
          {WINDOWS.map((w) => <SelectItem key={w} id={w} textValue={w}>{w}</SelectItem>)}
        </Select>
      </div>
      <SaveBar line={v.line} step="policy" busy={busy} error={error}
        onSave={() => save({ purpose, legal_basis_required: basis, quota_default: { limit: Number(limit), window },
          ...(promising ? { objective_watermark_age_ms: Number(ms) } : {}) })} />
    </div>
  );
}
