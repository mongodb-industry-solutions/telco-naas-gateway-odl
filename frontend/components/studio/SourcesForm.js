"use client";

// Step 2's form: one bounded table per source, a checkbox per field. Locked rows (the CAMARA contract's) are ticked
// and fixed, with the reason on hover; rows that can't be selected say why. Operator-defined fields choose the form
// they leave in. Selecting a row opens its registry detail below. Saved at the desk, which enforces the same rules.
import { useState } from "react";
import ValueBadge from "@/components/ui/ValueBadge";
import BoundedTable from "@/components/ui/BoundedTable";
import DocButton from "@/components/ui/DocButton";
import SaveBar from "./SaveBar";
import StepLinks from "./StepLinks";
import LivePreview from "./LivePreview";
import useSave from "./useSave";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

export default function SourcesForm({ v }) {
  const operatorDefined = v.api == null;
  const initial = v.fields.filter((f) => !(v.adapter?.standard_fields || []).includes(f));
  const [chosen, setChosen] = useState(initial);
  const [forms, setForms] = useState(v.tiers[0].field_forms || {});
  const [detail, setDetail] = useState(null);
  const { save, busy, error } = useSave(v.line, "sources");
  const editable = v.editable;

  function toggle(f) {
    setChosen(chosen.includes(f.field_id) ? chosen.filter((x) => x !== f.field_id) : [...chosen, f.field_id]);
  }

  const columns = [
    { key: "pick", header: "", cell: (f) => {
      const ticked = f.locked || chosen.includes(f.field_id);
      return (
        <input className="pick" type="checkbox" checked={ticked} disabled={!editable || !f.selectable}
          onChange={() => toggle(f)} onClick={(e) => e.stopPropagation()} aria-label={`select ${f.field_id}`}
          title={f.reason || undefined} data-field={f.field_id} />
      );
    } },
    { key: "field", header: "Field", cell: (f) => (
      <span>
        <span className={`${ui.mono} ${ui.fieldName}`}>{f.field_id}</span>
        {f.locked && <div className={`${styles.lock} locked`} title="required by the CAMARA contract">🔒 required by the CAMARA contract</div>}
        {!f.locked && f.reason && <div className={ui.sub}>{f.reason}</div>}
      </span>
    ) },
    { key: "treatment", header: "Treatment", cell: (f) => <ValueBadge category="treatment" value={f.treatment} /> },
    { key: "forms", header: operatorDefined ? "Leaves as" : "Forms", cell: (f) => {
      const allowed = (f.exposure_forms || []).filter((x) => x === "raw" || x === "boolean");
      if (!operatorDefined || !chosen.includes(f.field_id) || allowed.length < 2 || !editable) {
        return (operatorDefined && chosen.includes(f.field_id) ? forms[f.field_id] : (f.exposure_forms || []).join(", ")) || "—";
      }
      return (
        <select value={forms[f.field_id] || allowed[0]} onChange={(e) => setForms({ ...forms, [f.field_id]: e.target.value })}
          onClick={(e) => e.stopPropagation()} aria-label={`form for ${f.field_id}`} data-form-for={f.field_id}>
          {allowed.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      );
    } },
  ];

  const d = detail;
  return (
    <div className="flex flex-col gap-3">
      {v.sources.map((s) => (
        <div key={s.dependency_id} data-source={s.dependency_id}>
          <div className={ui.sub} style={{ marginBottom: 4 }}><strong>{s.name}</strong> · {s.mechanism}</div>
          <BoundedTable label={`Fields from ${s.name}`} columns={columns} rows={s.fields} rowKey={(f) => f.field_id}
            onSelect={setDetail} selectedKey={d?.field_id}
            rowClassName={(f) => (f.treatment === "restricted" ? `${ui.restricted} restricted` : f.selectable ? "selectable-field" : "unselectable")} />
        </div>
      ))}
      <LivePreview line={v.line} tiers={v.tiers.map((t) => t.tier)}
        fields={[...(v.adapter?.standard_fields || []), ...chosen]} forms={operatorDefined ? forms : {}} />
      <div className={`${ui.panel} detail-panel`} id="field-detail" aria-live="polite">
        {!d && <p className={ui.sub} style={{ margin: 0 }}>Select a field to see where it comes from, which purposes may use it, and the CAMARA field it serves.</p>}
        {d && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className={ui.mono} style={{ margin: 0, fontSize: 15 }}>{d.field_id}</h3>
              <ValueBadge category="treatment" value={d.treatment} />
              <DocButton collection="field_registry" docKey={d.field_id} />
            </div>
            <p>{d.description}</p>
            <dl className={ui.dl}>
              <dt>Source</dt><dd>{d.source_system} · {d.mechanism} · {d.storage_pattern}</dd>
              <dt>Sensitivity</dt><dd>{d.sensitivity}</dd>
              <dt>Exposure forms</dt><dd>{(d.exposure_forms || []).join(", ") || "none: never leaves"}</dd>
              <dt>Allowed purposes</dt><dd>{(d.allowed_purposes || []).join(", ") || "none"}</dd>
              {d.derivation && (<><dt>Derivation</dt><dd>{d.derivation.derivation_id}: {d.derivation.description}</dd></>)}
              {d.camara_mapping?.length > 0 && (
                <><dt>Serves</dt><dd>{d.camara_mapping.map((m, i) => <div key={i}>{m.api} {m.api_version}: {m.field}</div>)}</dd></>
              )}
            </dl>
          </>
        )}
      </div>
      {editable ? (
        <SaveBar line={v.line} step="sources" busy={busy} error={error}
          onSave={() => save({ fields: chosen, ...(operatorDefined ? { forms } : {}) })} />
      ) : <StepLinks line={v.line} step="sources" />}
    </div>
  );
}
