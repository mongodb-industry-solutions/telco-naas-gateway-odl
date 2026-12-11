"use client";

// "Clear the demo": a presenter's control in the hidden menu, shown only in a hosted demo (`/api/maintenance` says `hosted: true`; the laptop's face doesn't change). It confirms with the age of the
// last user action and where it was, so nobody clears a demo another presenter is using without seeing it, then asks the
// console to clear and follows the clear until it ends. The clear archives the ledger and reloads the seed data for every
// presenter; it keeps every earlier archive.
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@via-ds/components/button";
import { Text } from "@via-ds/components/typography";

const POLL_MS = 2000;

function ago(seconds) {
  if (seconds == null) return "never";
  if (seconds < 90) return "a moment ago";
  const m = Math.round(seconds / 60);
  return m < 90 ? `${m} minutes ago` : `${Math.round(m / 6) / 10} hours ago`;
}

export default function ClearDemo() {
  const [info, setInfo] = useState(null); // /api/maintenance
  const [step, setStep] = useState("idle"); // idle | confirm | running | done
  const [message, setMessage] = useState(null);
  const startedAt = useRef(null);

  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/maintenance", { cache: "no-store" });
      const body = await r.json();
      setInfo(body);
      return body;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // while a clear runs: poll until the lease is idle again and the last clear ended after the request
  useEffect(() => {
    if (step !== "running") return undefined;
    const timer = setInterval(async () => {
      const body = await load();
      const last = body?.lease?.last;
      if (body && !body.requested && body.lease.state === "idle" && last?.at && new Date(last.at) >= startedAt.current) {
        setStep("done");
        setMessage(last.result === "ok" ? "The demo is cleared: the seed data is back." : `The clear did not run: ${last.result}`);
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [step, load]);

  if (!info?.hosted) return null;

  const start = async () => {
    setStep("running");
    setMessage("Clearing: the ledger is archived and the seed data reloaded. This takes about a minute.");
    startedAt.current = new Date(Date.now() - 2000);
    try {
      const r = await fetch("/api/maintenance/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        setStep("done");
        setMessage(body.reason || body.detail || `The clear was refused (${r.status}).`);
      }
    } catch {
      setStep("done");
      setMessage("The console did not answer; nothing was cleared.");
    }
  };

  const activity = info.activity;
  return (
    <div id="clear-demo" style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      {step === "idle" && (
        <Button size="small" variant="secondary" id="clear-demo-open" onPress={() => { setMessage(null); load(); setStep("confirm"); }}>
          Clear the demo
        </Button>
      )}
      {step === "confirm" && (
        <>
          <Text>
            Last activity {activity ? `${ago(activity.age_s)} on ${activity.host}` : "never"}. Clearing archives the ledger and reloads
            the seed data for everyone using the demo.
            {!info.can_clear && info.lease.state !== "clearing" && " The archive limit is reached; it is pruned from the laptop first."}
            {info.lease.state === "clearing" && " A clear is already running."}
          </Text>
          <Button size="small" variant="primary" id="clear-demo-confirm" isDisabled={!info.can_clear} onPress={start}>Clear now</Button>
          <Button size="small" variant="tertiary" id="clear-demo-cancel" onPress={() => setStep("idle")}>Cancel</Button>
        </>
      )}
      {(step === "running" || step === "done") && <Text id="clear-demo-status" role="status">{message}</Text>}
      {step === "done" && <Button size="small" variant="tertiary" id="clear-demo-close" onPress={() => setStep("idle")}>Close</Button>}
    </div>
  );
}
