// `/customers` Customers and applications: who buys, through which channel, which agents call
// for them, and what they're enrolled in; the runtime activity of every agent beside the tiles; Run the fleet.
import CustomersView from "@/components/customers/CustomersView";
import Explainer from "@/components/ui/Explainer";
import { Rich } from "@/components/ui/Rich";
import { backend } from "@/lib/backend";
import { CUSTOMERS } from "@/lib/const/content";
import styles from "@/components/ui/ui.module.css";

export default async function CustomersPage() {
  const [c, runtime] = await Promise.all([backend("/api/customers"), backend("/api/customers/runtime")]);
  const how = CUSTOMERS.howAgentsCall;
  return (
    <div className="flex flex-col gap-4">
      <div className={styles.pageHead}>
        <h1>{CUSTOMERS.title}</h1>
        <div className={styles.sub}>{CUSTOMERS.sub}</div>
      </div>
      <CustomersView customers={c.applications} initial={runtime} />
      <Explainer id="how-agents-call" title={how.title} diagram={how.diagram} diagramSrc={how.diagramSrc}>
        <p><Rich parts={how.body} /></p>
      </Explainer>
    </div>
  );
}
