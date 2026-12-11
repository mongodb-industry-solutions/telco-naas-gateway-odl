"use client";

// The compose form: an adapter (a CAMARA API, or operator-defined), a name and line id, the tiers, and for an
// operator-defined line its first fields. Compose asks the desk (POST /api/desk/lines) and opens the line's first
// step; a refusal is shown as the desk said it.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { TextField } from "@via-ds/components/text-field";
import { sendDesk } from "@/lib/desk";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

function slug(text) {
  return text.toLowerCase().replace(/\(.*?\)/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
}

export default function ComposeForm({ options }) {
  const router = useRouter();
  const preset = options.field;
  const first = preset ? "operator-defined" : (options.adapters.find((a) => a.key === "device-swap") || options.adapters[0]).key;
  const [key, setKey] = useState(first);
  const [name, setName] = useState(preset ? "" : "");
  const [line, setLine] = useState("");
  const [lineTouched, setLineTouched] = useState(false);
  const [tiers, setTiers] = useState(["standard", "premium"]);
  const [fields, setFields] = useState(preset ? [preset.field_id] : []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const adapter = options.adapters.find((a) => a.key === key);
  const operatorDefined = key === "operator-defined";

  function rename(v) {
    setName(v);
    if (!lineTouched) setLine(slug(v));
  }
  function toggle(list, set, v) {
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  }

  async function compose() {
    setBusy(true);
    setError(null);
    const body = { line, name, api: operatorDefined ? null : key, tiers, fields: operatorDefined ? fields : [] };
    const r = await sendDesk("lines", body);
    setBusy(false);
    if (!r.ok) {
      setError(r.reason);
      return;
    }
    router.push(`/studio/${r.line}/${operatorDefined ? "sources" : "product"}`);
    router.refresh();
  }

  return (
    <div className={styles.form} style={{ maxWidth: "none" }}>
      <div className={styles.choices} role="radiogroup" aria-label="Built on" id="compose-adapters">
        {options.adapters.map((a) => {
          const disabled = !a.contract_available;
          return (
            <label key={a.key} className={`${styles.choice} ${a.key === key ? styles.on : ""} ${disabled ? styles.off : ""}`}
              data-adapter={a.key}>
              <input type="radio" name="adapter" value={a.key} checked={a.key === key} disabled={disabled}
                onChange={() => setKey(a.key)} />
              <span className={styles.choiceText}>
                <strong>{a.name}</strong>
                <span className={ui.sub}>{a.description}</span>
                <span className={ui.sub}>
                  {a.contract ? `CAMARA ${a.contract.directory} ${a.contract.pin}` : "Not a CAMARA API: the contract is generated"}
                  {a.lines.length ? ` · lines on it: ${a.lines.join(", ")}` : ""}
                  {!a.served ? " · the answer service doesn't serve it yet" : ""}
                </span>
                {disabled && <span className={ui.sub}>{a.contract_reason}</span>}
              </span>
            </label>
          );
        })}
      </div>

      <div className={styles.form}>
        <TextField label="Name" value={name} onChange={rename} id="compose-name" description="What buyers see, e.g. Device Swap." />
        <TextField label="Line id" value={line} onChange={(v) => { setLine(v); setLineTouched(true); }} id="compose-line-id"
          description={`Its address in the Studio and its products' ids (${line || "line"}-standard, ${line || "line"}-premium). Lower-case letters, digits and hyphens.`} />
        <div role="group" aria-label="Tiers" className={styles.choices} id="compose-tiers">
          {options.tiers.map((t) => (
            <label key={t} className={`${styles.choice} ${tiers.includes(t) ? styles.on : ""}`} data-tier={t}>
              <input type="checkbox" checked={tiers.includes(t)} onChange={() => toggle(tiers, setTiers, t)} />
              <span className={styles.choiceText}>
                <strong>{t === "standard" ? "Standard" : "Premium"}</strong>
                <span className={ui.sub}>
                  {t === "standard"
                    ? operatorDefined ? "Exactly the fields you select." : "The CAMARA contract, locked: nothing beyond the standard on the wire."
                    : "Adds declared operator fields (as-of, data status, receipt reference), marked as extensions."}
                </span>
              </span>
            </label>
          ))}
        </div>
        {operatorDefined && (
          <fieldset className={ui.panel} id="compose-fields" style={{ margin: 0 }}>
            <legend className={ui.sub}>First fields (more on the Sources step)</legend>
            {options.fields.map((f) => (
              <label key={f.field_id} className="flex items-center gap-2" data-field={f.field_id}>
                <input type="checkbox" checked={fields.includes(f.field_id)} onChange={() => toggle(fields, setFields, f.field_id)} />
                <span className={ui.mono}>{f.field_id}</span> <span className={ui.sub}>{f.description}</span>
              </label>
            ))}
          </fieldset>
        )}
        {error && <div className={`${styles.message} ${styles.error}`} id="compose-error">{error}</div>}
        {!options.desk.reachable && (
          <div className={`${styles.message} ${styles.error}`}>The desk isn&apos;t reachable at {options.desk.url}: start it with make desk.</div>
        )}
        <div className={styles.nav}>
          <span className={ui.sub}>{adapter ? `Built on ${adapter.name}.` : ""} Nothing is callable until it is validated and promoted.</span>
          <Button variant="primary" onPress={compose} isDisabled={busy || !name || !line || !tiers.length || !options.desk.reachable}
            id="compose-submit">
            {busy ? "Composing…" : "Compose"}
          </Button>
        </div>
      </div>
    </div>
  );
}
