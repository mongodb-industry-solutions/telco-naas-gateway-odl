// Step 2, Sources: the registry's fields, by source, ticked when the line carries them. A standard tier's fields are
// locked (required by the CAMARA contract); restricted fields are struck through and never selectable; a derive-only
// field leaves only through a derivation its API declares. Select a row for its detail.
import Region from "@/components/ui/Region";
import SourcesForm from "@/components/studio/SourcesForm";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";

export default async function SourcesStep({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  const operatorDefined = v.api == null;
  return (
    <>
      <Region id="step-sources" title="Sources" tip="treatment"
        sub={v.source_mode === "request_time"
          ? "Live fields, asked of the source at the answer and never stored: the authored contract fixes them, and only these can leave."
          : operatorDefined
          ? "An operator-defined product is exactly the fields you tick, each in a form its registry entry allows. Nothing else can leave."
          : "The standard tier is the CAMARA contract: its fields are locked. A premium tier may add the extension fields its API offers."}>
        <SourcesForm v={v} />
      </Region>
      <StudioExplainer k="sources" />
    </>
  );
}
