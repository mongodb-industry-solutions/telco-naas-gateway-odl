// One explainer per Studio sub-page: `k` is the page's key in `STUDIO`. The
// architecture pages (registry, sources, contract) carry their diagram.
import Explainer from "@/components/ui/Explainer";
import { Rich } from "@/components/ui/Rich";
import { STUDIO } from "@/lib/const/content";

export default function StudioExplainer({ k }) {
  const e = STUDIO[k];
  return (
    <Explainer id="studio-explainer" title={e.title} diagram={e.diagram} diagramSrc={e.diagramSrc}>
      <p><Rich parts={e.body} /></p>
    </Explainer>
  );
}
