// `/studio/registry` Stage 0: what the operator already has. Every field in the registry, by source:
// its treatment, the forms it may leave in, the products that read it, and whether its data is flowing (records hold
// the family; the source's processor is current). An exposable field that flows but that nothing reads is marked as
// an opportunity, with a link to compose a product from it.
import Link from "next/link";
import Tip from "@/components/Tip";
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import RegistryTable from "@/components/studio/RegistryTable";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

export default async function RegistryPage() {
  const r = await backend("/api/studio/registry");
  return (
    <div className="flex flex-col gap-4">
      <div className={ui.pageHead}>
        <h1>Registry</h1>
        <div className={ui.sub}>
          What the gateway already ingests, under what rule, who reads it, and whether it is flowing. A product can only
          be composed from what is here. <Tip k="registry" />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Link href="/studio" className={styles.actionLink}>← Product lines</Link>
        <span className={ui.sub} id="opportunities">
          {r.opportunities.length
            ? `${r.opportunities.length} ${r.opportunities.length === 1 ? "field flows" : "fields flow"} and nothing reads ${r.opportunities.length === 1 ? "it" : "them"}: ${r.opportunities.join(", ")}.`
            : "Every flowing, exposable field is read by a product."}
        </span>
      </div>
      {r.sources.map((s) => (
        <Region key={s.dependency_id} id={`source-${s.dependency_id}`} title={s.name}
          badge={<ValueBadge category="dep" value={s.watermark.state || "unknown"} />}
          sub={`${s.mechanism} · processor ${s.processor} · families ${s.families.join(", ") || "none"}${s.watermark.note ? ` · ${s.watermark.note}` : ""}`}>
          <RegistryTable fields={s.fields} />
        </Region>
      ))}
      <StudioExplainer k="registry" />
    </div>
  );
}
