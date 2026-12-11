// One row per exception: state vs objective · affected products · owner (deep link) · next action. The compact
// form (home page) drops the owner line; /operations shows it in full.
import Tip from "@/components/Tip";
import Empty from "@/components/ui/Empty";
import { BuildNote } from "@/lib/buildNotes";
import styles from "./ui.module.css";

export default function ExceptionList({ items, emptyText, compact = false }) {
  if (!items.length) return <Empty>{emptyText}</Empty>;
  return (
    <ul className={styles.excList}>
      {items.map((e, i) => (
        <li key={`${e.type}-${i}`} className={`${styles.exc} ${styles[e.kind]} exc`}>
          <span className={styles.sym} aria-hidden="true">{e.kind === "operational" ? "!" : "↗"}</span>
          <div>
            <div className={styles.excTitle}>
              {e.title} <Tip k={`exc_${e.type}`} />
            </div>
            <div>
              <strong>{e.state}</strong> <span className={styles.sub}>objective {e.objective}</span>
            </div>
            {e.affected?.products?.length > 0 && (
              <div className={`${styles.excMeta} ${styles.affects}`}>affects {e.affected.products.join(", ")}</div>
            )}
            {!compact && (
              <div className={styles.excMeta}>
                owner <a href={e.owner.link}>{e.owner.system}</a>
                {e.since && ` · since ${e.since.slice(0, 16).replace("T", " ")} UTC`}
              </div>
            )}
            <div className={compact ? styles.act : undefined}>
              <a href={e.next_action.route}>{e.next_action.label} →</a>
            </div>
            <BuildNote block>{e.note}</BuildNote>
          </div>
        </li>
      ))}
    </ul>
  );
}
