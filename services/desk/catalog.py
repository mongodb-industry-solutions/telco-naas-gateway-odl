"""The desk's catalog writes: compose a product line, edit a step, and the product_events record each
decision writes. Removal, with its cascade, and the kept lines are services/desk/session.py's.

A product line is one catalog entry per tier, grouped by `product_line`. The desk is the only writer of
`products` and `product_events`; the console reaches it over HTTP from one module (services/dashboard/desk.py) and
writes nothing itself. Rules enforced here, at compose time, because the schema can't express them across
collections:
- a field leaves only if the registry allows it: never `restricted`, never one with no exposure form, and a
  `derive_only` field only through a derivation its adapter declares;
- a standard tier carries exactly its API's standard fields (locked: required by the CAMARA contract);
- editing is allowed in draft and validated only; editing a validated line returns it to draft;
- seeded lines are read-only in the Studio; their truth is the seed files.

Every function takes the database and a clock, so tests run them on fakes.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

from bson import json_util
from jsonschema import Draft7Validator

from services.answer.adapters import ADAPTERS, Adapter, adapter_for, companions
from sim.kafka import REPO_ROOT

RESERVED = ("new", "registry")  # Studio paths: /studio/new, /studio/registry
LINE_ID = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
TIERS = ("standard", "premium")
EDITABLE = ("draft", "validated")
STEPS = ("product", "sources", "contract", "policy", "offer")  # release: validate and promote (release.py)
PULL_UNITS = {"per_call": "per-call", "per_successful_answer": "per-successful-answer"}  # unit -> rating profile
FRESHNESS_ERROR = (503, "DATA_FRESHNESS_UNAVAILABLE")
PURPOSES = ("dpv:FraudPreventionAndDetection", "dpv:ServiceProvision")
LEGAL_BASES = ("consent", "contract", "legitimate_interest")
WINDOWS = ("minute", "hour", "day")
FAMILIES = ("identity-fraud", "device", "consent", "connectivity-quality")  # products.family
AUTHORIZATION_DEPENDENCY = "consent-platform"  # the legal basis is read for every product: an authorization input

# Template values a line starts from; the Offer step makes them editable, side by side.
TEMPLATE = {
    "standard": {"freshness": {"objective_watermark_age_ms": None, "behaviour": "best_effort", "disclose_as_of": True},
                 "price": {"amount": 0.01, "currency": "GBP", "unit": "per_call"}, "rating_profile": "per-call"},
    "premium": {"freshness": {"objective_watermark_age_ms": 2000, "behaviour": "answer_marked", "disclose_as_of": True},
                "price": {"amount": 0.03, "currency": "GBP", "unit": "per_successful_answer"}, "rating_profile": "per-successful-answer"},
}
QUOTA_DEFAULT = {"limit": 1000, "window": "day"}


class DeskError(Exception):
    """A refusal the desk explains: HTTP status, a sentence for the operator, and the field or step it is about."""

    def __init__(self, status: int, reason: str, field: str | None = None, step: str | None = None):
        super().__init__(reason)
        self.status, self.reason, self.field, self.step = status, reason, field, step

    def body(self) -> dict:
        return {"ok": False, "reason": self.reason, **({"field": self.field} if self.field else {}),
                **({"step": self.step} if self.step else {})}


_validators: dict[str, Draft7Validator] = {}


def schema_problems(collection: str, doc: dict) -> list[str]:
    if collection not in _validators:
        schema = json.loads((REPO_ROOT / "schemas" / f"{collection}.schema.json").read_text(encoding="utf-8"))
        _validators[collection] = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    as_stored = json.loads(json_util.dumps(doc, json_options=json_util.RELAXED_JSON_OPTIONS))
    return [e.message for e in _validators[collection].iter_errors(as_stored)]


def checked(collection: str, doc: dict) -> dict:
    problems = schema_problems(collection, doc)
    if problems:
        raise DeskError(500, f"The desk built an invalid {collection} document: {problems[0]}")
    return doc


def event(db, product: dict, kind: str, actor: str, session: str, now: datetime, *, frm: str | None = None,
          to: str | None = None, step: str | None = None, detail: dict | None = None) -> dict:
    """One governance decision about one product. Inserted once; never updated or deleted."""
    doc = {"event_id": f"pev-{uuid.uuid4().hex[:20]}", "product_id": product["product_id"],
           "product_line": product.get("product_line") or product["product_id"], "kind": kind, "actor": actor,
           "at": now, "session_id": session}
    doc.update({k: v for k, v in (("from", frm), ("to", to), ("step", step), ("detail", detail)) if v})
    db["product_events"].insert_one(checked("product_events", doc))
    return doc


def registry(db) -> dict[str, dict]:
    return {f["field_id"]: f for f in db["field_registry"].find({}, {"_id": 0})}


def check_fields(reg: dict[str, dict], adapter: Adapter, fields: list[str], derivations: list[dict]) -> None:
    """The compose-time block (Stage 1 of the Studio): restricted fields are struck through and never leave;
    derive-only fields leave only through a declared derivation; everything else needs an exposure form."""
    declared = {d.derivation_id: d for d in adapter.derivations}
    for d in derivations:
        known = declared.get(d.get("derivation_id"))
        if known is None or known.field_id != d.get("field_id"):
            raise DeskError(422, f"{adapter.name} declares no derivation {d.get('derivation_id')!r} for {d.get('field_id')}.",
                            field=d.get("field_id"), step="sources")
    derived = {d["field_id"] for d in derivations}
    for fid in fields:
        f = reg.get(fid)
        if f is None:
            raise DeskError(422, f"{fid} is not in the field registry.", field=fid, step="sources")
        if f["treatment"] == "restricted":
            raise DeskError(422, f"{fid} is restricted ({f['sensitivity']}): it can never leave the gateway.", field=fid, step="sources")
        if f.get("storage_pattern") == "LV" and not adapter.request_time:
            raise DeskError(422, f"{fid} is live: its source is asked at the answer by its own adapter, "
                                 "and no fact record holds it.", field=fid, step="sources")
        if f["treatment"] == "derive_only":
            if fid not in derived:
                raise DeskError(422, f"{fid} is derive-only: it can leave only through a declared derivation, never raw.",
                                field=fid, step="sources")
        elif not f.get("exposure_forms"):
            raise DeskError(422, f"{fid} has no exposure form in the registry, so it can't be selected.", field=fid, step="sources")


def dependencies(reg: dict[str, dict], fields: list[str]) -> list[str]:
    deps = sorted({reg[f]["source_dependency_id"] for f in fields if f in reg} - {AUTHORIZATION_DEPENDENCY})
    return deps + [AUTHORIZATION_DEPENDENCY]


def line_products(db, line: str) -> list[dict]:
    docs = list(db["products"].find({"product_line": line}, {"_id": 0}))
    return sorted(docs, key=lambda p: TIERS.index(p["tier"]) if p["tier"] in TIERS else len(TIERS))


def with_standard(adapter: Adapter, fields: list[str], derivations: list[dict] | None) -> list[dict]:
    """The derivations a tier carries: those its adapter's standard response is built through (Device Roaming Status:
    country_from_mcc over the visited PLMN), attached by the desk, then any chosen ones."""
    out = [{"derivation_id": d.derivation_id, "field_id": d.field_id} for d in adapter.derivations
           if d.field_id in adapter.standard_fields and d.field_id in fields]
    return out + [d for d in (derivations or []) if d not in out]


def product_doc(adapter: Adapter, line: str, tier: str, name: str, description: str, fields: list[str],
                reg: dict[str, dict], session: str, now: datetime, *, forms: dict | None = None,
                derivations: list[dict] | None = None, family: str | None = None) -> dict:
    """A draft catalog entry for one tier, from its adapter and the line's template."""
    t = TEMPLATE[tier]
    operator_defined = adapter.api is None
    extension = []
    if tier == "premium":
        extension = [{"name": c.name, **({"field_id": c.field_id} if c.field_id else {})}
                     for c in adapter.extension_candidates if c.field_id is None or c.field_id in fields]
    pid = f"{line}-{tier}"
    doc = {
        "product_id": pid, "product_line": line, "origin": {"kind": "studio", "session_id": session, "composed_at": now},
        "name": name if tier == "standard" else f"{name} (premium)", "description": description,
        "family": family or adapter.family, "kind": "request", "camara_api": adapter.api,
        "api_version": adapter.contract[1] if adapter.contract else "operator-defined-v0",
        "contract_mode": "operator-defined" if operator_defined else ("standard-locked" if tier == "standard" else "extension"),
        "extension_fields": [{**e, "since_release": f"{pid}-r1"} for e in extension],
        **({"extension_errors": [{"status": st, "code": code, "meaning": meaning, "since_release": f"{pid}-r1"}
                                 for st, code, meaning in adapter.declared_errors]} if adapter.declared_errors else {}),
        "tier": tier, "delivery": "pull",
        "fields": list(fields), "purpose": adapter.purpose, "legal_basis_required": "legitimate_interest",
        "freshness": dict(t["freshness"]), "status": "draft",
        "release": {"release_id": f"{pid}-r1", "based_on": None, "approvals": []},
        "price": dict(t["price"]), "rating_profile": t["rating_profile"], "quota_default": dict(QUOTA_DEFAULT),
        "environments": ["sandbox", "preproduction", "production"], "source_dependencies": dependencies(reg, fields),
        "created_at": now,
    }
    if operator_defined:
        doc["field_forms"] = dict(forms or {})
    derivations = with_standard(adapter, fields, derivations)
    if derivations:
        doc["derivations"] = derivations
    return doc


