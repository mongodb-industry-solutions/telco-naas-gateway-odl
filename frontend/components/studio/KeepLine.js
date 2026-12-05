"use client";

// Keep a product line in the baseline: a snapshot of its products, grants and subscriptions in the kept
// file, loaded at every Set-up. Pressed again on a kept line, it takes the line's current state. The demo panel asks
// the same at Clear for every line a session composed.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { sendDesk } from "@/lib/desk";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

export default function KeepLine({ line, kept, provenance }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  async function keep() {
    setBusy(true);
    const r = await sendDesk(`lines/${line}/keep`);
    setBusy(false);
    setMessage(r.ok ? { error: false, text: "Kept in the baseline: it loads at every Set-up." } : { error: true, text: r.reason });
    router.refresh();
  }

  return (
    <div className="flex flex-wrap items-center gap-2" id="keep-line">
      <Button onPress={keep} isDisabled={busy} id="keep-line-button">
        {busy ? "Keeping…" : kept ? "Keep its current state" : "Keep in the baseline"}
      </Button>
      <span className={ui.sub}>{provenance}{kept ? "" : ": discarded at Clear unless kept"}</span>
      {message && <div className={`${styles.message} ${message.error ? styles.error : styles.ok}`} id="keep-line-message">{message.text}</div>}
    </div>
  );
}
