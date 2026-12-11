"""Validate, Promote and the GSMA certification record.

Validate runs every check on a composed line and records them on each tier (`release.checks`), each blocking or a
warning, passed or not, with its reason and the step to fix it in:
- the allow-list: every field one the registry lets leave (never restricted; derive-only only through a declared
  derivation; an exposure form, and for operator-defined, the declared form one of the field's);
- purposes: the line's purpose is one every selected field allows;
- the contract compiles: an adapter executes the API; the imported definition is the one SOURCE.md hashes; an
  operator-defined line's generated contract carries every selected field; every extension is one the API offers,
  a field-backed one with its field; a product refusing when stale declares its 503;
- the offer is complete: a price, a unit and a freshness behaviour fit for a pull product;
- **blocking, per source:** its processor is deployed and running, the deployed pipeline is the repo's (sha256 as
  `ingest.deploy` records it), its watermark is within its objective, and it lists every selected field's family;
- **a warning, never a block:** no record holds a selected family yet ("no data yet: use the Sandbox
  lever"), so a brand-new family passes Validate the first time.
All blocking checks passed: draft → validated (`validated` event); otherwise the status stays (`validation_failed`).

Promote moves a whole line one step: validated → sandbox → certified → live. Certified needs a recorded GSMA
certification on every tier (`release.approvals[]`, kind gsma_certification: the Release page's form). Every
transition is a `product_events` record with its actor.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

from services.answer.adapters import Adapter, adapter_for, operator_defined
from services.dashboard.data.portfolio import watermark
from services.desk.catalog import DeskError, check_fields, checked, event, line_products, registry
from sim.kafka import REPO_ROOT

PROMOTIONS = {"validated": "sandbox", "sandbox": "certified", "certified": "live"}
PULL_UNITS = ("per_call", "per_successful_answer")
PULL_BEHAVIOURS = ("best_effort", "answer_marked", "refuse_if_stale")
FRESHNESS_CODE = (503, "DATA_FRESHNESS_UNAVAILABLE")


def family_of(field_id: str) -> str:
    head, _, rest = field_id.partition(".")
    return rest if head == "as_of" else head


def _check(name: str, passed: bool, reason: str, step: str, blocking: bool = True) -> dict:
    return {"check": name, "passed": bool(passed), "blocking": blocking, "reason": reason, "step": step}


def contract_hash_ok(adapter: Adapter) -> tuple[bool, str]:
    """The imported definition is the file SOURCE.md records, byte for byte (its sha256)."""
    directory, pin, filename = adapter.contract
    folder = REPO_ROOT / "contracts" / "camara" / directory / pin
    path, source = folder / filename, folder / "SOURCE.md"
    if not path.exists() or not source.exists():
        return False, f"CAMARA {directory} {pin}: {filename} is not imported"
    row = next((ln for ln in source.read_text(encoding="utf-8").splitlines() if f"`{filename}`" in ln), "")
    recorded = re.search(r"`([0-9a-f]{64})`", row)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if not recorded or recorded.group(1) != actual:
        return False, f"{filename} doesn't match the sha256 SOURCE.md records"
    return True, f"CAMARA {directory} {pin}, {filename} as SOURCE.md records it"


def deployed_sha(db, processor: str) -> str | None:
    from ingest.deploy import DEPLOYMENTS_COLL

    last = db[DEPLOYMENTS_COLL].find_one({"processor": processor}, sort=[("deployed_at", -1)])
    return (last or {}).get("pipeline_sha256")


def repo_sha(db, processor: str) -> str | None:
    from ingest.asp import load_pipeline, pipeline_sha256, pipeline_values
    from ingest.deploy import PROCESSORS

    if processor not in PROCESSORS:
        return None
    return pipeline_sha256(load_pipeline(PROCESSORS[processor], pipeline_values(db)))


def holds(db, family: str) -> bool:
    return db["subscriber_facts"].find_one({"$or": [{f"{family}.0": {"$exists": True}}, {family: {"$type": "object"}}]}, {"_id": 1}) is not None


def checks(db, docs: list[dict], adapter: Adapter, workspace: dict, now: datetime) -> list[dict]:
    reg = registry(db)
    head = docs[0]
    fields = list(dict.fromkeys(f for p in docs for f in p.get("fields", [])))
    out = []

    # the allow-list
    try:
        check_fields(reg, adapter, fields, head.get("derivations") or [])
        bad_forms = [f for f, form in (head.get("field_forms") or {}).items() if form not in reg.get(f, {}).get("exposure_forms", [])]
        if adapter.api is None and (not fields or bad_forms or set(fields) - set(head.get("field_forms") or {})):
            raise DeskError(422, "Every selected field needs a form its registry entry allows." if fields
                            else "An operator-defined product is exactly its fields: select at least one.", step="sources")
        out.append(_check("allow_list", True, f"{len(fields)} field(s), each one the registry lets leave", "sources"))
    except DeskError as e:
        out.append(_check("allow_list", False, e.reason, "sources"))

    # purposes
    refused = [f for f in fields if head["purpose"] not in reg.get(f, {}).get("allowed_purposes", [])]
    out.append(_check("purposes", not refused,
                      f"{', '.join(refused)} not allowed for {head['purpose']}" if refused else f"every field allows {head['purpose']}", "policy"))

    # the contract compiles
    if not adapter.served:
        out.append(_check("contract", False, f"no adapter executes {adapter.name} yet", "contract"))
    elif adapter.contract:
        ok, why = contract_hash_ok(adapter)
        out.append(_check("contract", ok, why, "contract"))
    else:
        props = operator_defined.response_properties(head, reg)
        out.append(_check("contract", bool(props) and len(props) == len(fields),
                          f"generated: {len(props)} field(s) on the wire" if props else "the generated contract carries no field", "contract"))
    offered = {c.name: c for c in adapter.extension_candidates}
    ext_problems = []
    for p in docs:
        for e in p.get("extension_fields", []):
            c = offered.get(e["name"])
            if c is None:
                ext_problems.append(f"{p['tier']}: {e['name']} isn't one {adapter.name} offers")
            elif c.field_id and c.field_id not in p["fields"]:
                ext_problems.append(f"{p['tier']}: {e['name']} without its field {c.field_id}")
        if p["tier"] == "premium" and not p.get("extension_fields"):
            ext_problems.append("premium declares no extension field")
        if p["freshness"]["behaviour"] == "refuse_if_stale" and FRESHNESS_CODE not in {(x["status"], x["code"]) for x in p.get("extension_errors", [])}:
            ext_problems.append(f"{p['tier']} refuses when stale but doesn't declare 503 DATA_FRESHNESS_UNAVAILABLE")
    out.append(_check("extensions_declared", not ext_problems, "; ".join(ext_problems) or "every extension declared, with its field", "contract"))

    # the offer
    offer_problems = []
    for p in docs:
        price = p.get("price") or {}
        if not isinstance(price.get("amount"), (int, float)) or price["amount"] < 0 or price.get("unit") not in PULL_UNITS:
            offer_problems.append(f"{p['tier']}: a price per call or per successful answer")
        if p["freshness"]["behaviour"] not in PULL_BEHAVIOURS:
            offer_problems.append(f"{p['tier']}: {p['freshness']['behaviour']} isn't a pull behaviour")
    out.append(_check("offer", not offer_problems, "; ".join(offer_problems) or "price, unit and freshness behaviour for every tier", "offer"))

    # every source: deployed, the repo's pipeline, current, projecting the families (blocking)
    deps = {d["dependency_id"]: d for d in db["source_dependencies"].find({"dependency_id": {"$in": head.get("source_dependencies", [])}}, {"_id": 0})}
    for dep_id in head.get("source_dependencies", []):
        dep = deps.get(dep_id)
        if dep is None:
            out.append(_check(f"pipeline:{dep_id}", False, f"no source dependency {dep_id}", "sources"))
            continue
        if dep.get("mechanism") == "REQUEST-TIME-API":  # a request-time source has no pipeline to check; it is asked at the answer
            out.append(_check(f"pipeline:{dep_id}", True, f"{dep['name']}: asked at the answer (request-time)", "sources"))
            continue
        proc = (workspace.get("processors") or {}).get(dep["processor"]) or {}
        mark = watermark(dep, workspace, now)
        wanted = sorted({family_of(f) for f in fields if reg.get(f, {}).get("source_dependency_id") == dep_id})
        missing = [f for f in wanted if f not in dep.get("families", [])]
        problems = []
        if workspace.get("error"):
            problems.append(f"the processors' state can't be read ({workspace['error']})")
        elif not proc:
            problems.append(f"processor {dep['processor']} isn't deployed")
        elif proc.get("state") != "STARTED":
            problems.append(f"processor {dep['processor']} is {str(proc.get('state', 'unknown')).lower()}")
        if not problems:
            deployed, repo = deployed_sha(db, dep["processor"]), repo_sha(db, dep["processor"])
            if repo and deployed != repo:
                problems.append(f"{dep['processor']} runs pipeline {(deployed or 'none')[:12]}, the repo has {repo[:12]}: redeploy")
            if mark["state"] != "current" and (mark["age_ms"] is None or mark["objective_ms"] is None or mark["age_ms"] > mark["objective_ms"]):
                problems.append(f"{dep['name']} is {mark['state']}, beyond its objective")
        if missing:
            problems.append(f"{dep['name']} doesn't project {', '.join(missing)}")
        out.append(_check(f"pipeline:{dep_id}", not problems, "; ".join(problems) or
                          f"{dep['processor']} running the repo's pipeline, current" + (f", projecting {', '.join(wanted)}" if wanted else ""),
                          "sources"))

    # data flowing: a warning only
    for fam in sorted({family_of(f) for f in fields}):
        has = holds(db, fam)
        out.append(_check(f"data:{fam}", has, f"records hold {fam}" if has else f"no data yet for {fam}: use the Sandbox lever",
                          "sources", blocking=False))
    return out


def studio_line(db, line: str) -> tuple[list[dict], Adapter]:
    docs = line_products(db, line)
    if not docs:
        raise DeskError(404, f"No product line {line}.")
    if any((p.get("origin") or {}).get("kind") != "studio" for p in docs):
        raise DeskError(409, "Seeded products are released by the seed files, not in the Studio.")
    adapter = adapter_for(docs[0])
    if adapter is None:
        raise DeskError(409, f"No adapter is declared for {docs[0].get('camara_api')!r}.")
    return docs, adapter


def validate(db, line: str, workspace: dict, actor: str, session: str, now: datetime) -> dict:
    docs, adapter = studio_line(db, line)
    if any(p["status"] not in ("draft", "validated") for p in docs):
        raise DeskError(409, "Only a draft or validated line is validated; from sandbox on it is released.")
    results = checks(db, docs, adapter, workspace, now)
    passed = all(c["passed"] for c in results if c["blocking"])
    for p in docs:
        before = p["status"]
        release = {**p["release"], "checks": results}
        status = "validated" if passed else before
        if passed:
            release["validated_at"] = now
        db["products"].replace_one({"product_id": p["product_id"]}, checked("products", {**p, "status": status, "release": release}))
        failed = [c["check"] for c in results if c["blocking"] and not c["passed"]]
        event(db, p, "validated" if passed else "validation_failed", actor, session, now, step="release",
              **({"frm": before, "to": "validated"} if passed and before != "validated" else {}),
              detail={"failed": failed, "warnings": [c["check"] for c in results if not c["blocking"] and not c["passed"]]})
    return {"ok": True, "line": line, "passed": passed, "checks": results}


def promote(db, line: str, to: str, actor: str, session: str, now: datetime) -> dict:
    docs, _ = studio_line(db, line)
    frm = next((k for k, v in PROMOTIONS.items() if v == to), None)
    if frm is None:
        raise DeskError(422, f"There is no promotion to {to!r}: validated → sandbox → certified → live.")
    if any(p["status"] != frm for p in docs):
        raise DeskError(409, f"Promote to {to} needs every tier {frm}; they are {', '.join(sorted({p['status'] for p in docs}))}.")
    if frm == "validated" and not all(all(c["passed"] for c in p["release"].get("checks", []) if c["blocking"]) for p in docs):
        raise DeskError(409, "Validate again: a blocking check failed.")
    if to == "certified":
        missing = [p["name"] for p in docs if not any(a.get("kind") == "gsma_certification" for a in p["release"].get("approvals", []))]
        if missing:
            raise DeskError(409, f"Record the GSMA certification first ({', '.join(missing)}).", step="release")
    for p in docs:
        db["products"].replace_one({"product_id": p["product_id"]},
                                   checked("products", {**p, "status": to, "release": {**p["release"], "promoted_at": now}}))
        event(db, p, "promoted", actor, session, now, frm=frm, to=to, step="release")
    return {"ok": True, "line": line, "from": frm, "to": to}


def certify(db, line: str, body: dict, actor: str, session: str, now: datetime) -> dict:
    """Record the GSMA certification (Open Gateway API certification) the operator holds for the line: a reference and
    a date, kept on each tier's release and as an event. What certified means is the operator's evidence; the gateway
    records it, it doesn't issue it."""
    docs, _ = studio_line(db, line)
    reference = " ".join(str(body.get("reference") or "").split())
    if not reference:
        raise DeskError(422, "A certification reference, as GSMA issued it.", field="reference", step="release")
    try:
        when = date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        raise DeskError(422, "The certification date, as YYYY-MM-DD.", field="date", step="release") from None
    if when > now.date():
        raise DeskError(422, "A certification date can't be in the future.", field="date", step="release")
    if any(p["status"] != "sandbox" for p in docs):
        raise DeskError(409, "A certification is recorded while the product line is in sandbox, before it is promoted to certified.")
    for p in docs:
        approval = {"kind": "gsma_certification", "reference": reference, "date": when.isoformat(), "recorded_by": actor, "recorded_at": now}
        release = {**p["release"], "approvals": [*(a for a in p["release"].get("approvals", []) if a.get("kind") != "gsma_certification"), approval]}
        db["products"].replace_one({"product_id": p["product_id"]}, checked("products", {**p, "release": release}))
        event(db, p, "certification_recorded", actor, session, now, step="release", detail={"reference": reference, "date": when.isoformat()})
    return {"ok": True, "line": line, "reference": reference, "date": when.isoformat()}
