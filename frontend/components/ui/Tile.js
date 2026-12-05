"use client";

// A minimizable tile: a Region whose body can be folded away, leaving its title
// row. `minimized` is how it loads. The body stays mounted when folded (hidden, not removed), so a row selected or a
// value that arrives while it is folded is still there when it opens, and "Ask the ledger" can anchor to it. Any part of
// the page can open one by id: window.dispatchEvent(new CustomEvent("tile-open", { detail: "runtime" })).
import { useEffect, useState } from "react";
import { Card } from "@via-ds/components/card";
import Tip from "@/components/Tip";
import { BuildNote } from "@/lib/buildNotes";
import styles from "./ui.module.css";

export default function Tile({ id, title, step, tip, actions, sub, foot, note, minimized = false, className = "", bodyClassName = "", children }) {
  const [open, setOpen] = useState(!minimized);

  useEffect(() => {
    const onOpen = (e) => e.detail === id && setOpen(true);
    window.addEventListener("tile-open", onOpen);
    return () => window.removeEventListener("tile-open", onOpen);
  }, [id]);

  return (
    <Card id={id} className={`${styles.region} ${styles.tile} tile ${className}`} data-minimized={open ? "no" : "yes"}>
      <div className={styles.regionHead}>
        <div className={styles.titleRow}>
          <button type="button" className={`${styles.tileToggle} tile-toggle`} aria-expanded={open} aria-controls={`${id}-body`}
            aria-label={`${open ? "Minimize" : "Expand"} ${title}`} data-tile-toggle={id} onClick={() => setOpen((o) => !o)}>
            <span aria-hidden="true">{open ? "▾" : "▸"}</span>
          </button>
          {step && <span className={`${styles.stepBadge} step-badge`} aria-hidden="true" data-step={step}>{step}</span>}
          <h2 className={styles.tileTitle} onClick={() => setOpen((o) => !o)}>{title}</h2>
          {tip && <Tip k={tip} />}
        </div>
        {actions && open && <div className={styles.actions}>{actions}</div>}
      </div>
      <div id={`${id}-body`} className={`${styles.tileBody} ${bodyClassName}`} hidden={!open}>
        {sub && <div className={styles.sub}>{sub}</div>}
        {children}
        {foot && <div className={styles.foot}>{foot}</div>}
        {note && <BuildNote block>{note}</BuildNote>}
      </div>
    </Card>
  );
}
