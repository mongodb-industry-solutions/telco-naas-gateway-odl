// A numbered step's heading outside a tile : the green number and the title as a tile has them, with the step's
// words under it. Steps 1 and 2 are tiles (Tile's `step`); steps 3 and 4 are columns, which take this.
import styles from "./ui.module.css";

export default function StepHeading({ id, step, title, sub }) {
  return (
    <div className={`${styles.stepHeading} step-heading`} id={id}>
      <div className={styles.titleRow}>
        <span className={`${styles.stepBadge} step-badge`} aria-hidden="true" data-step={step}>{step}</span>
        <h2 className={styles.stepTitle}>{title}</h2>
      </div>
      <div className={`${styles.sub} ${styles.stepOneText}`}>{sub}</div>
    </div>
  );
}
