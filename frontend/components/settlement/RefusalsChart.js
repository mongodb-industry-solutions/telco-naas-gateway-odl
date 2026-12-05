"use client";

// Refusals by reason: one series, so one hue and no legend (the title names it); horizontal bars from one
// baseline, at most 24px thick with a 4px rounded data end, the count at the tip in text ink, a hover tooltip, and
// each bar opens the refused receipts. The labels and counts are text, so the chart is its own table view.
import Link from "next/link";
import { PALETTE } from "@/lib/chartPalette";
import { n, receiptsHref } from "@/components/settlement/fig";
import styles from "@/components/ui/ui.module.css";

export default function RefusalsChart({ period, refusals }) {
  if (!refusals.length) return <div className={styles.sub}>No refusals in this period.</div>;
  const max = Math.max(...refusals.map((r) => r.n));
  return (
    <ol className="settlement-bars" aria-label="Refusals by reason" style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {refusals.map((r) => (
        <li key={r.reason} style={{ display: "grid", gridTemplateColumns: "180px 1fr", alignItems: "center", gap: 12, marginBottom: 2 }}>
          <span className={styles.mono} style={{ fontSize: 13 }}>{r.reason}</span>
          <Link href={receiptsHref(period, { reason: r.reason })} className="settlement-bar" data-reason={r.reason} data-count={r.n}
            title={`${r.reason}: ${n(r.n)} refused calls. Open the receipts.`}
            aria-label={`${r.reason}: ${n(r.n)} refused, open its receipts`}
            style={{ display: "flex", alignItems: "center", gap: 8, minHeight: 28, textDecoration: "none", color: "inherit" }}>
            <span style={{ height: 20, width: `${Math.max(0.5, (85 * r.n) / max)}%`, background: PALETTE.p50,
              borderRadius: "0 4px 4px 0", flex: "none" }} />
            <span style={{ fontVariantNumeric: "tabular-nums" }}>{n(r.n)}</span>
          </Link>
        </li>
      ))}
    </ol>
  );
}
