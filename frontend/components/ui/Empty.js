// Empty states are written for a viewer. The development reference, when there is one, is a build note: shown only
// with the top bar's Build notes switch on.
import { BuildNote } from "@/lib/buildNotes";
import styles from "./ui.module.css";

export default function Empty({ children, caption }) {
  return (
    <div className={`${styles.empty} empty-state`}>
      <p>{children}</p>
      {caption && <BuildNote block>{caption}</BuildNote>}
    </div>
  );
}
