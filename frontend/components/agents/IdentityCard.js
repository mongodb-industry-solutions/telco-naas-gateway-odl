// Identity (IPOE): who is acting, proven. The principal under its application and partner, its purpose and
// environments (one per token), its door, and its credential.
import Region from "@/components/ui/Region";
import ValueBadge from "@/components/ui/ValueBadge";
import DocButton from "@/components/ui/DocButton";
import styles from "@/components/ui/ui.module.css";

const utc = (s) => (s ? `${s.slice(0, 16).replace("T", " ")} UTC` : "—");

export default function IdentityCard({ agent }) {
  const i = agent.identity;
  return (
    <Region id="agent-identity" title="Identity" tip="agents_identity" span={4}
      actions={<DocButton collection="buyers" docKey={agent.principal_id} label="" />}>
      <dl className={styles.dl}>
        <dt>Principal</dt><dd className={styles.mono}>{agent.principal_id}</dd>
        <dt>Application</dt><dd>{i.application} <span className={`${styles.sub} ${styles.mono}`}>{i.application_id}</span></dd>
        <dt>Organisation</dt><dd>{i.organisation}{i.partner ? ` · via ${i.partner}` : ""}</dd>
        <dt>Route</dt><dd>{i.route ? <ValueBadge category="route" value={i.route} /> : "—"}</dd>
        <dt>Purpose</dt><dd className={styles.mono}>{i.purposes.join(", ")}</dd>
        <dt>Environments</dt><dd className="flex flex-wrap gap-1">{i.environments.map((e) => <ValueBadge key={e} category="env" value={e} />)}</dd>
        <dt>Door</dt><dd>{i.interface ? `${i.interface.toUpperCase()}, every ${i.every_s} s while watched` : "its own process (not the fleet's)"}</dd>
        <dt>Credential</dt><dd>{i.credential ? `${i.credential.kind} ${utc(i.credential.at)}` : "none recorded"}</dd>
      </dl>
    </Region>
  );
}