def tier_fields(adapter: Adapter, tier: str, chosen: list[str]) -> list[str]:
    """A CAMARA standard tier is exactly the API's standard fields; a premium tier adds chosen candidate fields. An
    operator-defined line's tiers all carry what was chosen."""
    if adapter.api is None:
        return list(dict.fromkeys(chosen))
    extra = [f for f in chosen if f in {c.field_id for c in adapter.extension_candidates if c.field_id}]
    return list(adapter.standard_fields) + ([f for f in extra if f not in adapter.standard_fields] if tier == "premium" else [])


def default_form(field: dict) -> str | None:
    forms = [f for f in field.get("exposure_forms", []) if f in ("raw", "boolean")]
    return forms[0] if forms else None


def compose(db, req: dict, actor: str, session: str, now: datetime) -> dict:
    """Compose a draft line: one catalog entry per chosen tier, each with a `composed` event."""
    line = str(req.get("line") or "").strip()
    name = " ".join(str(req.get("name") or "").split())
    api = req.get("api")
    tiers = [t for t in TIERS if t in (req["tiers"] if req.get("tiers") is not None else ["standard"])]
    if not LINE_ID.match(line):
        raise DeskError(422, "A line id is 2–41 characters: lower-case letters, digits and hyphens, starting with a letter.", field="line")
    if line in RESERVED:
        raise DeskError(422, f"{line!r} is reserved by the Studio's own pages.", field="line")
    if not name:
        raise DeskError(422, "Give the product line a name.", field="name")
    if not tiers:
        raise DeskError(422, "Choose at least one tier.", field="tiers")
    if api not in ADAPTERS:
        raise DeskError(422, f"No adapter is declared for {api!r}.", field="api")
    adapter = ADAPTERS[api]
    if not adapter.composable:
        raise DeskError(422, f"{adapter.name} is answered at request time by its own adapter: it is seeded, "
                             "not composed in the Studio.", field="api")
    if db["products"].find_one({"product_line": line}, {"_id": 1}) or db["products"].find_one(
            {"product_id": {"$in": [f"{line}-{t}" for t in tiers]}}, {"_id": 1}):
        raise DeskError(409, f"The catalog already has a product line or product called {line}.", field="line")
    reg = registry(db)
    chosen = [f for f in (req.get("fields") or []) if isinstance(f, str)]
    if adapter.api is not None:
        chosen = [f for f in chosen if f not in adapter.standard_fields]
    check_fields(reg, adapter, chosen, [])
    forms = {f: default_form(reg[f]) for f in chosen if adapter.api is None and default_form(reg[f])}
    families = {reg[f]["family"] for f in chosen}
    family = req.get("family") if req.get("family") in FAMILIES else None  # else the adapter's
    docs = [product_doc(adapter, line, t, name, str(req.get("description") or adapter.description), tier_fields(adapter, t, chosen),
                        reg, session, now, forms=forms, family=family) for t in tiers]
    for doc in docs:
        db["products"].insert_one(checked("products", doc))
        event(db, doc, "composed", actor, session, now, to="draft", step="product",
              detail={"api": api or "operator-defined", "tier": doc["tier"], "fields": doc["fields"],
                      **({"families": sorted(families)} if families else {})})
    return {"ok": True, "line": line, "products": [d["product_id"] for d in docs]}


