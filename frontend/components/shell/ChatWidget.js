"use client";

// "Ask the ledger": one assistant, everywhere. A minimised widget bottom-right on every page;
// opened, it says whose identity it reads as, takes a question with the page's context, and shows the answer as text.
// Every receipt the answer cites was checked by the console to exist in the ledger: found ones open as the stored
// receipt; one that doesn't exist is shown as not found, never as a link. The assistant reads through the MongoDB MCP
// server as agw-ledger-assistant, read-only, behind a code guard; it is never on the request or emission path.
import { Fragment, useEffect, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { Button } from "@via-ds/components/button";
import DocButton from "@/components/ui/DocButton";
import styles from "./Shell.module.css";

const CITATION = /(rcpt-[0-9a-f]{20})/g;

// The context payload: {route, product_id?, product_line?, receipt_id?, exception_id?, application_id?};
// only what the page actually has selected is sent. A Studio product line's pages (/studio/{line}/…) send the line.
function pageContext(pathname, params) {
  const ctx = { route: pathname };
  const app = pathname.match(/^\/app\/([^/]+)/);
  if (app) ctx.application_id = decodeURIComponent(app[1]);
  const line = pathname.match(/^\/studio\/([^/]+)/);
  if (line && !["new", "registry"].includes(line[1])) ctx.product_line = decodeURIComponent(line[1]);
  for (const [param, key] of [["product", "product_id"], ["receipt", "receipt_id"], ["exception", "exception_id"]]) {
    if (params.get(param)) ctx[key] = params.get(param);
  }
  return ctx;
}

// The answer as text: plain, with each checked citation as a button that opens the stored receipt (a div: VIA's
// button and dialog render divs, which can't sit in a <p>)
function Answer({ text, cited, notFound }) {
  const found = new Set(cited.map((c) => c.receipt_id));
  const missing = new Set(notFound);
  return (
    <div className={`${styles.chatAnswer} chat-answer`}>
      {text.split(CITATION).map((part, i) => {
        if (found.has(part)) return <DocButton key={i} collection="receipts" docKey={part} label={part} inline />;
        if (missing.has(part)) return <span key={i} className={styles.chatMissing} title="Cited, but not in the ledger">{part} (not found)</span>;
        return <Fragment key={i}>{part}</Fragment>;
      })}
    </div>
  );
}

export default function ChatWidget() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const pathname = usePathname() || "/";
  const params = useSearchParams();
  const context = pageContext(pathname, params);

  useEffect(() => {
    if (!open) return;
    fetch("/api/assistant/status", { cache: "no-store" })
      .then((r) => r.json())
      .then(setStatus)
      .catch(() => setStatus({ reachable: false }));
  }, [open]);

  async function ask(e) {
    e?.preventDefault();
    if (!question.trim() || busy) return;
    setBusy(true);
    setResult(null);
    try {
      const r = await fetch("/api/assistant/ask", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, page: context }) });
      setResult(await r.json());
    } catch (err) {
      setResult({ ok: false, reason: `The console couldn't reach the assistant (${err.message}).` });
    } finally {
      setBusy(false);
    }
  }

  const ready = status?.reachable && status?.ready;
  const refused = result?.calls?.filter((c) => c.refused).length || 0;

  return (
    <div id="chat-widget" className={styles.chat}>
      {open && (
        <section className={styles.chatPanel} role="region" aria-label="Ask the ledger">
          <div className={styles.chatHead}>
            <strong>Ask the ledger</strong>
            <Button size="small" onPress={() => setOpen(false)} aria-label="Minimise the assistant">Minimise</Button>
          </div>
          <p className={`${styles.chatText} chat-identity`}>
            {status?.identity?.says || "Reads the ledger as agw-ledger-assistant: read-only, narrowed in code to the gateway's ledger."}
          </p>
          <ul className={styles.chatContract}>
            <li>It can&apos;t write: its credential is read-only, and its code refuses anything but reads of the ledger.</li>
            <li>Every answer cites the receipts it comes from; the console checks each exists before showing it.</li>
            <li>Never on the request or emission path: answers and deliveries are decided without it.</li>
          </ul>
          {status && !ready && (
            <p className={`${styles.chatText} chat-unavailable`}>
              {!status.reachable ? "The assistant isn't running (make assistant, or make dashboard)."
                : `The assistant isn't configured yet: .env is missing ${status.missing.join(", ")}.`}
            </p>
          )}
          <form onSubmit={ask} className="flex flex-col gap-2">
            <label className={styles.chatLabel} htmlFor="chat-question">
              Question, for example: which applications were refused most this week, and why?
            </label>
            <input id="chat-question" className={styles.chatInput} type="text" value={question} maxLength={500}
              disabled={!ready || busy} onChange={(e) => setQuestion(e.target.value)} />
            <Button type="submit" size="small" variant="primary" isDisabled={!ready || busy || !question.trim()}>
              {busy ? "Reading the ledger…" : "Ask"}
            </Button>
          </form>
          {result && !result.ok && <p className={`${styles.chatText} chat-error`}>{result.reason}</p>}
          {result?.ok && (
            <div className="flex flex-col gap-2" id="chat-result">
              <Answer text={result.answer} cited={result.cited} notFound={result.not_found} />
              <div className={styles.chatLabel} id="chat-how">
                {result.calls.length} read{result.calls.length === 1 ? "" : "s"} of the ledger
                {refused ? `, ${refused} refused by the guard` : ""} · {result.cited.length} receipt{result.cited.length === 1 ? "" : "s"} cited, each checked
                {result.not_found.length ? `, ${result.not_found.length} not found` : ""} · {(result.ms / 1000).toFixed(1)} s · {result.model}
              </div>
            </div>
          )}
          <div className={styles.chatLabel}>Page context it sends</div>
          <pre className={`${styles.chatContext} chat-context`}>{JSON.stringify(context, null, 2)}</pre>
        </section>
      )}
      {!open && (
        <Button variant="primary" onPress={() => setOpen(true)} aria-label="Ask the ledger">
          Ask the ledger
        </Button>
      )}
    </div>
  );
}
