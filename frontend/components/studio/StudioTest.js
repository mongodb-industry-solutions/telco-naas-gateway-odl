"use client";

// The Sandbox test's request editor and result: application, environment, narrative line, operation (and maxAge when
// it takes one) → the request as sent, the response (extensions marked) and the receipt the answer service wrote.
// POST /api/product-call through lib/productCall.js; the console writes nothing.
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import { Select, SelectItem } from "@via-ds/components/select";
import { TextField } from "@via-ds/components/text-field";
import ValueBadge from "@/components/ui/ValueBadge";
import JsonPreview from "@/components/ui/JsonPreview";
import { callProduct } from "@/lib/productCall";
import { BuildNote } from "@/lib/buildNotes";
import ui from "@/components/ui/ui.module.css";

const APP_NAMES = {
  "app-studio-test": "Studio (operator test)", "app-northstar-fraud": "Northstar · Fraud Prevention",
  "app-northstar-payments": "Northstar · Payments Authorisation", "app-meridian-fraud": "Meridian · via Lattice",
  "app-cedar-fraud": "Cedar · via Lattice", "app-retail-instore": "Retail · In-store assistant",
};
const CAPTION = {
  sandbox: "Sandbox: test traffic, never billed.",
  preproduction: "Preproduction: approved test-only grants, whitelisted numbers, never billed.",
  production: "Production: rated as a production call would be; the receipt says caller: console.",
};

export default function StudioTest({ test }) {
  const [app, setApp] = useState(test.applications[0]);
  const [env, setEnv] = useState(test.environments[0]);
  const [subscriber, setSubscriber] = useState(test.subscribers[0].subscriber_id);
  const byLocation = test.identifier === "location";  // fiber availability is asked by location
  const [location, setLocation] = useState(test.locations?.[0]?.key);
  const [operation, setOperation] = useState(test.operations[0]?.id);
  const op = test.operations.find((o) => o.id === operation);
  const [maxAge, setMaxAge] = useState(String(op?.max_age?.default ?? 240));
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState(null);

  async function run() {
    setRunning(true);
    const params = { app, env, product: test.product_id, operation, ...(byLocation ? { location } : { subscriber }) };
    if (op?.max_age) params.maxAge = maxAge;
    setResult(await callProduct(params));
    setRunning(false);
  }

  const d = result?.receipt?.dimensions;
  return (
    <div className="flex flex-col gap-3 studio-test">
      <div className={ui.sandboxPickers}>
        <Select label="Application" selectedKey={app} onSelectionChange={(k) => k != null && setApp(String(k))} id="test-application">
          {test.applications.map((a) => <SelectItem key={a} id={a} textValue={APP_NAMES[a] || a}>{APP_NAMES[a] || a}</SelectItem>)}
        </Select>
        <Select label="Environment" selectedKey={env} onSelectionChange={(k) => k != null && setEnv(String(k))} id="test-environment">
          {test.environments.map((e) => <SelectItem key={e} id={e} textValue={e}>{e}</SelectItem>)}
        </Select>
        {byLocation ? (
          <Select label="Customer's address" selectedKey={location} onSelectionChange={(k) => k != null && setLocation(String(k))} id="test-location">
            {test.locations.map((x) => <SelectItem key={x.key} id={x.key} textValue={x.label}>{x.label}</SelectItem>)}
          </Select>
        ) : (
          <Select label="Subscriber" selectedKey={subscriber} onSelectionChange={(k) => k != null && setSubscriber(String(k))} id="test-subscriber">
            {test.subscribers.map((x) => <SelectItem key={x.subscriber_id} id={x.subscriber_id} textValue={x.label}>{x.label}</SelectItem>)}
          </Select>
        )}
        <Select label="Operation" selectedKey={operation} onSelectionChange={(k) => k != null && setOperation(String(k))} id="test-operation">
          {test.operations.map((o) => <SelectItem key={o.id} id={o.id} textValue={o.label}>{o.label}</SelectItem>)}
        </Select>
        {op?.max_age && (
          <TextField label="maxAge (hours)" value={maxAge} onChange={setMaxAge} id="test-max-age"
            description={`${op.max_age.minimum}–${op.max_age.maximum}, default ${op.max_age.default}.`} />
        )}
      </div>
      <div className={ui.sub}>{op?.asks} <span className={ui.mono}>{test.api_root}/{operation}</span></div>
      <div className={ui.scenarioRun}>
        <Button variant="primary" size="small" isDisabled={running} onPress={run} id="test-call">{running ? "Calling…" : "Call"}</Button>
        <span className={ui.caption}>{CAPTION[env]} One call per 2 s.
          {env === "production" && <BuildNote keep>Billing is simulated.</BuildNote>}
        </span>
      </div>
      <div aria-live="polite" id="test-result">
        {result && !result.ok && <div className={`${ui.scenarioResult} ${ui.refused}`}>{result.reason}</div>}
        {result?.ok && (
          <div className="flex flex-col gap-2" data-status={result.status}>
            <JsonPreview label={`Request · ${result.request.method} ${result.request.path}`}
              preview={{ raw: JSON.stringify(result.request.body, null, 2),
                lines: [{ indent: 0, kind: "standard", segments: [{ t: JSON.stringify(result.request.body), c: "str" }] }] }} />
            <JsonPreview label={`Response · HTTP ${result.status}`} preview={{ lines: result.response_lines, raw: JSON.stringify(result.response, null, 2) }} />
            {result.receipt ? (
              <div className={`${ui.scenarioResult} test-receipt`} data-receipt-id={result.receipt.receipt_id}>
                <div className="flex flex-wrap items-center gap-1">
                  <span className={ui.badgeLabel}>Receipt</span> <span className={ui.mono}>{result.receipt.receipt_id}</span>
                  <ValueBadge category="auth" value={d.authorization.state} />
                  <ValueBadge category="ready" value={d.readiness.state} />
                  <ValueBadge category="result" value={d.result.state} />
                  <ValueBadge category="rating" value={d.rating.state} />
                </div>
                <div className={ui.sub} id="test-entitlement">
                  {result.receipt.grant_id ? `Entitlement: ${result.receipt.grant_id}` : "No entitlement"}
                  {result.receipt.entitlement ? ` (${result.receipt.entitlement.quota.limit} a ${result.receipt.entitlement.quota.window})` : ""}
                  {d.authorization.reasons.length ? ` · refused for ${d.authorization.reasons.join(", ").toLowerCase().replaceAll("_", " ")}; the wire said ${d.transport.error_code}` : ""}
                </div>
              </div>
            ) : <div className={ui.sub}>No receipt: the gateway refused before attributing the call (HTTP {result.status}).</div>}
          </div>
        )}
      </div>
    </div>
  );
}
