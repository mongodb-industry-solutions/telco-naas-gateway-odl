"use client";

// Step 1's form: name, what the line answers, and its tiers (adding premium composes its catalog entry; removing a
// tier removes that draft entry). Saved at the desk.
import { useState } from "react";
import { TextField } from "@via-ds/components/text-field";
import SaveBar from "./SaveBar";
import useSave from "./useSave";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

export default function ProductForm({ v }) {
  const [name, setName] = useState(v.name);
  const [description, setDescription] = useState(v.description || "");
  const [tiers, setTiers] = useState(v.tiers.map((t) => t.tier));
  const { save, busy, error } = useSave(v.line, "product");
  const toggle = (t) => setTiers(tiers.includes(t) ? tiers.filter((x) => x !== t) : [...tiers, t]);

  return (
    <div className={styles.form}>
      <TextField label="Name" value={name} onChange={setName} id="product-name" />
      <TextField label="What it answers" value={description} onChange={setDescription} id="product-description" />
      <div role="group" aria-label="Tiers" className={styles.choices} id="product-tiers">
        {["standard", "premium"].map((t) => (
          <label key={t} className={`${styles.choice} ${tiers.includes(t) ? styles.on : ""}`} data-tier={t}>
            <input type="checkbox" checked={tiers.includes(t)} onChange={() => toggle(t)} />
            <span className={styles.choiceText}>
              <strong>{t === "standard" ? "Standard" : "Premium"}</strong>
              <span className={ui.sub}>{`${v.line}-${t}`}</span>
            </span>
          </label>
        ))}
      </div>
      <SaveBar line={v.line} step="product" busy={busy} error={error} disabled={!name.trim() || !tiers.length}
        onSave={() => save({ name, description, tiers })} />
    </div>
  );
}
