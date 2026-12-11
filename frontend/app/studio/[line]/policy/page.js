// Step 4, Policy: the purpose (offered where every selected field allows it), the legal basis required, the freshness
// objective (how far behind the facts may be: an operational setting; each tier's behaviour is the Offer's), and
// the default quota.
import Region from "@/components/ui/Region";
import PolicyForm from "@/components/studio/PolicyForm";
import StepLinks from "@/components/studio/StepLinks";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import { age } from "@/lib/fmt";
import ui from "@/components/ui/ui.module.css";

export default async function PolicyStep({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  const head = v.tiers[0];
  const objective = v.tiers.map((t) => t.freshness.objective_watermark_age_ms).find((x) => x != null);
  return (
    <>
      <Region id="step-policy" title="Policy" tip="freshness"
        sub="What the product line may be used for, on what legal basis, how current its facts must be, and how much a buyer may call by default.">
        {v.editable ? <PolicyForm v={v} /> : (
          <>
            <dl className={ui.dl}>
              <dt>Purpose</dt><dd>{head.purpose_label}</dd>
              <dt>Legal basis</dt><dd>{head.legal_basis_required.replaceAll("_", " ")}</dd>
              <dt>Freshness objective</dt><dd>{objective != null ? age(objective) : "none (best effort)"}</dd>
              <dt>Default quota</dt><dd>{head.quota_default ? `${head.quota_default.limit} per ${head.quota_default.window}` : "—"}</dd>
            </dl>
            <StepLinks line={v.line} step="policy" />
          </>
        )}
      </Region>
      <StudioExplainer k="policy" />
    </>
  );
}
