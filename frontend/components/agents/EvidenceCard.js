"use client";

// Evidence (IPOE): the credential history, append-only: every token issued and refused, every provisioning,
// rotation, suspension, restoration and policy change, with who decided. Each opens as the stored document; the
// receipts are in "Its own calls".
import Region from "@/components/ui/Region";
import BoundedTable from "@/components/ui/BoundedTable";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import Empty from "@/components/ui/Empty";
import styles from "@/components/ui/ui.module.css";

function what(e) {
  if (e.kind === "token_issued") return `${e.token_id} · ${e.environment} · ${e.purpose}`;
  if (e.kind === "policy_changed" && e.detail) {
    return Object.keys(e.detail.after || {}).map((k) => `${k}: ${JSON.stringify(e.detail.before?.[k] ?? null)} → ${JSON.stringify(e.detail.after[k])}`).join("; ");
  }
  return e.reason || "";
}

const COLUMNS = [
  { key: "at", header: "At (UTC)", cell: (e) => <span className={styles.mono}>{e.at?.slice(0, 19).replace("T", " ")}</span> },
  { key: "kind", header: "Event", cell: (e) => <ValueBadge category="cev" value={e.kind} /> },
  { key: "what", header: "What", cell: (e) => <span className={styles.sub}>{what(e)}</span> },
  { key: "actor", header: "Decided by", cell: (e) => e.actor },
  { key: "doc", header: "", cell: (e) => <DocButton collection="credential_events" docKey={e.event_id} label="" /> },
];

export default function EvidenceCard({ agent }) {
  return (
    <Region id="agent-evidence" title="Credential history" tip="agents_evidence">
      {agent.events.length ? (
        <BoundedTable label="Credential history" columns={COLUMNS} rows={agent.events} rowKey={(e) => e.event_id} />
      ) : (
        <Empty>No credential events yet: make agents-env provisions each agent&apos;s credential.</Empty>
      )}
    </Region>
  );
}
