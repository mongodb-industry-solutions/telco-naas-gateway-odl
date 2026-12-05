"use client";

// The readiness levers' state: one source of truth, the backend's /api/feeds (.demo/feeds.json), polled
// every 3 s and refreshed at once when a lever on this page is pulled (the "agw:feeds" window event), so the
// top-bar banner, the lever buttons and the Estate-event notes agree.
import { useEffect, useState } from "react";

const EVENT = "agw:feeds";
// Under uvicorn's 5 s keep-alive: polling at exactly 5 s, Next's proxy reused a socket as uvicorn closed it
// (ECONNRESET → a 500 in the browser console).
const POLL_MS = 3000;

export function announceFeeds(feeds) {
  window.dispatchEvent(new CustomEvent(EVENT, { detail: feeds }));
}

export function useFeeds(initial = null) {
  const [state, setState] = useState(initial ? { feeds: initial, refusal: null } : null);
  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const r = await fetch("/api/feeds", { cache: "no-store" });
        if (r.ok && live) setState(await r.json());
      } catch {
        // the backend is down: the shell already says so; keep the last state
      }
    }
    const onChange = (e) => setState((prev) => ({ refusal: prev?.refusal ?? null, feeds: e.detail }));
    load();
    const timer = setInterval(load, POLL_MS);
    window.addEventListener(EVENT, onChange);
    return () => {
      live = false;
      clearInterval(timer);
      window.removeEventListener(EVENT, onChange);
    };
  }, []);
  return state;
}

export function hhmm(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}
