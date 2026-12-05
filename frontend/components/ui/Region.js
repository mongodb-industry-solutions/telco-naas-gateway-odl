// A region is a card with a title row (title · ⓘ · actions), a body and an optional footer.
// `span` places it on the 12-column grid (3 / 4 / 6 / 8 / 12). `note` is a build note,
// shown under the footer only with Build notes on.
import { Card } from "@via-ds/components/card";
import Tip from "@/components/Tip";
import { BuildNote } from "@/lib/buildNotes";
import styles from "./ui.module.css";

const SPAN = { 3: "col-span-12 lg:col-span-3", 4: "col-span-12 lg:col-span-4", 5: "col-span-12 lg:col-span-5", 6: "col-span-12 lg:col-span-6",
  7: "col-span-12 lg:col-span-7",
  8: "col-span-12 lg:col-span-8", 12: "col-span-12" };

export function Grid({ children, className = "", id }) {
  return <div id={id} className={`grid grid-cols-12 gap-4 ${className}`}>{children}</div>;
}

export function spanClass(span = 12) {
  return SPAN[span] || SPAN[12];
}

export default function Region({ title, tip, badge, actions, span = 12, id, sub, foot, note, children, className = "" }) {
  return (
    <Card id={id} className={`${styles.region} ${spanClass(span)} ${className}`}>
      <div className={styles.regionHead}>
        {/* the heading holds text only; the ⓘ and any badge sit beside it (VIA renders them with divs) */}
        <div className={styles.titleRow}>
          <h2>{title}</h2>
          {badge}
          {tip && <Tip k={tip} />}
        </div>
        {actions && <div className={styles.actions}>{actions}</div>}
      </div>
      {/* a div, not a p: a sub may carry an ⓘ or a badge, and VIA renders those with divs */}
      {sub && <div className={styles.sub}>{sub}</div>}
      {children}
      {foot && <div className={styles.foot}>{foot}</div>}
      {note && <BuildNote block>{note}</BuildNote>}
    </Card>
  );
}
