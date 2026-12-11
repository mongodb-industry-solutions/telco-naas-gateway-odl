"use client";

// The step header: 1 Product · 2 Sources · 3 Contract · 4 Policy · 5 Offer · 6 Release, each marked done, current
// or missing (a dot: something there blocks Validate). Each step is its own page. Once a tier is callable, the
// Sandbox test follows Release.
import Link from "next/link";
import { useSelectedLayoutSegment } from "next/navigation";
import styles from "./studio.module.css";

export default function StepNav({ line, steps, test }) {
  const current = useSelectedLayoutSegment();
  return (
    <nav aria-label="Steps" id="studio-steps">
      <ol className={styles.steps}>
        {steps.map((s, i) => (
          <li key={s.step}>
            <Link href={`/studio/${line}/${s.step}`} data-step={s.step} data-state={s.state}
              aria-current={s.step === current ? "step" : undefined}
              className={[s.step === current && styles.current, s.state === "missing" && styles.missing,
                s.state === "done" && s.step !== current && styles.done].filter(Boolean).join(" ")}>
              <span className={styles.n}>{i + 1}</span> {s.label}
            </Link>
          </li>
        ))}
        {test && (
          <li>
            <Link href={`/studio/${line}/test`} data-step="test" aria-current={current === "test" ? "step" : undefined}
              className={current === "test" ? styles.current : undefined}>Sandbox test</Link>
          </li>
        )}
      </ol>
    </nav>
  );
}