def editable_line(db, line: str) -> tuple[list[dict], Adapter]:
    docs = line_products(db, line)
    if not docs:
        raise DeskError(404, f"No product line {line}.")
    if any((p.get("origin") or {}).get("kind") != "studio" for p in docs):
        raise DeskError(409, "Seeded products are read-only in the Studio: their truth is the seed files.")
    blocked = [p for p in docs if p["status"] not in EDITABLE]
    if blocked:
        raise DeskError(409, f"{blocked[0]['name']} is {blocked[0]['status']}: from sandbox on a product is read-only, and a change "
                             f"is a new release.")
    adapter = adapter_for(docs[0])
    if adapter is None:
        raise DeskError(409, f"No adapter is declared for {docs[0].get('camara_api')!r}.")
    return docs, adapter


def _save(db, before: dict, after: dict, step: str, actor: str, session: str, now: datetime, detail: dict) -> bool:
    """Write one product's edit and its events; a validated product goes back to draft."""
    if after == before:
        return False
    if before["status"] == "validated":
        after["status"] = "draft"
        after["release"] = {k: v for k, v in after["release"].items() if k not in ("validated_at", "checks")}
    db["products"].replace_one({"product_id": before["product_id"]}, checked("products", after))
    event(db, after, "edited", actor, session, now, step=step, detail=detail)
    if before["status"] == "validated":
        event(db, after, "returned_to_draft", actor, session, now, frm="validated", to="draft", step=step,
              detail={"why": "edited after validation: a changed product is unvalidated"})
    return True


