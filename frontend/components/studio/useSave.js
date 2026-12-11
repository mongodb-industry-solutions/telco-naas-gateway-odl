"use client";

// Save a step at the desk, then go on (or stay and refresh, so the rail and the page show what the desk wrote).
// A refusal stays on the page, in the desk's words.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { nextStep, sendDesk } from "@/lib/desk";

export default function useSave(line, step) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function save(body, { go = true } = {}) {
    setBusy(true);
    setError(null);
    const r = await sendDesk(`lines/${line}/edit/${step}`, body);
    setBusy(false);
    if (!r.ok) {
      setError(r);
      return false;
    }
    if (go && nextStep(step)) router.push(`/studio/${line}/${nextStep(step)}`);
    router.refresh();
    return true;
  }

  return { save, busy, error };
}
