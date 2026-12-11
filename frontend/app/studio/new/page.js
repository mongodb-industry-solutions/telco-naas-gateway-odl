// `/studio/new`: compose a product line. Choose what it is built on (a CAMARA API with its adapter, or
// operator-defined: exactly the fields you select), name it, choose its tiers; Compose makes the draft line at the
// desk and opens its first step. From the registry, `?field=` arrives with that field selected.
import Link from "next/link";
import Tip from "@/components/Tip";
import Region from "@/components/ui/Region";
import ComposeForm from "@/components/studio/ComposeForm";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

export default async function ComposePage({ searchParams }) {
  const { field } = await searchParams;
  const o = await backend(`/api/studio/compose${field ? `?field=${encodeURIComponent(field)}` : ""}`);
  return (
    <div className="flex flex-col gap-4">
      <div className={ui.pageHead}>
        <h1>Compose a product line</h1>
        <div className={ui.sub}>
          A product on an API the gateway already serves is a catalog entry. A new API is one contract import and one
          adapter, once; new data is one source and one pipeline extension, once. <Tip k="compose_line" />
        </div>
      </div>
      <div>
        <Link href="/studio" className={styles.actionLink}>← Product lines</Link>
      </div>
      <Region id="compose" title="What is it built on?">
        <ComposeForm options={o} />
      </Region>
      <StudioExplainer k="compose" />
    </div>
  );
}
