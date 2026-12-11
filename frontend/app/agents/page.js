// `/agents`: every agent calling the gateway, by the four IPOE pillars: who it is (Identity),
// what it may do (Policy), what it is doing (Observability) and what it left behind (Evidence). The page reads; the
// desk suspends and restores; the fleet makes "call now". The fleet's process calls only while this page is open.
import Link from "next/link";
import AgentsView from "@/components/agents/AgentsView";
import { backend } from "@/lib/backend";
import styles from "@/components/ui/ui.module.css";

export default async function AgentsPage({ searchParams }) {
  const { agent } = await searchParams;
  const v = await backend("/api/agents");
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Agents</h1>
        <div className={styles.sub}>
          Every agent calling the gateway is a named principal: who it is, what it may do, what it is doing, and the
          evidence each call left. Suspend one and its own calls are refused from the next one, with a receipt.{" "}
          <Link href="/agents/about">Why govern agents here →</Link>
        </div>
      </div>
      <AgentsView initial={v} selected={agent} />
    </div>
  );
}
