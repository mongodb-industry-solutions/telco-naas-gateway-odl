// `/conclusion` The last page of the narrative: the Agent-Ready NaaS Platform diagram, the
// closing paragraph, and a link out to MongoDB's telecommunications page (external, a new tab), on the diagram's own dark
// green like the landing's slides. In the console's shell, last in the menu (lib/const/face.js);
// "Ask the ledger" is not on this page (Shell). The words are content.js's (CONCLUSION).
import { Rich } from "@/components/ui/Rich";
import { CONCLUSION } from "@/lib/const/content";
import styles from "./conclusion.module.css";

export const metadata = { title: CONCLUSION.headline };

export default function ConclusionPage() {
  return (
    <div className={`${styles.page} conclusion-page`}>
      <h1 id="conclusion-headline" className={styles.headline}>{CONCLUSION.headline}</h1>
      <div className={styles.body}>
        {/* eslint-disable-next-line @next/next/no-img-element -- an SVG: the vector is shown as drawn, not optimised */}
        <img src={CONCLUSION.image} alt={CONCLUSION.alt} className={`${styles.image} conclusion-image`} />
        <div className={`${styles.copy} conclusion-copy`}>
          <p><Rich parts={CONCLUSION.body} /></p>
          <p className={styles.learn}>
            {CONCLUSION.learnMore}<br />
            <a href={CONCLUSION.link.href} target="_blank" rel="noopener noreferrer" id="conclusion-link">{CONCLUSION.link.text}</a>
          </p>
        </div>
      </div>
    </div>
  );
}
