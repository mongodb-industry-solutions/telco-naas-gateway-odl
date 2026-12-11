"use client";

// Reset to the baseline without a Clear: every Studio line that isn't kept is discarded with its
// grants and subscriptions, each kept line goes back to its kept state, and the seed files are reloaded. Receipts stay.
// Asks first.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { sendDesk } from "@/lib/desk";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

export default function BaselineButton() {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [message, setMessage] = useState(null);

  async function reset() {
    const r = await sendDesk("baseline");
    setAsking(false);
    setMessage(r.ok
      ? { error: false, text: `Back to the baseline: discarded ${r.discarded.join(", ") || "nothing"}; kept lines restored: ${r.restored.join(", ") || "none"}.` }
      : { error: true, text: r.reason });
    router.refresh();
  }

  return (
    <div className="flex flex-wrap items-center gap-2" id="baseline">
      {asking ? (
        <>
          <span className={ui.sub}>Discard every product line that isn&apos;t kept, restore the kept ones, reload the seed files? Receipts stay.</span>
          <Button variant="danger" size="small" onPress={reset} id="baseline-confirm">Reset</Button>
          <Button size="small" onPress={() => setAsking(false)}>Cancel</Button>
        </>
      ) : <Button size="small" onPress={() => setAsking(true)} id="baseline-ask">Reset to the baseline</Button>}
      {message && <div className={`${styles.message} ${message.error ? styles.error : styles.ok}`} id="baseline-message">{message.text}</div>}
    </div>
  );
}
