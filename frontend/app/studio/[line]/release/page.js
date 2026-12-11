// Step 6, Release: Validate (every check, recorded; blocking and warnings apart, each linking to its step), the GSMA
// certification record, Promote one step at a time (validated → sandbox → certified → live), each tier on the
// lifecycle, and the line's history: every governance decision about it, with who made it and when (product_events).
import Link from "next/link";
import Region, { Grid } from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import ReleaseActions from "@/components/studio/ReleaseActions";
import AccessPanel from "@/components/studio/AccessPanel";
import RemoveLine from "@/components/studio/RemoveLine";
import KeepLine from "@/components/studio/KeepLine";
import StepLinks from "@/components/studio/StepLinks";
import StudioExplainer from "@/components/studio/StudioExplainer";
import { backend } from "@/lib/backend";
import ui from "@/components/ui/ui.module.css";
import styles from "@/components/studio/studio.module.css";

function Check({ c, line }) {
  return (
    <li data-check={c.check} data-passed={c.passed ? "yes" : "no"} data-blocking={c.blocking ? "yes" : "no"}>
      <span className={c.passed ? styles.passMark : c.blocking ? styles.failMark : styles.warnMark}>{c.passed ? "✓" : c.blocking ? "✗" : "!"}</span>
      <strong className={ui.mono}>{c.check}</strong>
      <span>{c.reason}</span>
      {!c.passed && c.step && <Link href={`/studio/${line}/${c.step}`}>fix on {c.step} →</Link>}
    </li>
  );
}

export default async function ReleaseStep({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  const r = v.release;
  const studio = v.origin === "studio";
  const released = v.tiers.some((t) => !["draft", "validated"].includes(t.status));
  const blocking = r.checks.filter((c) => c.blocking);
  const warnings = r.checks.filter((c) => !c.blocking);
  return (
    <Grid>
      <Region id="release" span={12} title="Release" tip="status_lifecycle"
        badge={r.market ? <ValueBadge category="market" value={r.market} label={r.market === "live" ? "Live" : "Sandbox beta"} /> : null}
        sub="Validate checks the composition and its sources; Promote moves the whole line one step. Each tier has its own address, price and receipts.">
        {v.tiers.map((t) => {
          const at = v.lifecycle.indexOf(t.status);
          return (
            <div key={t.product_id} className="flex flex-col gap-1" data-release-tier={t.tier}>
              <div className="flex flex-wrap items-center gap-2">
                <strong>{t.name}</strong> <span className={ui.mono}>{t.product_id}</span>
                <ValueBadge category="status" value={t.status} />
                <DocButton collection="products" docKey={t.product_id} />
              </div>
              <ol className={ui.lifecycle} aria-label={`Lifecycle of ${t.name}`}>
                {v.lifecycle.map((step, i) => (
                  <li key={step} className={step === t.status ? ui.now : i < at ? ui.done : undefined}>{step}</li>
                ))}
              </ol>
            </div>
          );
        })}
        <ReleaseActions line={v.line} release={r} desk={v.desk} />
        {v.test.callable && (
          <div><Link href={`/studio/${v.line}/test`} className={styles.actionLink} id="open-sandbox-test">Test in the Sandbox →</Link></div>
        )}
        {studio && (
          <div className="flex flex-col gap-2" id="line-lifecycle">
            <KeepLine line={v.line} kept={v.kept} provenance={v.provenance} />
            <RemoveLine line={v.line} released={released} />
          </div>
        )}
      </Region>

      <Region id="checks" span={12} title="Checks" tip="before_validate"
        sub={r.checks.length ? `The last Validate${r.validated_at ? `, which passed at ${new Date(r.validated_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : ""}: blocking checks first, then warnings.`
          : "Not validated yet: Validate runs every check and records it here."}>
        {r.checks.length > 0 && (
          <>
            <ul className={styles.checkList} id="checks-blocking" aria-label="Blocking checks">
              {blocking.map((c) => <Check key={c.check} c={c} line={v.line} />)}
            </ul>
            {warnings.length > 0 && (
              <>
                <div className={ui.sub}>Warnings: never a block.</div>
                <ul className={styles.checkList} id="checks-warnings" aria-label="Warnings">
                  {warnings.map((c) => <Check key={c.check} c={c} line={v.line} />)}
                </ul>
              </>
            )}
          </>
        )}
      </Region>

      <Region id="access" span={12} title="Access beyond the sandbox" tip="access"
        sub="Preproduction requests to approve, and production grants: each a desk decision, kept in the history below.">
        <AccessPanel access={v.access} desk={v.desk} />
      </Region>

      <Region id="history" span={12} title="History" tip="studio_history"
        sub="Every decision about this product line, with who made it and when: kept, never rewritten.">
        {v.events.length ? (
          <ol className={styles.history}>
            {v.events.map((e) => (
              <li key={e.event_id} data-event-kind={e.kind}>
                <span className={ui.mono}>{new Date(e.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
                <strong>{e.kind.replaceAll("_", " ")}</strong>
                <span>{e.product_id}{e.step ? ` · ${e.step}` : ""}{e.from && e.to ? ` · ${e.from} → ${e.to}` : e.to ? ` · → ${e.to}` : e.from ? ` · was ${e.from}` : ""}</span>
                <span className={ui.sub}>{e.actor} · session {e.session_id}</span>
              </li>
            ))}
          </ol>
        ) : <div className={ui.sub}>No decisions recorded for this product line: it was seeded, not composed here.</div>}
      </Region>
      <div className="col-span-12"><StepLinks line={v.line} step="release" /></div>
      <div className="col-span-12"><StudioExplainer k="release" /></div>
    </Grid>
  );
}
