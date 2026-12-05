// What the demo's face shows.
// The one place that decides what is hidden: every component reads this list. Hiding is a face change only: the back
// end, the routes, the schemas, the seeds and the hot path keep every capability, and every hidden page still answers
// by its URL. To bring a capability back, widen a list here: no component is deleted, no route removed, no revert.
//
// `nav` is the menu, in order ("customers" is the group of applications); an id with no item in content.js's NAV is skipped.
// `applications` are the customer applications in the menu group and on /customers, in this order.
// `app` is the customer application page's parts (/app/[id]).
export const FACE = {
  nav: ["introduction", "customers", "conclusion"],
  applications: ["app-northstar-fraud", "app-alpenmarkt-stores", "app-cedar-fraud"],
  // the application page's parts: production is the environment in use, so the switch, the Sandbox beta list
  // and Preproduction access are hidden; `?env=` still selects an environment, and `environment` is the one a page opens in
  // `hiddenProducts` are never listed on an application page nor opened by default: Alpenmarkt's demo is Quality on Demand;
  // `simulateRequests` is the header's Simulate requests button (hidden: the demo workflow no longer uses it; its route still runs)
  app: { envSwitch: false, sandboxBeta: false, preproductionAccess: false, environment: "production", hiddenProducts: ["site-connectivity", "qos-profiles"], simulateRequests: false },
  // Run single event lists only the selected product's options, each under the label shown here:
  // product_id: [[option_id, label], …]. The backend (services/dashboard/data/events.py) still returns every option; a product with
  // no entry shows its own product call only.
  runOptions: {
    "sim-swap-standard": [["call-sim-swap-standard", "Inbound Standard SIM Swap Request"]],
    "sim-swap-premium": [["call-sim-swap-premium", "Inbound Premium SIM Swap Request"]],
    "sim-swap-subscriptions": [["sim-change", "Swap Subscriber's SIM at Retail store"]],
    "sim-swap-subscriptions-premium": [
      ["sim-change", "Swap Subscriber's SIM at Retail store"],
      ["device-change", "Swap subscriber's device"],
      ["roaming-on", "Subscriber enters roaming space"],
      ["roaming-off", "Subscriber returns to home from roaming"],
    ],
    "quality-on-demand": [["boost-till", "Boost a Till (Munich Marienplatz)"]],
  },
};

// The options Run single event offers for a product: the backend's options, scoped and relabelled by FACE.runOptions.
export function runOptionsFor(productId, options) {
  const all = options || [];
  const entry = FACE.runOptions[productId];
  if (entry) {
    return entry.map(([id, label]) => {
      const o = all.find((x) => x.id === id);
      return o && { ...o, label };
    }).filter(Boolean);
  }
  const own = all.find((o) => o.id === `call-${productId}`);
  return own ? [own] : [];
}

// The applications the face shows, from the backend's list, in the face's order.
export function faceApplications(all) {
  const list = all || [];
  return FACE.applications.map((id) => list.find((a) => a.application_id === id)).filter(Boolean);
}
