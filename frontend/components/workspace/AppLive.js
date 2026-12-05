"use client";

// An application page's live parts: one provider polls GET /api/app/{id}/runtime?env= every 2 s
// while the page is visible, and the ledger and the Simulate requests button read it. Reading it is also a read of
// the fleet's status, which keeps the agents calling while someone looks (they call only while watched). Simulate
// requests runs this application's agents only, for 30 s, through the fleet process: the ledger fills as it runs.
import { Suspense, useCallback, useContext, useEffect, useRef, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { Button } from "@via-ds/components/button";
import Runtime from "@/components/workspace/Runtime";
import { Live } from "@/components/workspace/live";
import { APPLICATION } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

// under uvicorn's 5 s keep-alive (lib/feeds.js)
const POLL_MS = 2000;

// The receipt in the URL (?receipt=) is the page's one selection: a reload, "Ask the ledger" and the chat widget all see
// it. The ledger's rows, the right rail and a single event's result read the same one, so a run selects its row even
// while the ledger tile is minimized. It is written with the History API, which Next folds into
// useSearchParams at once and without asking the server for the page again: "Ask the ledger" sees it as the run ends.
function FromUrl({ selected, pick }) {
  const wanted = useSearchParams().get("receipt");
  useEffect(() => {
    if (wanted && wanted !== selected) pick(wanted);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted]);
  return null;
}

export function LiveProvider({ applicationId, environment, initial, children }) {
  const pathname = usePathname();
  const [v, setV] = useState(initial);
  const [call, setCall] = useState(null);  // the last single event: { option, body, productId }
  const [selected, setSelected] = useState(null);
  const [trace, setTrace] = useState(null);
  const latest = useRef(null);
  const pick = useCallback(async (receiptId) => {
    latest.current = receiptId;
    setSelected(receiptId);
    setTrace(null);
    try {
      const r = await fetch(`/api/trace/${encodeURIComponent(receiptId)}`);
      if (latest.current === receiptId) setTrace(r.ok ? await r.json() : null);
    } catch {
      if (latest.current === receiptId) setTrace(null);
    }
  }, []);
  const select = useCallback((receiptId) => {
    const q = new URLSearchParams(window.location.search);
    q.set("receipt", receiptId);
    window.history.replaceState(null, "", `${pathname}?${q}`);
    pick(receiptId);
  }, [pathname, pick]);
  const load = useCallback(async () => {
    try {
      const r = await fetch(`/api/app/${encodeURIComponent(applicationId)}/runtime?env=${environment}`, { cache: "no-store" });
      if (r.ok) setV(await r.json());
    } catch {
      // the backend is down: the shell says so; keep the last rows
    }
  }, [applicationId, environment]);

  useEffect(() => {
    const timer = setInterval(() => document.visibilityState === "visible" && load(), POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <Live.Provider value={{ v, load, applicationId, environment, call, setCall, selected, select, trace }}>
      <Suspense fallback={null}><FromUrl selected={selected} pick={pick} /></Suspense>
      {children}
    </Live.Provider>
  );
}

const utc = (ms) => new Date(ms).toISOString().slice(11, 19);

export function SimulateRequests() {
  const { v, load, applicationId } = useContext(Live);
  const [said, setSaid] = useState(null);
  const [asking, setAsking] = useState(false);
  const run = v.fleet?.run || {};
  const ends = run.running && run.started_at && run.seconds ? Date.parse(run.started_at) + run.seconds * 1000 : null;

  async function start() {
    setSaid(null);
    setAsking(true);
    try {
      const r = await fetch(`/api/app/${encodeURIComponent(applicationId)}/simulate`, { method: "POST" });
      const body = r.ok ? await r.json() : { ok: false, reason: `The fleet could not be asked: HTTP ${r.status}.` };
      if (!body.ok) setSaid(body.reason);
    } catch (e) {
      setSaid(`The fleet could not be asked: ${e.message || e}.`);
    } finally {
      setAsking(false);
      load();
    }
  }

  return (
    <div className="flex flex-col items-end gap-1" id="simulate">
      <Button variant="primary" size="small" onPress={start} isDisabled={asking || !v.fleet?.reachable || run.running} data-simulate>
        {run.running ? "Running…" : APPLICATION.simulate}
      </Button>
      {run.running && <span className={styles.sub} id="simulate-status">Running{ends ? `, ends ${utc(ends)} UTC` : ""}: this application&apos;s agents are calling.</span>}
      {said && <span className={styles.sub} role="alert">{said}</span>}
    </div>
  );
}

export function LiveLedger() {
  const { v } = useContext(Live);
  return <Runtime rows={v.runtime} />;
}
