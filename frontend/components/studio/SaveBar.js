"use client";

// Back, and "Save and continue", under every editable step; the desk's refusal, if any, above them.
import Link from "next/link";
import { Button } from "@via-ds/components/button";
import { prevStep } from "@/lib/desk";
import styles from "./studio.module.css";

export default function SaveBar({ line, step, busy, error, onSave, disabled, label = "Save and continue" }) {
  const back = prevStep(step);
  return (
    <>
      {error && (
        <div className={`${styles.message} ${styles.error} desk-refusal`} data-field={error.field || ""}>{error.reason}</div>
      )}
      <div className={styles.nav}>
        {back ? <Link href={`/studio/${line}/${back}`} className={styles.actionLink} data-back={back}>← Back</Link> : <span />}
        <Button variant="primary" onPress={onSave} isDisabled={busy || disabled} id={`save-${step}`}>
          {busy ? "Saving…" : label}
        </Button>
      </div>
    </>
  );
}
