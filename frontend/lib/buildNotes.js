"use client";

// Build notes: development notes ("live soon", "arrives with the next release") never show by default. The top bar's
// Build notes switch reveals them, muted, for the team. One setting per browser (localStorage), shared by every
// tab; `?notes=on` or `?notes=off` on any URL sets it from a link. Notes are deleted as the thing they mention lands.
import { useSyncExternalStore } from "react";
import styles from "@/components/ui/ui.module.css";

const STORAGE_ITEM = "buildNotes";
const EVENT = "buildnotes";

function subscribe(onChange) {
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

function read() {
  try {
    return localStorage.getItem(STORAGE_ITEM) === "on";
  } catch {
    return false; // storage blocked: notes stay off
  }
}

export function setBuildNotes(on) {
  try {
    localStorage.setItem(STORAGE_ITEM, on ? "on" : "off");
  } catch {
    /* storage blocked: the switch still works for this page view */
  }
  window.dispatchEvent(new Event(EVENT));
}

export function useBuildNotes() {
  return useSyncExternalStore(subscribe, read, () => false); // the server render is always off
}

// A development note, rendered only with Build notes on. `block` for a note on its own line. `keep` marks a note the
// cleanup leaves: what is simulated is stated here, never on the demo's face.
export function BuildNote({ children, block = false, keep = false }) {
  const on = useBuildNotes();
  if (!on || !children) return null;
  const Tag = block ? "div" : "span";
  return (
    <Tag className={`${styles.buildNote} build-note`} data-keep={keep ? "true" : undefined}>
      <span className={styles.buildNoteLabel}>Build note</span> {children}
    </Tag>
  );
}
