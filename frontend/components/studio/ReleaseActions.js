"use client";

// Release's actions, each a desk call: Validate (runs and records every check), Record GSMA certification
// (a reference and a date, while the line is in sandbox), Promote (one step: validated → sandbox → certified → live).
// A refusal is shown in the desk's words; the page refreshes so the checks, the lifecycle and the history follow.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@via-ds/components/button";
import { TextField } from "@via-ds/components/text-field";
import { sendDesk } from "@/lib/desk";
import ui from "@/components/ui/ui.module.css";
import styles from "./studio.module.css";

const NEXT = { sandbox: "Promote to sandbox", certified: "Promote to certified", live: "Promote to live" };
const MEANS = {
  sandbox: "callable by every registered application in sandbox (a public beta), never billed",
  certified: "preproduction opens to applications with an approved test-only grant, for whitelisted numbers",
  live: "production opens to applications with a grant, rated per the offer",
};

export default function ReleaseActions({ line, release, desk }) {
  const router = useRouter();
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);
  const [reference, setReference] = useState("");
  const [on, setOn] = useState(new Date().toISOString().slice(0, 10));

  async function act(name, path, body) {
    setBusy(name);
    setMessage(null);
    const r = await sendDesk(path, body);
    setBusy(null);
    if (!r.ok) setMessage({ error: true, text: r.reason });
    else if (name === "validate") setMessage({ error: !r.passed, text: r.passed ? "Validated: every blocking check passed." : "Not validated: a blocking check failed (below)." });
    else if (name === "promote") setMessage({ error: false, text: `Promoted to ${r.to}.` });
    else setMessage({ error: false, text: `Certification ${r.reference} recorded.` });
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-3" id="release-actions">
      <div className="flex flex-wrap items-center gap-2">
        <Button onPress={() => act("validate", `lines/${line}/validate`)} isDisabled={!release.can_validate || !!busy || !desk.reachable}
          id="release-validate">{busy === "validate" ? "Validating…" : "Validate"}</Button>
        <Button variant="primary" onPress={() => act("promote", `lines/${line}/promote`, { to: release.next })}
          isDisabled={!release.can_promote || !!busy || !desk.reachable} id="release-promote">
          {busy === "promote" ? "Promoting…" : NEXT[release.next] || "Promote"}
        </Button>
        <span className={ui.sub} id="release-next">
          {release.next && release.can_promote ? `Next: ${MEANS[release.next]}.` : release.blocked || ""}
        </span>
      </div>
      {release.can_certify && (
        <div className={`${ui.panel} flex flex-wrap items-end gap-3`} id="release-certify" style={{ margin: 0 }}>
          <TextField label="GSMA certification reference" value={reference} onChange={setReference} id="certify-reference" />
          <TextField label="Date (YYYY-MM-DD)" value={on} onChange={setOn} id="certify-date" />
          <Button onPress={() => act("certify", `lines/${line}/certify`, { reference, date: on })} isDisabled={!!busy || !reference.trim()}
            id="certify-record">{busy === "certify" ? "Recording…" : "Record GSMA certification"}</Button>
          <span className={ui.sub}>Certified needs it: the operator&apos;s evidence, recorded here, not issued here.</span>
        </div>
      )}
      {release.certification && (
        <div className={ui.sub} id="release-certification">
          GSMA certification <span className={ui.mono}>{release.certification.reference}</span>, {release.certification.date}, recorded by{" "}
          {release.certification.recorded_by}.
        </div>
      )}
      {message && (
        <div className={`${styles.message} ${message.error ? styles.error : styles.ok}`} id="release-message">{message.text}</div>
      )}
    </div>
  );
}
