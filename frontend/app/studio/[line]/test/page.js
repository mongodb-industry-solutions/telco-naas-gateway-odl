// `/studio/{line}/test`, the Sandbox test: call a tier as an application would, through the answer service,
// and see the request, the response and the receipt it wrote. A validated line answers only the operator's own test
// application (Studio (operator test), studio-default, whitelisted lines); from sandbox on, the story's applications
// too; preproduction and production as the status opens them. The console only asks; the answer service writes.
import Link from "next/link";
import Region from "@/components/ui/Region";
import Empty from "@/components/ui/Empty";
import StudioTest from "@/components/studio/StudioTest";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

export default async function SandboxTest({ params, searchParams }) {
  const { line } = await params;
  const { tier } = await searchParams;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}${tier ? `?tier=${tier}` : ""}`);
  const t = v.test;
  return (
    <>
      <nav className={ui.selector} aria-label="Tiers" id="test-tiers" style={{ marginBottom: 0 }}>
        {v.tiers.map((x) => (
          <Link key={x.tier} href={`/studio/${v.line}/test?tier=${x.tier}`} className={x.tier === v.selected_tier ? ui.on : undefined}
            aria-current={x.tier === v.selected_tier ? "true" : undefined} data-tier={x.tier}>{x.name}</Link>
        ))}
      </nav>
      <Region id="sandbox-test" title="Sandbox test" tip="product_call"
        sub={`Call ${v.tiers.find((x) => x.tier === v.selected_tier)?.name} as an application would: the answer service checks the entitlement, the legal basis, readiness and quota, answers through the allow-list and writes one receipt.`}>
        {t.callable ? <StudioTest key={t.product_id} test={t} /> : (
          <Empty>Nothing can call this tier yet: validate it on Release, and the operator&apos;s own test application can.</Empty>
        )}
      </Region>
      <div className={styles.nav}>
        <Link href={`/studio/${v.line}/release`} className={styles.actionLink} id="back-to-release">← Release</Link>
      </div>
      <StudioExplainer k="test" />
    </>
  );
}