def edit(db, line: str, step: str, payload: dict, actor: str, session: str, now: datetime) -> dict:
    if step not in STEPS:
        raise DeskError(404, f"The {step} step isn't edited here.", step=step)
    docs, adapter = editable_line(db, line)
    reg = registry(db)
    changed: list[str] = []

    if step == "product":
        name = " ".join(str(payload.get("name") or docs[0]["name"]).split())
        if not name:
            raise DeskError(422, "Give the product line a name.", field="name", step=step)
        description = str(payload.get("description") if payload.get("description") is not None else docs[0].get("description", ""))
        wanted = [t for t in TIERS if t in (payload.get("tiers") or [p["tier"] for p in docs])]
        if not wanted:
            raise DeskError(422, "A line keeps at least one tier.", field="tiers", step=step)
        have = {p["tier"]: p for p in docs}
        for tier in TIERS:
            if tier in have and tier not in wanted:
                db["products"].delete_one({"product_id": have[tier]["product_id"]})
                event(db, have[tier], "removed", actor, session, now, frm=have[tier]["status"], step=step,
                      detail={"why": "tier removed from the product line"})
                changed.append(have[tier]["product_id"])
            elif tier in wanted and tier not in have:
                base = docs[0]
                chosen = list(dict.fromkeys(f for p in docs for f in p["fields"]))
                doc = product_doc(adapter, line, tier, name, description, tier_fields(adapter, tier, chosen), reg, session, now,
                                  forms=base.get("field_forms"), derivations=base.get("derivations"), family=base.get("family"))
                for k in ("purpose", "legal_basis_required", "quota_default"):
                    doc[k] = base.get(k, doc.get(k))
                db["products"].insert_one(checked("products", doc))
                event(db, doc, "composed", actor, session, now, to="draft", step=step, detail={"tier": tier, "fields": doc["fields"]})
                changed.append(doc["product_id"])
            elif tier in have:
                before = have[tier]
                after = {**before, "name": name if tier == "standard" else f"{name} (premium)", "description": description}
                if _save(db, before, after, step, actor, session, now, {"name": name}):
                    changed.append(before["product_id"])

    elif step == "sources":
        chosen = [f for f in (payload.get("fields") or []) if isinstance(f, str)]
        derivations = [d for d in (payload.get("derivations") or []) if isinstance(d, dict)]
        if adapter.api is not None:
            chosen = [f for f in chosen if f not in adapter.standard_fields]
        check_fields(reg, adapter, chosen, derivations)
        forms_in = payload.get("forms") or {}
        forms = {}
        if adapter.api is None:
            for f in chosen:
                form = forms_in.get(f) or default_form(reg[f])
                if form not in [x for x in reg[f].get("exposure_forms", []) if x in ("raw", "boolean")]:
                    raise DeskError(422, f"{f} can't leave as {form!r}: its registry forms are {', '.join(reg[f].get('exposure_forms', [])) or 'none'}.",
                                    field=f, step=step)
                forms[f] = form
        for before in docs:
            fields = tier_fields(adapter, before["tier"], chosen)
            after = {**before, "fields": fields, "source_dependencies": dependencies(reg, fields)}
            if adapter.api is None:
                after["field_forms"] = forms
            carried = with_standard(adapter, fields, derivations)
            if carried:
                after["derivations"] = carried
            else:
                after.pop("derivations", None)
            if before["tier"] == "premium":  # a field-backed extension leaves with its field
                keep = [e for e in before.get("extension_fields", []) if not e.get("field_id") or e["field_id"] in fields]
                after["extension_fields"] = keep
            if _save(db, before, after, step, actor, session, now, {"fields": fields, **({"forms": forms} if forms else {})}):
                changed.append(before["product_id"])

    elif step == "contract":
        premium = next((p for p in docs if p["tier"] == "premium"), None)
        if premium is None:
            raise DeskError(409, "Only a premium tier declares extension fields; the standard tier is the locked contract.", step=step)
        names = companions([n for n in (payload.get("extension_fields") or []) if isinstance(n, str)])
        candidates = {c.name: c for c in adapter.extension_candidates}
        declared = []
        for n in names:
            c = candidates.get(n)
            if c is None:
                raise DeskError(422, f"{adapter.name} offers no extension field {n!r}.", field=n, step=step)
            if c.field_id and c.field_id not in premium["fields"]:
                raise DeskError(422, f"{n} carries {c.field_id}: select that field on Sources first.", field=n, step=step)
            declared.append({"name": n, **({"field_id": c.field_id} if c.field_id else {}),
                             "since_release": premium["release"]["release_id"]})
        if _save(db, premium, {**premium, "extension_fields": declared}, step, actor, session, now, {"extension_fields": names}):
            changed.append(premium["product_id"])

    elif step == "policy":
        purpose = payload.get("purpose", docs[0]["purpose"])
        basis = payload.get("legal_basis_required", docs[0]["legal_basis_required"])
        if purpose not in PURPOSES:
            raise DeskError(422, f"Unknown purpose {purpose!r}.", field="purpose", step=step)
        if basis not in LEGAL_BASES:
            raise DeskError(422, f"Unknown legal basis {basis!r}.", field="legal_basis_required", step=step)
        quota = payload.get("quota_default") or docs[0].get("quota_default") or QUOTA_DEFAULT
        try:
            quota = {"limit": int(quota["limit"]), "window": quota["window"]}
        except (KeyError, TypeError, ValueError):
            raise DeskError(422, "A quota is a whole number per minute, hour or day.", field="quota_default", step=step) from None
        if quota["limit"] < 1 or quota["window"] not in WINDOWS:
            raise DeskError(422, "A quota is at least 1 per minute, hour or day.", field="quota_default", step=step)
        objective = payload.get("objective_watermark_age_ms")
        if objective is not None:
            try:
                objective = int(objective)
            except (TypeError, ValueError):
                raise DeskError(422, "The freshness objective is a whole number of milliseconds.", field="objective_watermark_age_ms", step=step) from None
            if not 100 <= objective <= 600_000:
                raise DeskError(422, "The freshness objective is between 100 ms and 10 minutes.", field="objective_watermark_age_ms", step=step)
        for before in docs:
            freshness = dict(before["freshness"])
            if objective is not None and freshness["behaviour"] != "best_effort":  # best effort promises no objective
                freshness["objective_watermark_age_ms"] = objective
            after = {**before, "purpose": purpose, "legal_basis_required": basis, "quota_default": quota, "freshness": freshness}
            if _save(db, before, after, step, actor, session, now,
                     {"purpose": purpose, "legal_basis_required": basis, "quota_default": quota,
                      **({"objective_watermark_age_ms": objective} if objective is not None else {})}):
                changed.append(before["product_id"])

    elif step == "offer":
        # Each tier's promise: price, unit and freshness behaviour, side by side. A tier with no
        # extension fields carries nothing beyond the contract on the wire, so it is best effort; a premium
        # tier answers marked or refuses when stale, and may let the buyer choose refuse-if-stale, which declares the
        # product's 503 DATA_FRESHNESS_UNAVAILABLE. The objective is Policy's.
        tiers_in = payload.get("tiers") or {}
        for before in docs:
            t = tiers_in.get(before["tier"])
            if not isinstance(t, dict):
                continue
            try:
                amount = round(float(t.get("amount", before["price"]["amount"])), 4)
            except (TypeError, ValueError):
                raise DeskError(422, f"{before['tier']}: a price is a number of pounds.", field=f"{before['tier']}.amount", step=step) from None
            unit = t.get("unit", before["price"]["unit"])
            behaviour = t.get("behaviour", before["freshness"]["behaviour"])
            marked = bool(before.get("extension_fields"))
            if not 0 <= amount <= 100:
                raise DeskError(422, f"{before['tier']}: a price between £0 and £100.", field=f"{before['tier']}.amount", step=step)
            if unit not in PULL_UNITS:
                raise DeskError(422, f"{before['tier']}: priced per call or per successful answer.", field=f"{before['tier']}.unit", step=step)
            allowed = ("answer_marked", "refuse_if_stale") if marked else ("best_effort",)
            if behaviour not in allowed:
                raise DeskError(422, f"{before['tier']}: {behaviour.replace('_', ' ')} isn't open to this tier: "
                                     + ("it declares the data status, so it answers marked or refuses when stale." if marked
                                        else "it carries nothing beyond the contract, so it is best effort."),
                                field=f"{before['tier']}.behaviour", step=step)
            refuse = behaviour == "refuse_if_stale" or (marked and bool(t.get("buyer_may_refuse")))
            freshness = dict(before["freshness"])
            freshness["behaviour"] = behaviour
            if behaviour != "best_effort" and freshness.get("objective_watermark_age_ms") is None:
                freshness["objective_watermark_age_ms"] = 2000  # Policy's default objective; Policy changes it
            errors = [e for e in before.get("extension_errors", []) if (e["status"], e["code"]) != FRESHNESS_ERROR]
            if refuse:
                errors.append({"status": 503, "code": "DATA_FRESHNESS_UNAVAILABLE", "since_release": before["release"]["release_id"],
                               "meaning": f"Refused rather than answered stale: the facts are beyond the {freshness['objective_watermark_age_ms'] / 1000:g} s "
                                          "objective and the buyer chose refuse_if_stale. About the pipeline, never about the subscriber."})
            after = {**before, "price": {**before["price"], "amount": amount, "unit": unit}, "rating_profile": PULL_UNITS[unit],
                     "freshness": freshness}
            after["extension_errors"] = errors
            if not errors and "extension_errors" not in before:
                after.pop("extension_errors")
            if _save(db, before, after, step, actor, session, now,
                     {"tier": before["tier"], "amount": amount, "unit": unit, "behaviour": behaviour, "buyer_may_refuse": refuse}):
                changed.append(before["product_id"])

    return {"ok": True, "line": line, "step": step, "changed": changed}
