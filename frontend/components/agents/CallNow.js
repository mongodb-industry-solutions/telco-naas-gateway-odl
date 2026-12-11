"use client";

// Call now: one call by this agent, made by the fleet's process with the agent's own token. Shows the
// request (the token named, never shown), the governed answer, the agent's round trip and the gateway's own time.
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import styles from "@/components/ui/ui.module.css";

export default function CallNow({ agent, onCalled }) {
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState(null);
  const ownProcess = !agent.identity.interface;

  async function call() {
    setBusy(true);
    try {
      const res = await fetch(`/api/agents/${agent.principal_id}/call`, { method: "POST" });
      setR(res.ok ? await res.json() : { ok: false, reason: `The call could not be made: HTTP ${res.status}.` });
    } catch (e) {
      setR({ ok: false, reason: `The call could not be made: ${e.message || e}.` });
    }
    setBusy(false);
    onCalled?.();
  }

  const shown = r && r.principal_id === agent.principal_id ? r : null;
  return (
    <Region id="agent-call-now" title="Call now" tip="agents_call_now" span={4}>
      {ownProcess ? (
        <div className={styles.sub}>This agent calls from its own process, not the fleet&apos;s: its calls appear below as they arrive.</div>
      ) : (
        <div>
          <Button size="small" onPress={call} isDisabled={busy} data-call-now={agent.principal_id}>Call now</Button>
        </div>
      )}
      {r && !r.ok && !r.outcome && <div className={styles.sub} role="alert">{r.reason}</div>}
      {shown && (
        <div id="call-now-result" className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-1">
            <ValueBadge category="call" value={shown.outcome} />
            {shown.target && <span className={styles.mono}>{shown.target}</span>}
            {shown.status != null && <span className={styles.sub}>HTTP {shown.status}{shown.code ? ` · ${shown.code}` : ""}</span>}
          </div>
          <dl className={styles.dl}>
            <dt>Round trip</dt><dd>{shown.round_trip_ms} ms (the agent&apos;s)</dd>
            <dt>Gateway</dt><dd>{shown.gateway_ms != null ? `${shown.gateway_ms} ms (its own)` : "—"}</dd>
            <dt>Trace</dt><dd className={styles.mono}>{shown.trace_id}</dd>
            <dt>Receipt</dt>
            <dd>{shown.receipt_id ? <><span className={styles.mono}>{shown.receipt_id}</span> <DocButton collection="receipts" docKey={shown.receipt_id} label="" /></> : shown.reason || "none: refused before the gateway"}</dd>
          </dl>
          {shown.request && <pre className={styles.docPre} id="call-now-request">{JSON.stringify(shown.request, null, 2)}</pre>}
          {shown.response != null && <pre className={styles.docPre} id="call-now-response">{JSON.stringify(shown.response, null, 2)}</pre>}
        </div>
      )}
    </Region>
  );
}
