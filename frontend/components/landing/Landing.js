"use client";

// The landing page (`/`): three static slides, in the URL (`/?step=N`) so a
// reload keeps the place. One frame: the progress rail labelled The problem · The solution · Explore the solution with
// N/3 above it, × Skip at the top right, ← Previous at the bottom left (absent on the first slide), Continue ▸ at the
// bottom right, which on the last slide is Launch Demo ▸. Skip and Launch Demo open the Fraud Prevention App, in
// production. Nothing here calls the backend: the narrative happens in the console. The earlier landing (GatewayStory,
// ArchitectureStep, WatchItWork) and the earlier six-page version (`archive/`) stay in the tree, unreferenced.
// Copy: lib/const/content.js (SLIDES).
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import Slide from "@/components/landing/Slide";
import { SLIDES } from "@/lib/const/content";
import styles from "./slides.module.css";

const COUNT = SLIDES.slides.length;
const href = (step) => (step === 1 ? "/" : `/?step=${step}`);

export default function Landing() {
  const router = useRouter();
  const params = useSearchParams();
  const step = Math.min(Math.max(parseInt(params.get("step") || "1", 10) || 1, 1), COUNT);
  const slide = SLIDES.slides[step - 1];
  const go = (n) => router.replace(href(n), { scroll: false });
  const last = step === COUNT;

  return (
    <div className={`${styles.frame} landing`} data-step={step} data-page={slide.id}>
      <header className={styles.head}>
        <div className={styles.progress}>
          <div className={styles.count} id="landing-count">{step}/{COUNT}</div>
          <nav className={styles.steps} aria-label="Landing page navigation">
            {SLIDES.steps.map((label, i) => (
              <button
                key={label}
                type="button"
                data-step={i + 1}
                className={styles.step}
                aria-current={i + 1 === step ? "step" : undefined}
                onClick={() => go(i + 1)}
              >
                <span className={styles.bar} />
                <span>{label}</span>
              </button>
            ))}
          </nav>
        </div>
        <Link href={SLIDES.skip.href} className={styles.skip} id="landing-skip">{SLIDES.skip.label}</Link>
      </header>

      <Slide slide={slide} />

      <footer className={styles.foot}>
        {step > 1 ? (
          <button type="button" id="landing-back" className={`${styles.nav} ${styles.previous}`} onClick={() => go(step - 1)}>{SLIDES.previous}</button>
        ) : <span />}
        {last ? (
          <Link href={SLIDES.skip.href} id="landing-next" className={`${styles.nav} ${styles.next}`}>{slide.launch}</Link>
        ) : (
          <button type="button" id="landing-next" className={`${styles.nav} ${styles.next}`} onClick={() => go(step + 1)}>{SLIDES.continue}</button>
        )}
      </footer>
    </div>
  );
}
