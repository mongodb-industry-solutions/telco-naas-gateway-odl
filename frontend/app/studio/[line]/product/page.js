// Step 1, Product: the line's name, what it answers, its tiers; what it is built on, fixed once composed.
import Region from "@/components/ui/Region";
import ProductForm from "@/components/studio/ProductForm";
import StepLinks from "@/components/studio/StepLinks";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";

export default async function ProductStep({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  return (
    <>
      <Region id="step-product" title="Product" tip="product_line"
        sub={`Built on ${v.adapter ? v.adapter.name : v.api}${v.adapter?.contract_root === "gateway"
          ? ` (an operator API authored here, ${v.adapter.contract.pin}; request-time: its source is asked at the answer and nothing is copied)`
          : v.adapter?.contract ? ` (CAMARA ${v.adapter.contract.directory} ${v.adapter.contract.pin})` : ""}: fixed once composed.`}>
        {v.editable ? <ProductForm v={v} /> : (
          <>
            <dl className={ui.dl}>
              <dt>Name</dt><dd>{v.name}</dd>
              <dt>Answers</dt><dd>{v.description || v.adapter?.description || "—"}</dd>
              <dt>Tiers</dt><dd>{v.tiers.map((t) => `${t.tier} (${t.product_id})`).join(" · ")}</dd>
            </dl>
            <StepLinks line={v.line} step="product" />
          </>
        )}
      </Region>
      <StudioExplainer k="product" />
    </>
  );
}
