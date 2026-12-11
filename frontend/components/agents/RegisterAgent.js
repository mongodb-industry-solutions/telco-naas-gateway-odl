"use client";

// Register an agent: who it is, which application it acts for, its one purpose, its environments, its
// allow-list and rate limit. The desk makes its credential and delivers the secret to the agent's secret store: the
// secret never comes back here. A session's registrations end at the baseline; their record stays.
import { useState } from "react";
import { Button } from "@via-ds/components/button";
import { Select, SelectItem } from "@via-ds/components/select";
import { TextField } from "@via-ds/components/text-field";
import Region from "@/components/ui/Region";
import { sendDesk } from "@/lib/desk";
import styles from "@/components/ui/ui.module.css";

const ENVIRONMENTS = ["sandbox", "preproduction", "production"];

export default function RegisterAgent({ applications, purposes, onRegistered }) {
  const [form, setForm] = useState({ principal_id: "agent-", name: "", application_id: applications[0]?.application_id,
    purpose: purposes[0], environments: ["sandbox"], allowed: "", limit: "60" });
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));

  async function register() {
    setBusy(true);
    const r = await sendDesk("principals", {
      principal_id: form.principal_id.trim(), name: form.name.trim(), application_id: form.application_id, purpose: form.purpose,
      environments: form.environments, allowed_products: form.allowed.split(",").map((x) => x.trim()).filter(Boolean),
      rate_limit: { limit: Number(form.limit), window: "minute" },
    });
    setBusy(false);
    setSaid(r.ok ? { ok: true, text: `${r.principal_id} registered: its secret went to its secret store (never shown).` } : { ok: false, text: r.reason });
    if (r.ok) onRegistered?.(r.principal_id);
  }

  return (
    <Region id="register-agent" title="Register an agent" tip="agents_register">
      <div className={styles.sandboxPickers}>
        <TextField label="Principal id" value={form.principal_id} onChange={set("principal_id")} id="register-id" />
        <TextField label="Name" value={form.name} onChange={set("name")} id="register-name" />
        <Select label="Application" selectedKey={form.application_id} onSelectionChange={(k) => k != null && set("application_id")(String(k))} id="register-application">
          {applications.map((a) => <SelectItem key={a.application_id} id={a.application_id} textValue={a.name}>{a.name}</SelectItem>)}
        </Select>
        <Select label="Purpose" selectedKey={form.purpose} onSelectionChange={(k) => k != null && set("purpose")(String(k))} id="register-purpose">
          {purposes.map((p) => <SelectItem key={p} id={p} textValue={p}>{p}</SelectItem>)}
        </Select>
        <TextField label="Allow-list (product ids or product lines, comma-separated)" value={form.allowed} onChange={set("allowed")} id="register-allowed" />
        <TextField label="Rate limit (calls a minute)" value={form.limit} onChange={set("limit")} id="register-limit" />
      </div>
      <div className="flex flex-wrap items-center gap-3" role="group" aria-label="Environments">
        {ENVIRONMENTS.map((e) => (
          <label key={e} className="flex items-center gap-1">
            <input type="checkbox" checked={form.environments.includes(e)} data-register-env={e}
              onChange={() => set("environments")(form.environments.includes(e) ? form.environments.filter((x) => x !== e) : [...form.environments, e])} />
            {e}
          </label>
        ))}
        <Button size="small" onPress={register} isDisabled={busy} id="register-submit">Register</Button>
      </div>
      {said && <div className={styles.sub} role={said.ok ? "status" : "alert"} id="register-message">{said.text}</div>}
    </Region>
  );
}
