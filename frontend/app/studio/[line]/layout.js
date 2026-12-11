// `/studio/{line}/…`: one product line's six steps, one page each. Above, the line and the step header
// (done · current · missing); on the right, the state rail: what is decided so far and what is missing before
// Validate. Every save refreshes the route, so the rail follows each step.
import { notFound } from "next/navigation";
import Link from "next/link";
import Tip from "@/components/Tip";
import StepNav from "@/components/studio/StepNav";
import StateRail from "@/components/studio/StateRail";
import { BACKEND_URL } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

export default async function LineLayout({ children, params }) {
  const { line } = await params;
  const r = await fetch(`${BACKEND_URL}/api/studio/line/${encodeURIComponent(line)}`, { cache: "no-store" });
  if (r.status === 404) notFound();
  if (!r.ok) throw new Error(`backend /api/studio/line/${line}: HTTP ${r.status}`);
  const v = await r.json();
  return (
    <div className="flex flex-col gap-4" id="studio-line" data-line={v.line}>
      <div className={ui.pageHead}>
        <div className="flex flex-wrap items-center gap-2">
          <Link href="/studio" className={styles.actionLink}>← Product lines</Link>
          <h1 style={{ margin: 0 }}>{v.name}</h1>
        </div>
        <div className={ui.sub}>
          {v.adapter ? v.adapter.name : v.api} · <span id="line-provenance">{v.provenance}</span>
          {v.read_only ? ` · ${v.read_only}` : ""} <Tip k="studio_steps" />
        </div>
      </div>
      <StepNav line={v.line} steps={v.steps} test={v.test.callable} />
      <div className={styles.layout}>
        <div className={styles.main}>{children}</div>
        <StateRail v={v} />
      </div>
    </div>
  );
}
