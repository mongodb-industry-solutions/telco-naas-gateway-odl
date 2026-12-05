"use client";

// The application page's right rail: what the gateway did with the call just made, or with the
// receipt selected in the ledger. The gateway's round trip as a pill (the answer service's own `Server-Timing`, passed on
// by the Product call and the action call: only a call made on this page has one), the two documents the answer is made of
// (the runtime receipt, the subscriber's record when the answer read one) and the five dimensions as collapsible cards.
import DocButton from "@/components/ui/DocButton";
import StepHeading from "@/components/ui/StepHeading";
import { APPLICATION } from "@/lib/const/content";
import { Dimensions } from "@/components/workspace/Trace";
import { useLive } from "@/components/workspace/live";
import styles from "@/components/ui/ui.module.css";

function ms(n) {
  return n == null ? "not reported" : `${n < 10 ? n.toFixed(1) : Math.round(n)} ms`;
}

export default function RightRail({ productId, kind }) {
  const { call, trace, selected } = useLive();
  // a gateway call made on this page has the answer service's own Server-Timing; a delivery (a push) has the time from the change
  // reaching the gateway to the callback's acknowledgement, stamped by the emission service. Neither is made up: none, no number.
  const timings = call && call.productId === productId && (!call.body?.receipt_id || call.body.receipt_id === selected) ? call.body?.timings : null;
  const delivered = trace?.kind === "delivery" && trace.receipt_id === selected ? trace.delivery : null;
  const shown = timings ? ms(timings.gateway) : delivered ? ms(delivered.gateway_ms) : "—";
  // The subscriber's record holds SIM, device, roaming and legal-basis history. It tracks no till and no QoS change, so an action
  // product (Quality on Demand) has no record to open: its button is not shown
  const recordApplies = kind !== "action" && trace?.kind !== "action";
  const hasRecord = recordApplies && trace?.subscriber_ref && trace.subscriber_ref !== "—";
  return (
    <div className={styles.railCol} id="right-rail">
    <StepHeading id="step-behind" step={4} title={APPLICATION.stepTitles.behind}
      sub={kind === "action" ? APPLICATION.stepText.behindAction : APPLICATION.stepText.behind} />
    <div className={`${styles.rail} right-rail`}>
      <div className={`${styles.railPill} gateway-roundtrip`} id="gateway-roundtrip"
        title={delivered && !timings ? "From the change reaching the gateway to the callback's acknowledgement" : undefined}>
        Round trip time (gateway): <strong id="gateway-ms">{shown}</strong>
      </div>
      <div className={`${styles.railDocs} rail-docs`}>
        {selected ? <DocButton key={selected} collection="receipts" docKey={selected} label="Runtime Receipt" /> : <span className={styles.sub}>{"{ }"} Runtime Receipt</span>}
        {hasRecord ? <DocButton key={trace.subscriber_ref} collection="subscriber_facts" docKey={trace.subscriber_ref} label="Subscriber Record" />
          : recordApplies && <span className={styles.sub}>{"{ }"} Subscriber Record</span>}
      </div>
      {trace ? <Dimensions t={trace} /> : (
        <div className={`${styles.sub} rail-empty`} id="rail-empty">
          Run a single event, or select a row in Watch Gateway Traffic Live: its result, authorization, readiness, transport and
          rating appear here, as recorded.
        </div>
      )}
    </div>
    </div>
  );
}
