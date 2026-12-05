"use client";

// The Request and Response panels: permanent, with Copy, each under its title and its caption. Before a
// run they show the shapes the selected product's own operation sends and returns (`sample`, from the backend:
// services/dashboard/data/sample.py); after a run, the call's own request and response, as returned.
//
// A subscription has no request: the operator sends the event to the application's callback, so its Request panel is a
// sentence, never a code block, and its Response is the delivery the gateway sent (the receipt's answer snapshot, read from
// the trace of the delivery that the single event caused).
import JsonPreview from "@/components/ui/JsonPreview";
import { useLive } from "@/components/workspace/live";
import { requestLines } from "@/lib/requestLines";
import { APPLICATION } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

const raw = (o) => JSON.stringify(o, null, 2);
const PUSH = ["scenario", "lever"];  // single events that publish a source event: the gateway answers with a delivery

// the panels' text for one run: a gateway call has its own request and response; a source event has the delivery it caused;
// any other single event, the route and its answer
function ofCall(call, trace) {
  const { option, body } = call;
  if (PUSH.includes(option.kind)) {
    const mine = call.receiptId && trace && trace.receipt_id === call.receiptId ? trace : null;
    const sent = mine?.answer ? { lines: mine.answer.lines, raw: mine.answer.raw, label: `Response · delivered to ${mine.delivery?.callback || "the application's callback"}` } : null;
    let note = null;
    if (!body.ok) note = body.reason;
    else if (call.delivery?.waiting) note = "Waiting for the gateway's delivery…";
    else if (mine && !sent) note = "The gateway sent nothing: it decided not to deliver. Authorization and readiness, on the right, say why.";
    else if (!mine) note = "No delivery was recorded: see the line above.";
    return { push: true, request: null, response: sent, note };
  }
  if (body.request) {
    const req = { ...body.request, body: body.request.body || {} };
    return {
      label: `${body.request.method} ${body.request.path}`,
      request: { raw: raw({ method: req.method, path: req.path, headers: req.headers, body: body.request.body }), ...requestLines(req) },
      response: body.response ? { lines: body.response_lines || [], raw: raw(body.response), label: `HTTP ${body.status}` } : null,
    };
  }
  const query = Object.fromEntries(Object.entries(option.run.query || {}));
  const req = { method: option.run.method, path: option.run.path, headers: {}, body: query };
  const answer = Object.fromEntries(Object.entries(body).filter(([k]) => k !== "ok"));
  return {
    label: `${option.run.method} ${option.run.path}`,
    request: { raw: raw({ method: req.method, path: req.path, body: query }), ...requestLines(req) },
    response: { lines: requestLines({ headers: {}, body: Object.fromEntries(Object.entries(answer).filter(([, v]) => typeof v !== "object" || v === null)) }).lines, raw: raw(answer), label: body.ok ? "answered" : "refused" },
  };
}

function Panel({ id, title, caption, when, shows, children }) {
  return (
    <div id={id} className={`${styles.callPanel} ${when}`} data-shows={shows}>
      <h3 className={styles.callTitle}>{title}</h3>
      <div className={styles.callCaption}>{caption}</div>
      {children}
    </div>
  );
}

export default function CallPanels({ productId, sample }) {
  const { call, trace } = useLive();
  const ran = call && call.productId === productId && call.body ? ofCall(call, trace) : null;
  const push = ran ? !!ran.push : !!sample && !sample.request && sample.operation?.method === "CALLBACK";
  const req = !push && (ran ? ran.request : (sample?.request ? { raw: raw(sample.request), ...requestLines({ ...sample.request, body: sample.request.body || {} }) } : null));
  const res = ran ? ran.response : (sample?.response ? { ...sample.response, label: "sample" } : null);
  const when = ran ? "call-ran" : "call-sample";
  const shows = ran ? "call" : "sample";
  const text = APPLICATION.callPanels;
  return (
    <>
      <Panel id="call-request" title={text.request.title} caption={text.request.caption} when={when} shows={shows}>
        {push ? <div className={`${styles.sub} no-request`}>{text.noRequest}</div>
          : req ? <JsonPreview label={ran ? `Request · ${ran.label}` : `Request · sample${sample?.request ? ` · ${sample.request.method} ${sample.request.path}` : ""}`} preview={req} />
          : <div className={styles.sub}>{sample?.note || "Choose a product to see the request it takes."}</div>}
      </Panel>
      <Panel id="call-response" title={text.response.title} caption={text.response.caption} when={when} shows={shows}>
        {res ? <JsonPreview label={ran ? (res.label.startsWith("Response") ? res.label : `Response · ${res.label}`) : "Response · sample"} preview={res} />
          : <div className={styles.sub}>{ran ? (ran.note || "The gateway sent no answer: see the line above.") : "Choose a product to see the response it gives."}</div>}
      </Panel>
    </>
  );
}
