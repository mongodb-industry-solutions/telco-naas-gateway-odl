"""One adapter per API: what the gateway knows about each API a product can be composed on.

A CAMARA definition says what an operation means; it doesn't execute it. "A device change within maxAge" or "the
current forwarding state" is written once per API, as an adapter, and every product on that API is then a catalog
entry. The boundary message is three-tiered: a product on a declared API is minutes; a new API is one contract
import plus one adapter, once; new data is one source simulation plus one pipeline extension, once.

Each adapter declares the contract it reads, the registry fields its standard response is built from (locked on a
standard tier), the extension fields a premium tier may add (read by the desk and the Studio, never
hard-coded there), the derivations that make a derive-only field sellable, and its operations. It also
executes: `project` builds the answer from the record (services/answer/adapters/swaps.py, roaming_status.py,
call_forwarding.py, operator_defined.py), and
the answer service dispatches every call through it on one generic route, /p/{product_id}/{base}/{operation}.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Candidate:
    """An extension field a premium tier may declare. `field_id` names the registry field it carries; None marks an
    operator field computed at the answer (receiptRef, dataStatus, watermarkAgeMs), which reads no subscriber fact, or `swapped`
    (computed from the SIM changes: it leaves with `sim_changes.ts`)."""
    name: str
    field_id: str | None = None
    note: str = ""


@dataclass(frozen=True)
class Derivation:
    """A declared derivation: the only way a derive-only field leaves (a derive-only field is sold only
    through a declared derivation). It reads `field_id` and returns `produces`, never the field itself."""
    derivation_id: str
    field_id: str
    produces: tuple[str, ...]
    description: str


@dataclass(frozen=True)
class Operation:
    """One operation the adapter answers: its path under the API's base, the spec's request and response schemas, and
    what it asks in plain words (the console's Product call)."""
    path: str                 # e.g. check, retrieve-date
    request_schema: str       # components/schemas name in the spec
    response_schema: str
    asks: str


@dataclass(frozen=True)
class Adapter:
    api: str | None                       # products.camara_api; None: operator-defined
    name: str
    family: str                           # products.family by default
    description: str
    contract: tuple[str, str, str] | None  # (directory under contracts/<contract_root>, pin, definition file)
    standard_fields: tuple[str, ...]      # registry fields the CAMARA response is built from: locked on a standard tier
    extension_candidates: tuple[Candidate, ...]
    derivations: tuple[Derivation, ...] = ()
    purpose: str = "dpv:FraudPreventionAndDetection"
    served: bool = False                  # the answer service executes it
    families: tuple[str, ...] = field(default=())  # the families its answer reads (operator-defined: its fields')
    base: str | None = None               # the path under {apiRoot}, as the spec's `servers` says (checked by a test)
    operations: tuple[Operation, ...] = ()
    strict_body: bool = False             # unknown body properties refused (400 INVALID_ARGUMENT), as its test definitions require
    noun: str = "change"                  # what a family entry is, for the receipt's coverage ("no SIM change on record")
    identifier: str = "phoneNumber"       # where the request names the line: phoneNumber, or a CAMARA device object
    requires_fact: bool = False           # a line with no fact in its family is SERVICE_NOT_APPLICABLE (422)
    response_omits: tuple[str, ...] = ()  # optional response properties the gateway never sends (the device echo)
    empty_body_invalid: bool = False      # no body or {} is 400 INVALID_ARGUMENT, as its test definitions require
    answers_from_absence: bool = False    # no fact is a defined answer (forwarding: inactive), noted on the receipt
    # Codes the gateway may return that the API's definition doesn't declare for its operations: declared by every
    # product on the API (products.extension_errors, written by the desk), never silently added
    declared_errors: tuple[tuple[int, str, str], ...] = ()
    contract_root: str = "camara"         # contracts/camara (imported) or contracts/gateway (authored here)
    request_time: bool = False            # the answer is a governed call to the system of record, at the answer
    composable: bool = True               # offered to compose a new line in the Studio

    def to_dict(self) -> dict:
        d = asdict(self)
        d["contract"] = ({"directory": self.contract[0], "pin": self.contract[1], "file": self.contract[2]}
                         if self.contract else None)
        return d


# Operator fields every premium tier may add: computed at the answer from readiness and the receipt, so
# they describe the gateway's evidence, never the subscriber. watermarkAgeMs travels with dataStatus (only when STALE).
OPERATOR_FIELDS = (
    Candidate("receiptRef", note="the receipt that records this answer"),
    Candidate("dataStatus", note="CURRENT, or STALE beyond the freshness objective"),
    Candidate("watermarkAgeMs", note="only when dataStatus is STALE: how far behind the facts are"),
)
COMPANIONS = {"dataStatus": ("watermarkAgeMs",)}  # declaring dataStatus declares watermarkAgeMs with it


SIM_SWAP = Adapter(
    api="sim-swap", name="SIM Swap", family="identity-fraud",
    description="Was the SIM swapped within maxAge hours, and when was it last swapped (CAMARA SIM Swap).",
    contract=("sim-swap", "r3.3", "sim-swap.yaml"),
    standard_fields=("sim_changes.ts",),
    extension_candidates=(Candidate("swapped", None, "whether the SIM was swapped (on a push, the event says so; on retrieve-date, within the 240-hour default)"),
                          Candidate("latestSimChange", "sim_changes.ts", "when the SIM was last swapped (the newest SIM change on record, whatever maxAge)"),
                          Candidate("channel", "sim_changes.channel", "the sales channel of the latest swap"),
                          Candidate("asOf", "as_of.sim_changes", "the source time of the newest SIM change"),
                          # the premium identity signal (plan sim-swap-premium-identity-signals): read from the same record
                          Candidate("latestDeviceChange", "device_changes.ts", "when the device last changed (the newest device change on record, whatever maxAge)"),
                          Candidate("roaming", "roaming.roaming", "whether the line is roaming now (the flag only: never the visited network or country)"),
                          Candidate("roamingAsOf", "as_of.roaming", "the source time of the newest roaming report"),
                          *OPERATOR_FIELDS),
    served=True, families=("sim_changes",), base="/sim-swap/v2",
    operations=(Operation("check", "CreateCheckSimSwap", "CheckSimSwapInfo", "Was the SIM swapped within maxAge hours?"),
                Operation("retrieve-date", "CreateSimSwapDate", "SimSwapInfo", "When was the SIM last swapped?")),
    noun="SIM change",
)

DEVICE_SWAP = Adapter(
    api="device-swap", name="Device Swap", family="device",
    description="Was the device changed within maxAge hours, and when was it last changed (CAMARA Device Swap).",
    contract=("device-swap", "r4.3", "device-swap.yaml"),
    standard_fields=("device_changes.ts",),
    # device_changes.association_type is restricted in the registry, so Device Swap adds only the as-of and the
    # operator fields.
    extension_candidates=(Candidate("asOf", "as_of.device_changes", "the source time of the newest device change"),
                          *OPERATOR_FIELDS),
    served=True, families=("device_changes",), base="/device-swap/v1",
    operations=(Operation("check", "CreateCheckDeviceSwap", "CheckDeviceSwapInfo", "Was the device changed within maxAge hours?"),
                Operation("retrieve-date", "CreateDeviceSwapDate", "DeviceSwapInfo", "When was the device last changed?")),
    # r4.3's test definitions require unknown body properties to be refused (check 400.4, retrieve-date 400.1),
    # though the schema doesn't say additionalProperties: false; SIM Swap r3.3 has no such scenario.
    strict_body=True, noun="device change",
    # r4.3 declares no 429 for check or retrieve-date; a quota refusal is Commonalities' QUOTA_EXCEEDED, declared by the product
    declared_errors=((429, "QUOTA_EXCEEDED", "Out of resource quota: the grant's window is used up. Commonalities' code; "
                                            "Device Swap r4.3 declares no 429, so each Device Swap product declares it."),
                     (429, "TOO_MANY_REQUESTS", "Rate limit reached: the calling principal's own limit. "
                                                "Commonalities' code, declared by the product for the same reason.")),
)

ROAMING_STATUS = Adapter(
    api="device-roaming-status", name="Device Roaming Status", family="device",
    description="Is the line roaming, and in which country (CAMARA Device Roaming Status).",
    contract=("device-roaming-status", "r1.2", "device-roaming-status.yaml"),
    # lastStatusTime is the report's as-of; the country is derived from the visited PLMN, which never leaves raw
    standard_fields=("roaming.roaming", "roaming.plmn", "as_of.roaming"),
    extension_candidates=OPERATOR_FIELDS,
    derivations=(Derivation("country_from_mcc", "roaming.plmn", ("countryCode", "countryName"),
                            "The visited network's Mobile Country Code, and the ISO 3166 countries it is assigned to "
                            "(a static ITU-T E.212 table): only when roaming. The PLMN itself never leaves."),),
    served=True, families=("roaming",), base="/device-roaming-status/v1",
    operations=(Operation("retrieve", "RoamingStatusRequest", "RoamingStatusResponse", "Is the line roaming, and where?"),),
    noun="roaming report", identifier="device", requires_fact=True,
    response_omits=("device",),  # the echo is optional: the request's identifiers stay at the edge, off the receipt
)

CALL_FORWARDING = Adapter(
    api="call-forwarding-signal", name="Call Forwarding Signal", family="identity-fraud",
    description="Is call forwarding active on the line, and which types (CAMARA Call Forwarding Signal).",
    contract=("call-forwarding-signal", "r3.3", "call-forwarding-signal.yaml"),
    standard_fields=("call_forwarding.unconditional", "call_forwarding.types"),
    # an extension rides on /unconditional-call-forwardings' object; /call-forwardings answers an array, which carries none
    extension_candidates=(Candidate("asOf", "as_of.call_forwarding", "the source time of the newest forwarding order"),
                          *OPERATOR_FIELDS),
    served=True, families=("call_forwarding",), base="/call-forwarding-signal/v0.4",
    operations=(Operation("unconditional-call-forwardings", "CreateCallForwardingSignal", "UnconditionalCallForwardingSignal",
                          "Is unconditional call forwarding active?"),
                Operation("call-forwardings", "CreateCallForwardingSignal", "CallForwardingSignal",
                          "Which call forwarding types are active?")),
    noun="forwarding order", empty_body_invalid=True, answers_from_absence=True,
)

OPERATOR_DEFINED = Adapter(
    api=None, name="Operator-defined fact set", family="identity-fraud",
    description="Exactly the registry fields you select, each in a form its registry entry allows, through one generic "
                "endpoint. Labelled honestly: not a CAMARA API.",
    contract=None, standard_fields=(), extension_candidates=OPERATOR_FIELDS,
    served=True, base="/facts/v0",  # services/answer/adapters/operator_defined.py: API_BASE
    operations=(Operation("retrieve", "FactsRequest", "Facts", "What are this line's selected facts?"),),
    strict_body=True, noun="fact",
)

FIBER_AVAILABILITY = Adapter(
    api="fiber-availability", name="Fiber availability", family="fixed-access",
    description="Is there fiber near this location, with a free port: asked of an external fiber-availability service at the answer, "
                "governed and receipted by the gateway, which stores none of the inventory. Proximity and "
                "simulated occupancy only: not a service-activation promise, not an installation date.",
    contract=("fiber-availability", "v0", "fiber-availability.yaml"), contract_root="gateway",
    standard_fields=("LV:ftth.status", "LV:ftth.nearest_terminal", "LV:ftth.alternative_terminal", "LV:ftth.available_ports",
                     "LV:ftth.inventory_version", "LV:ftth.as_of"),
    extension_candidates=(), purpose="dpv:ServiceProvision",
    served=True, families=("ftth_occupancy",), base="/fiber-availability/v0",
    operations=(Operation("check", "FiberAvailabilityRequest", "FiberAvailability", "Is there fiber near this location, with a free port?"),),
    strict_body=True, noun="terminal", identifier="location", request_time=True, composable=False,
)

ADAPTERS: dict[str | None, Adapter] = {a.api: a for a in (SIM_SWAP, DEVICE_SWAP, ROAMING_STATUS, CALL_FORWARDING, OPERATOR_DEFINED,
                                                          FIBER_AVAILABILITY)}


def api_of(product: dict) -> str | None:
    """The API a product is answered on: its operator API (an authored, operator-defined contract), else its
    CAMARA API; None for an operator-defined product whose contract is generated from its fields."""
    return product.get("operator_api") or product.get("camara_api")


def generated_contract(product: dict) -> bool:
    """An operator-defined product whose contract is generated from its fields."""
    return api_of(product) is None


def adapter_for(product_or_api) -> Adapter | None:
    """The adapter for a product (its operator or CAMARA API) or an API name; None for an API no adapter declares."""
    api = api_of(product_or_api) if isinstance(product_or_api, dict) else product_or_api
    return ADAPTERS.get(api)


def request_body(adapter: Adapter, number: str) -> dict:
    """The smallest valid request naming a line: {phoneNumber}, or a device object holding it."""
    return {"device": {"phoneNumber": number}} if adapter.identifier == "device" else {"phoneNumber": number}


def companions(names) -> list[str]:
    """The extension names to declare for a selection: dataStatus brings watermarkAgeMs."""
    out = []
    for n in names:
        for x in (n, *COMPANIONS.get(n, ())):
            if x not in out:
                out.append(x)
    return out
