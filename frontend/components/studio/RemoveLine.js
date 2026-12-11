"use client";

// Delete a product line composed here, at any status: its catalog entries go with their grants, subscriptions and
// quota windows; a kept line leaves the baseline too. Receipts and deliveries are never touched, and the deletion is
// recorded in the line's history. Asks first, saying what goes.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { sendDesk } from "@/lib/desk";
import styles from "./studio.module.css";

export default function RemoveLine({ line, released = false }) {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState(null);

  async function remove() {
    const r = await sendDesk(`lines/${line}/remove`);
    if (!r.ok) {
      setError(r.reason);
      return;
    }
    router.push("/studio");
    router.refresh();
  }

  return (
    <div className="flex flex-wrap items-center gap-2" id="remove-line">
      {asking ? (
        <>
          <span>
            {released ? "Delete this product line, its grants and its subscriptions? Buyers lose access now. " : "Remove this product line? "}
            Its history and receipts are kept.
          </span>
          <Button variant="danger" onPress={remove} id="remove-line-confirm">{released ? "Delete" : "Remove"}</Button>
          <Button onPress={() => setAsking(false)}>Keep it</Button>
        </>
      ) : <Button onPress={() => setAsking(true)} id="remove-line-ask">{released ? "Delete this product line" : "Remove this product line"}</Button>}
      {error && <div className={`${styles.message} ${styles.error}`}>{error}</div>}
    </div>
  );
}
