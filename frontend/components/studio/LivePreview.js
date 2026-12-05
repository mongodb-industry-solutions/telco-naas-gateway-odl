"use client";

// The Sources page's live preview: the response a tier would give with the fields ticked now, before
// anything is saved. It re-renders on every tick (GET /api/studio/line/{line}/preview, read-only; the desk saves on
// "Save and continue"). A premium extension whose field is now ticked but which isn't declared yet is proposed: the
// Contract step declares it.
import { useEffect, useState } from "react";
import JsonPreview from "@/components/ui/JsonPreview";
import ui from "@/components/ui/ui.module.css";

export default function LivePreview({ line, tiers, fields, forms }) {
  const [tier, setTier] = useState(tiers.includes("premium") ? "premium" : tiers[0]);
  const [op, setOp] = useState(null);
  const [view, setView] = useState(null);
  const fieldKey = fields.join(",");
  const formKey = Object.entries(forms || {}).map(([f, form]) => `${f}:${form}`).join(",");

  useEffect(() => {
    let live = true;
    const q = new URLSearchParams({ tier, fields: fieldKey, forms: formKey, ...(op ? { op } : {}) });
    const timer = setTimeout(async () => {
      try {
        const r = await fetch(`/api/studio/line/${encodeURIComponent(line)}/preview?${q}`, { cache: "no-store" });
        if (r.ok && live) setView(await r.json());
      } catch {
        // the backend is down: the shell says so; keep the last preview
      }
    }, 200);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [line, tier, op, fieldKey, formKey]);

  return (
    <div className={`${ui.panel} live-preview`} id="live-preview" data-tier={tier} style={{ margin: 0 }}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>Preview, as ticked (not saved yet)</strong>
        <nav className={ui.selector} aria-label="Preview tier" style={{ marginBottom: 0 }}>
          {tiers.map((t) => (
            <a key={t} href="#live-preview" onClick={(e) => { e.preventDefault(); setTier(t); }}
              className={t === tier ? ui.on : undefined} data-preview-tier={t}>{t}</a>
          ))}
        </nav>
      </div>
      {view?.operations?.length > 1 && (
        <nav className={`${ui.selector} ${ui.code}`} aria-label="Preview operation" style={{ background: "none", marginTop: 8 }}>
          {view.operations.map((o) => (
            <a key={o.operation_id} href="#live-preview" onClick={(e) => { e.preventDefault(); setOp(o.operation_id); }}
              className={o.operation_id === view.preview?.operation?.operation_id ? ui.on : undefined}>{o.method} {o.path}</a>
          ))}
        </nav>
      )}
      {view?.preview ? (
        <JsonPreview preview={view.preview} label={`Response · ${view.tier} · ${view.preview.operation.method} ${view.preview.operation.path}`} />
      ) : <div className={ui.sub}>{view?.reason || "Rendering…"}</div>}
      {view?.preview?.note && <div className={`${ui.sub} preview-note`}>{view.preview.note}</div>}
      {view?.proposed?.length > 0 && (
        <div className={ui.sub} id="live-preview-proposed">
          Proposed: {view.proposed.join(", ")}: its field is ticked; declare it on the Contract step to put it on the wire.
        </div>
      )}
    </div>
  );
}
