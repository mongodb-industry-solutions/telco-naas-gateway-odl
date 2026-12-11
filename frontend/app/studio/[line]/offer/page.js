// Step 5, Offer: each tier's promise side by side: price, unit and freshness behaviour, and what
// each puts on the wire. Three price points from one record: the standard tier's best effort, the premium tier's
// marked answer, and the application's option to refuse when stale (the product's declared 503). The objective is Policy's.
import Link from "next/link";
import Region from "@/components/ui/Region";
import OfferForm from "@/components/studio/OfferForm";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import { age } from "@/lib/fmt";
import ui from "@/components/ui/ui.module.css";

export default async function OfferStep({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  const head = v.tiers[0];
  const objective = v.tiers.map((t) => t.freshness.objective_watermark_age_ms).find((x) => x != null);
  return (
    <>
      <Region id="step-offer" title="Offer" tip="offer"
        sub="Tier, price and freshness behaviour together: what each tier promises the application, and what it puts on the wire.">
        <OfferForm v={v} />
        <div className={ui.caption} id="offer-policy">
          From Policy: freshness objective {objective != null ? age(objective) : "none (best effort)"} · default quota{" "}
          {head.quota_default ? `${head.quota_default.limit.toLocaleString("en-GB")} per ${head.quota_default.window}` : "—"}{" "}
          (<Link href={`/studio/${v.line}/policy`}>change on Policy</Link>). Prices are illustrative.
        </div>
      </Region>
      <StudioExplainer k="offer" />
    </>
  );
}
