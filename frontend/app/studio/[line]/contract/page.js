// Step 3, Contract: per tier and operation, the response a buyer receives, re-rendered from the fields selected on
// Sources (operator extensions marked), and what the application meets on the wire. A premium tier declares its extension
// fields here; an operator-defined line shows the contract generated from its fields.
import Link from "next/link";
import Region, { Grid } from "@/components/ui/Region";
import Empty from "@/components/ui/Empty";
import JsonPreview from "@/components/ui/JsonPreview";
import Tip from "@/components/Tip";
import WireErrors from "@/components/studio/WireErrors";
import ContractForm from "@/components/studio/ContractForm";
import StepLinks from "@/components/studio/StepLinks";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";

export default async function ContractStep({ params, searchParams }) {
  const { line } = await params;
  const { tier, op } = await searchParams;
  const q = new URLSearchParams(Object.entries({ tier, op }).filter(([, x]) => x)).toString();
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}${q ? `?${q}` : ""}`);
  const ops = v.product_id && v.contract?.available && !v.contract.generated
    ? await backend(`/api/studio/operations?product=${encodeURIComponent(v.product_id)}`) : null;
  const hover = Object.fromEntries((ops?.operations || []).map((o) => [o.operation_id, [o.summary, o.description?.trim() !== o.summary ? o.description : null].filter(Boolean).join("\n\n").trim()]));
  const c = v.contract;
  const t = v.tiers.find((x) => x.tier === v.selected_tier);
  const premium = v.tiers.find((x) => x.tier === "premium");
  const href = (o) => `/studio/${v.line}/contract?${new URLSearchParams({ tier: v.selected_tier, ...(o ? { op: o } : {}) })}`;

  return (
    <>
      <nav className={ui.selector} aria-label="Tiers" id="contract-tiers" style={{ marginBottom: 0 }}>
        {v.tiers.map((x) => (
          <Link key={x.tier} href={`/studio/${v.line}/contract?tier=${x.tier}`} className={x.tier === v.selected_tier ? ui.on : undefined}
            aria-current={x.tier === v.selected_tier ? "true" : undefined} data-tier={x.tier}>
            {x.name}
          </Link>
        ))}
      </nav>
      <Grid>
        <Region id="contract" span={12} title="Contract preview" tip="contract_mode"
          foot={v.preview ? (
            <>
              {c.generated ? "Generated from the product's fields; example values." : <>Rendered from <span className={ui.mono}>{c.source}</span>; example values.</>}
              {v.preview.extension_keys.length > 0 && " Highlighted fields are operator extensions, not part of the CAMARA standard."}
            </>
          ) : undefined}>
          {v.preview ? (
            <>
              <nav className={`${ui.selector} ${ui.code} op-select`} aria-label="Operations" style={{ background: "none" }}>
                {c.operations.map((o) => (
                  <Link key={o.operation_id} href={href(o.operation_id)} title={hover[o.operation_id] || o.summary || undefined}
                    className={o.operation_id === v.preview.operation.operation_id ? ui.on : undefined}>
                    {o.method} {o.path}
                  </Link>
                ))}
              </nav>
              <p className={ui.sub} style={{ margin: 0 }}>
                {v.preview.operation.summary || ""} · mode <strong>{t.contract_mode}</strong>
                {t.contract_mode === "standard-locked" ? ": fields fixed to the CAMARA standard"
                  : t.contract_mode === "extension" ? ": the standard, plus declared operator fields"
                    : ": not a CAMARA API; exactly the selected fields"}.
              </p>
              <JsonPreview preview={v.preview}
                label={`${v.preview.operation.method !== "CALLBACK" ? "Response · " : "Notification to the application · "}${c.title} ${c.version}${c.pin ? ` (${c.pin})` : ""}`} />
              {v.preview.note && <p className={`${ui.sub} preview-note`} style={{ margin: 0 }}>{v.preview.note}</p>}
            </>
          ) : (
            c && <Empty caption={`${c.reason}.`}>This product&apos;s contract appears here once its definition is imported.</Empty>
          )}
        </Region>

        <Region id="wire" span={12} title="On the wire" tip="declared_errors"
          sub="What a buyer meets: where the product is served, the fields it adds to the standard, and every error code it may return.">
          <dl className={ui.dl}>
            <dt className="flex items-center gap-1">apiRoot <Tip k="api_root" /></dt>
            <dd className={ui.mono} id="wire-api-root">{v.wire.api_root || "not served yet"}</dd>
            <dt>Extension fields</dt>
            <dd id="wire-extension-fields">
              {v.wire.extension_fields.length ? v.wire.extension_fields.map((f) => f.name).join(", ") : "none: the locked CAMARA response"}
            </dd>
          </dl>
          {v.wire.errors.length > 0 ? <WireErrors errors={v.wire.errors} /> : <div className={ui.sub}>No error responses for this operation.</div>}
          <div className={ui.caption}>{v.wire.generic_5xx}</div>
        </Region>

        {premium && (
          <Region id="extensions" span={12} title="Premium extension fields" tip="extension_candidates"
            sub="What the premium tier adds to the standard, from what its API offers. A field-backed extension leaves only with its field.">
            <ContractForm v={v} premium={premium} />
          </Region>
        )}

        {v.openapi && (
          <Region id="generated-contract" span={12} title="Generated contract" tip="operator_defined"
            sub="Operator-defined: not a CAMARA API. The OpenAPI document the gateway serves this product by, generated from its fields.">
            <pre className={ui.docPre}>{JSON.stringify(v.openapi, null, 2)}</pre>
          </Region>
        )}
      </Grid>
      {!premium && <StepLinks line={v.line} step="contract" />}
      <StudioExplainer k="contract" />
    </>
  );
}
