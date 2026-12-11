// Back and Next for a step that is read here, not edited (a seeded or promoted line): the same order as the forms'.
import Link from "next/link";
import { nextStep, prevStep } from "@/lib/desk";
import styles from "./studio.module.css";

export default function StepLinks({ line, step }) {
  const back = prevStep(step);
  const next = nextStep(step);
  return (
    <div className={`${styles.nav} step-links`}>
      {back ? <Link href={`/studio/${line}/${back}`} className={styles.actionLink} data-back={back}>← Back</Link> : <span />}
      {next && <Link href={`/studio/${line}/${next}`} className={styles.primaryLink} data-next={next}>Next →</Link>}
    </div>
  );
}
