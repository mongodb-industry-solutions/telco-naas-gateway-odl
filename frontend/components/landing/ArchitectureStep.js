"use client";

// Landing step 2, "Architecture": the reference architecture slide (sanitised) beside the green text panel and
// its "Watch it Work" button.
import { Blocks } from "@/components/ui/Rich";
import { Diagram } from "@/components/ui/Explainer";
import styles from "./landing.module.css";

export default function ArchitectureStep({ page, text, onNext }) {
  return (
    <div className={`${styles.architecture} landing-panel`}>
      <div className={styles.slide}>
        <Diagram spec={page.visual} src={page.visualSrc} />
      </div>
      <aside className={styles.archCopy}>
        <div>
          <h2>{text.heading}</h2>
          <Blocks blocks={text.blocks} className={`${styles.archText} landing-text`} />
        </div>
        <button type="button" id="landing-next" className={styles.cta} onClick={onNext}>{page.next}</button>
      </aside>
    </div>
  );
}
