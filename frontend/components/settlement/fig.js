// Settlement figures: every number links to the receipts it was counted from. The selection is the same
// one the backend turns into a receipts query, to the same cut-offs, so the list's count is the figure.
import Link from "next/link";
import styles from "@/components/ui/ui.module.css";

export const n = (x) => (x ?? 0).toLocaleString("en-GB");

// `period` is { id, cut }: the cut-offs the page's figures were counted to travel with every link, so the receipts are
// counted to the same cut-off even after metering has rebuilt the day
export function receiptsHref(period, sel) {
  const q = new URLSearchParams({ period: period.id });
  for (const [k, v] of Object.entries(sel || {})) if (v) q.set(k, v);
  if (period.cut) q.set("cut", period.cut);
  return `/settlement/receipts?${q.toString()}`;
}

export function money(list) {
  if (!list?.length) return null;
  return list
    .map((m) => new Intl.NumberFormat("en-GB", { style: "currency", currency: m.currency, minimumFractionDigits: 2,
      maximumFractionDigits: 4 }).format(m.amount))
    .join(" + ");
}

// A count (or an amount) that opens its receipts; zero and nothing are plain text: there are no receipts to open
export function Fig({ value, period, sel, label, isMoney = false }) {
  const text = isMoney ? money(value) : n(value);
  if (!text || (!isMoney && !value)) return <span className={styles.sub}>{isMoney ? "–" : "0"}</span>;
  return (
    <Link href={receiptsHref(period, sel)} className="settlement-fig" data-sel={JSON.stringify(sel)}
      data-count={isMoney ? undefined : value} aria-label={label ? `${label}: ${text}, open its receipts` : undefined}>
      {text}
    </Link>
  );
}
