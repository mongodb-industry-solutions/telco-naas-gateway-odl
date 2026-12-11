// ARCHIVED: the earlier six-page landing, replaced by Landing.js (three steps). Kept as source;
// nothing renders it.
"use client";

// The landing page (`/`): six pages stepped client-side, the page kept in the URL
// (`/?step=N`) so a reload keeps it. A shared frame: the heading, × Skip, a five-step progress bar on pages 1–5, a
// visual panel (the diagram SVG; if it is missing, the content file's spec as labelled boxes), the body, Back and Next.
// Skip and the last page's button go to /portfolio. Copy: lib/const/content.js.
import { useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button, LinkButton } from "@via-ds/components/button";
import { Blocks, Rich } from "@/components/ui/Rich";
import { Diagram } from "@/components/ui/Explainer";
import WatchItWork from "@/components/landing/WatchItWork";
import { LANDING_ARCHIVE as LANDING } from "@/lib/const/landing-archive";
import styles from "./landingSixPages.module.css";

const PAGES = LANDING.pages;

export default function LandingSixPages({ texts = null }) {
  const router = useRouter();
  const params = useSearchParams();
  const step = Math.min(Math.max(parseInt(params.get("step") || "1", 10) || 1, 1), PAGES.length);
  const page = PAGES[step - 1];
  const go = useCallback((n) => router.replace(n === 1 ? "/" : `/?step=${n}`, { scroll: false }), [router]);
  const last = step === PAGES.length;

  return (
    <div className={`${styles.frame} landing`} data-step={step} data-page={page.id}>
      <header className={styles.head}>
        <h1 className={styles.title}>{page.heading}</h1>
        <LinkButton href="/portfolio" className={styles.skip} id="landing-skip">{LANDING.skip}</LinkButton>
      </header>

      <main className={styles.body}>
        {step <= 5 && (
          <ol className={styles.progress} aria-label={`Page ${step} of 5`}>
            {PAGES.slice(0, 5).map((p, i) => (
              <li key={p.id} className={i + 1 <= step ? styles.done : undefined} aria-current={i + 1 === step ? "step" : undefined} />
            ))}
          </ol>
        )}

        {last ? (
          <WatchItWork page={page} />
        ) : page.columns ? (
          <section className={`${styles.panel} landing-panel`} aria-label={page.panelTitle}>
            <h2 className={styles.panelTitle}>{page.panelTitle}</h2>
            <div className={styles.columns}>
              {page.columns.map((c) => (
                <article key={c.title} className={styles.column}>
                  <h3>{c.title}</h3>
                  <p><Rich parts={c.body} /></p>
                </article>
              ))}
            </div>
          </section>
        ) : (
          <section className={`${styles.panel} landing-panel`} aria-label="Visual">
            <Diagram spec={page.visual} src={page.visualSrc} />
            {page.fullSize && (
              <a href={page.visualSrc} target="_blank" rel="noopener noreferrer" id="landing-full-size" className={styles.fullSize}>
                {page.fullSize}
              </a>
            )}
          </section>
        )}

        {!last && <Blocks blocks={texts?.[page.id] || page.blocks} className={`${styles.text} landing-text`} />}
      </main>

      <footer className={styles.foot}>
        <Button onPress={() => go(step - 1)} isDisabled={step === 1} id="landing-back" className={styles.nav}>Back</Button>
        {last ? (
          <LinkButton href="/portfolio" variant="primary" id="landing-next" className={styles.nav}>{page.next}</LinkButton>
        ) : (
          <Button variant="primary" onPress={() => go(step + 1)} id="landing-next" className={styles.nav}>{page.next || "Next"}</Button>
        )}
      </footer>
    </div>
  );
}
