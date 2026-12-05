// `/architecture`: the storytelling view and the technical reference as SVG diagrams, and the
// component-ownership table (which parts of an operator's estate the gateway leaves alone, sits beside, replaces or
// introduces). Diagram sources and the table's JSON are maintained outside this page, in frontend/public/architecture/.
import Region from "@/components/ui/Region";
import OwnershipTable from "@/components/architecture/OwnershipTable";
import OWNERSHIP from "@/public/architecture/component-ownership.json";
import styles from "@/components/ui/ui.module.css";

const DIAGRAMS = [
  {
    id: "storytelling-view",
    title: "Storytelling view",
    alt: "The operator's estate sends events through their standard doors into the Agent Gateway on MongoDB, which serves governed, receipted products to buyers directly or through an aggregator.",
  },
  {
    id: "technical-reference",
    title: "Technical reference",
    alt: "Sources feed Kafka and Atlas Stream Processing into subscriber_facts; change streams drive deterministic services, the console, buyer APIs and partner callbacks.",
  },
];

export default function ArchitecturePage() {
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>Architecture</h1>
        <div className={styles.sub}>
          Two views of the same system, and what the gateway changes in an operator&apos;s estate. Subscribers, source systems and
          traffic are synthetic.
        </div>
      </div>
      {DIAGRAMS.map((d) => (
        <Region key={d.id} id={d.id} title={d.title}
          actions={<a href={`/architecture/${d.id}.svg`} target="_blank" rel="noopener">Open full size →</a>}>
          {/* eslint-disable-next-line @next/next/no-img-element -- a static SVG, shown at its own size; no optimisation to do */}
          <img className={styles.diagram} src={`/architecture/${d.id}.svg`} alt={d.alt} width={1440} height={820} />
        </Region>
      ))}
      <Region id="component-ownership" title="Component ownership"
        sub="What the gateway leaves alone, sits beside, replaces or introduces.">
        <OwnershipTable rows={OWNERSHIP} />
      </Region>
    </div>
  );
}
