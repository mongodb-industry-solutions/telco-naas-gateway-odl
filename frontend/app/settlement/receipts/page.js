// `/settlement/receipts`: the receipts behind one Settlement figure. The backend runs the same selection to
// the cut-offs the figure was counted to (`cut`), so the count here is the figure that linked here; the latest 50 are
// listed, each openable as the stored document.
import Link from "next/link";
import Region from "@/components/ui/Region";
import ReceiptList from "@/components/settlement/ReceiptList";
import { backend } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

const KEYS = ["line", "partner", "application", "product", "reason", "rating", "data_status", "outcome", "cost_centre"];
const WORDS = { line: "line", partner: "partner", application: "application", product: "product", reason: "refused for",
  rating: "rating", data_status: "freshness", outcome: "outcome", cost_centre: "cost centre" };
const OUTCOMES = { answered: "answered", refused: "refused", not_answered: "not answered, not refused" };

export default async function SettlementReceiptsPage({ searchParams }) {
  const params = await searchParams;
  const period = ["today", "7d", "month"].includes(params.period) ? params.period : "today";
  const q = new URLSearchParams({ period });
  for (const k of [...KEYS, "cut"]) if (params[k]) q.set(k, params[k]);
  const v = await backend(`/api/settlement/receipts?${q.toString()}`);
  const chosen = KEYS.filter((k) => params[k]);
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>The receipts behind a figure</h1>
        <div className={styles.sub}>
          <Link href={`/settlement?period=${period}`}>← Settlement, {(v.periods?.[period] || period).toLowerCase()}</Link>
        </div>
      </div>
      <Region id="selection" title={`${v.count.toLocaleString("en-GB")} receipt${v.count === 1 ? "" : "s"}`}
        sub={v.count > v.receipts.length ? `The latest ${v.receipts.length} are listed.` : null}>
        <div className="flex flex-wrap gap-2" id="selection-terms">
          {chosen.length ? chosen.map((k) => (
            <span key={k}>{WORDS[k]} <span className={styles.mono}>{k === "outcome" ? OUTCOMES[params[k]] || params[k] : params[k]}</span></span>
          )) : <span>every call</span>}
        </div>
        <ReceiptList rows={v.receipts} />
      </Region>
    </div>
  );
}
