// `/subscriber/[hash]` the subscriber view: one product-scoped
// fact record, masked, updating live over server-sent events (LiveFacts).
import { notFound } from "next/navigation";
import Tip from "@/components/Tip";
import LiveFacts from "@/components/subscriber/LiveFacts";
import { BACKEND_URL } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

export default async function SubscriberPage({ params }) {
  const { hash } = await params;
  const r = await fetch(`${BACKEND_URL}/api/subscriber/${encodeURIComponent(hash)}`, { cache: "no-store" });
  if (r.status === 404) notFound();
  if (!r.ok) throw new Error(`backend /api/subscriber: HTTP ${r.status}`);
  const s = await r.json();
  return (
    <div className="flex flex-col gap-4">
      <LiveFacts initial={s}
        head={
          <div className={styles.sub}>
            One product-scoped fact record, masked. It updates as facts land, without reloading. <Tip k="fact_record" />
          </div>
        }
      />
    </div>
  );
}
