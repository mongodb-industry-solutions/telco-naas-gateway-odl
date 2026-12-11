"""Who is calling: every caller is a named principal with a short-lived credential.

The gateway is its own OAuth authorization server (client-credentials grant, RFC 6749 §4.4) and the resource server
for every product, through REST and MCP alike.

- **The token endpoint**, `POST /oauth/token` (form or JSON): `grant_type=client_credentials`, the client's id and
  secret (HTTP Basic or in the body), and:
  - `application` (a presenter or harness principal names the application it acts for, from its `acts_for`);
  - `environment` (one of the principal's environments; required unless it has only one);
  - `scope` (exactly one `dpv:` purpose, CAMARA's profile; the principal's own if it has only one).

  The answer is an ES256 JWT (RFC 9068's profile) valid for TOKEN_TTL_S, carrying `iss`, `aud`, `sub`,
  `application`, `environment`, `purpose`, `jti`, `iat`, `exp`, and, for a principal acting for an application,
  RFC 8693's `act` (the actor, with `sub` the application). Every issue and every refusal is a credential event.
- **Metadata:** `/.well-known/oauth-authorization-server` (RFC 8414), `/.well-known/jwks.json` (the public key, by
  `kid`: anyone can verify a gateway token without holding a secret) and `/.well-known/oauth-protected-resource`
  (RFC 9728, which MCP requires).
- **On every call:** the bearer token is checked (signature, `kid`, `iss`, `aud`, `exp`, with LEEWAY_S of clock
  tolerance), then the principal and the application are read in one query. An absent, invalid or expired token, or a
  principal or application that isn't there, is the gateway's unreceipted 401: there is nobody to attribute it to.
- **The screen, receipted** (`screen`), in a fixed order:
  1. the environment: the call's (X-Environment, standing for which environment's endpoint was called) must be the
     token's, and the token's must still be one the principal may use: else DENY [ENVIRONMENT];
  2. the purpose: the token's must be the product's: else DENY [PURPOSE].

  Suspension comes before both: a suspended principal's every call is DENY [SUSPENDED], tokens
  already issued included. After the application's grant: the principal's allow-list (`in_scope`, DENY
  [PRINCIPAL_SCOPE]: it only narrows), then the principal's rate limit (DENY [RATE_LIMIT], 429), then the grant's
  quota.
- **The receipt** names the principal (the actor, when acting for an application), the caller category from the
  principal's type (never self-declared), the token's `jti`, the interface, the caller's trace id, and
  `traffic: fleet` for the scripted agent fleet.

Secrets: the gateway keeps a scrypt hash per client (`credentials`); the secret lives only with the caller
(`.demo/agents.json` in the demo, from `scripts/agents.py provision`). The signing key is `.demo/gateway-keys.json`
(AGW_GATEWAY_KEYS overrides the path), a secret store in a deployment. Rotating a client's secret stops new tokens;
issued ones live out their TOKEN_TTL_S, so a compromise is answered by suspending first (immediate), then rotating.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

TOKEN_TTL_S = 600
LEEWAY_S = 60
ALG = "ES256"
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
ENVIRONMENTS = ("sandbox", "preproduction", "production")
CALLER = {"agent": "agent", "presenter": "console", "harness": "harness", "service": "client"}
ACTOR = "the gateway's token endpoint"


def issuer() -> str:
    """The gateway's identifier: its tokens' `iss`, and their `aud` (the resource is the gateway)."""
    return os.environ.get("ANSWER_PUBLIC_URL", "http://127.0.0.1:8700").rstrip("/")


# -- secrets ----------------------------------------------------------------------------------------------------------

def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def hash_secret(secret: str) -> dict:
    salt = os.urandom(16)
    digest = hashlib.scrypt(secret.encode(), salt=salt, **SCRYPT, dklen=32)
    return {"alg": "scrypt", **SCRYPT, "salt": _b64(salt), "hash": _b64(digest)}


def verify_secret(secret: str, h: dict) -> bool:
    try:
        digest = hashlib.scrypt(secret.encode(), salt=base64.b64decode(h["salt"]), n=h["n"], r=h["r"], p=h["p"], dklen=32)
    except (KeyError, ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, base64.b64decode(h["hash"]))


@lru_cache(maxsize=1)
def dummy_hash() -> dict:
    """A fixed hash of a throwaway secret: an unknown client id is verified against it, so it costs the scrypt a known one
    does and the endpoint doesn't say by timing which ids exist (S13)."""
    return hash_secret("a secret nobody holds: " + uuid.uuid4().hex)


def new_secret() -> str:
    return secrets.token_urlsafe(32)


# -- the signing key --------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def demo_dir() -> Path:
    """.demo through the git common directory, so the demo's worktree shares it; asked of git once per process."""
    from ingest import demo_lock

    return demo_lock.demo_dir()


def keys_path() -> Path:
    if os.environ.get("AGW_GATEWAY_KEYS"):
        return Path(os.environ["AGW_GATEWAY_KEYS"])
    return demo_dir() / "gateway-keys.json"


def generate_keys() -> dict:
    """A P-256 key pair for ES256, with its key id: the private half as PEM, the public half as a JWK."""
    private = ec.generate_private_key(ec.SECP256R1())
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    kid = f"agw-{uuid.uuid4().hex[:12]}"
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    return {"kid": kid, "alg": ALG, "private_pem": pem.decode(), "public_jwk": {**jwk, "kid": kid, "alg": ALG, "use": "sig"}}


@dataclass(frozen=True)
class KeyRing:
    kid: str
    private_pem: str
    public_jwk: dict

    @property
    def public_key(self):
        return jwt.algorithms.ECAlgorithm.from_jwk(json.dumps(self.public_jwk))

    def jwks(self) -> dict:
        return {"keys": [self.public_jwk]}


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> KeyRing:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return KeyRing(doc["kid"], doc["private_pem"], doc["public_jwk"])


def keyring() -> KeyRing:
    path = keys_path()
    if not path.exists():
        raise FileNotFoundError(f"no gateway signing key at {path}: run make agents-env")
    return _load(str(path), path.stat().st_mtime)


# -- issuing -------------------------------------------------------------------------------------------------------------

class TokenError(Exception):
    """An OAuth error (RFC 6749 §5.2): the token endpoint's refusal, recorded as a credential event."""

    def __init__(self, error: str, description: str, status: int = 400):
        super().__init__(description)
        self.error, self.description, self.status = error, description, status

    def body(self) -> dict:
        return {"error": self.error, "error_description": self.description}


@lru_cache(maxsize=1)
def _event_schema():
    from jsonschema import Draft7Validator

    from sim.kafka import REPO_ROOT

    return Draft7Validator(json.loads((REPO_ROOT / "schemas" / "credential_events.schema.json").read_text(encoding="utf-8")),
                           format_checker=Draft7Validator.FORMAT_CHECKER)


def event(db, kind: str, principal_id: str, now: datetime, actor: str = ACTOR, **fields) -> dict:
    """One credential event, validated: inserted once, never updated or deleted."""
    from bson import json_util

    doc = {"event_id": f"cev-{uuid.uuid4().hex[:20]}", "kind": kind, "principal_id": principal_id, "at": now, "actor": actor,
           **{k: v for k, v in fields.items() if v is not None}}
    stored = json.loads(json_util.dumps(doc, json_options=json_util.RELAXED_JSON_OPTIONS))
    errors = list(_event_schema().iter_errors(stored))
    if errors:
        raise RuntimeError(f"credential event would not validate: {errors[0].message}")
    db["credential_events"].insert_one(doc)
    return doc


def issue(db, client_id: str, client_secret: str, now: datetime, application: str | None = None,
          environment: str | None = None, scope: str | None = None, ring: KeyRing | None = None) -> dict:
    """The client-credentials grant: a token for one application, one environment and one purpose, or a TokenError.
    Every outcome is a credential event."""
    def refuse(error: str, why: str, status: int = 400):
        event(db, "token_refused", client_id or "(no client id)", now, application_id=application, environment=environment,
              reason=f"{error}: {why}")
        raise TokenError(error, why, status)

    cred = db["credentials"].find_one({"client_id": client_id, "status": "active"}, {"_id": 0}) if client_id else None
    via_previous = False
    if cred is None:
        verify_secret(client_secret or "", dummy_hash())  # S13: an unknown id costs the same scrypt
    if cred is not None and not verify_secret(client_secret or "", cred["secret_hash"]):
        prev = cred.get("previous") or {}  # a routine rotation's grace window
        until = prev.get("valid_until")
        if until is not None and until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        via_previous = bool(prev) and until is not None and now < until and verify_secret(client_secret or "", prev["secret_hash"])
        if not via_previous:
            cred = None
    if cred is None:
        refuse("invalid_client", "The client id or secret is wrong.", 401)
    principal = db["buyers"].find_one({"buyer_id": cred["principal_id"], "kind": "principal"}, {"_id": 0})
    if principal is None:
        refuse("invalid_client", "The credential names no principal.", 401)
    if principal.get("status") != "active":
        refuse("unauthorized_client", f"{principal['buyer_id']} is {principal.get('status')}: no token is issued.")
    acts_for = principal.get("acts_for")
    if acts_for:
        if not application:
            refuse("invalid_request", "Name the application this principal acts for.")
        if application not in acts_for:
            refuse("invalid_target", f"{principal['buyer_id']} may not act for {application}.")
    else:
        if application and application != principal.get("application_id"):
            refuse("invalid_target", f"{principal['buyer_id']} belongs to {principal.get('application_id')}, not {application}.")
        application = principal.get("application_id")
    app = db["buyers"].find_one({"buyer_id": application, "kind": "application"}, {"_id": 0})
    if app is None or app.get("status") != "active":
        refuse("invalid_target", f"{application} is not an active application.")
    allowed_envs = principal.get("environments") or []
    if environment is None and len(allowed_envs) == 1:
        environment = allowed_envs[0]
    if environment not in ENVIRONMENTS:
        refuse("invalid_request", "Name one environment: sandbox, preproduction or production.")
    if environment not in allowed_envs:
        refuse("invalid_target", f"{principal['buyer_id']} may not be issued a token for {environment}.")
    purposes = [p for p in (scope or "").split() if p.startswith("dpv:")]
    if not purposes and len(principal.get("purposes") or []) == 1:
        purposes = list(principal["purposes"])
    if len(purposes) != 1:
        refuse("invalid_scope", "A token carries exactly one dpv: purpose (CAMARA's profile).")
    purpose = purposes[0]
    if purpose not in (principal.get("purposes") or []):
        refuse("invalid_scope", f"{principal['buyer_id']} may not be issued a token for {purpose}.")

    token, jti, exp = sign(principal["buyer_id"], application, environment, purpose, now, acting=bool(acts_for), ring=ring)
    event(db, "token_issued", principal["buyer_id"], now, application_id=application, environment=environment,
          purpose=purpose, token_id=jti, expires_at=exp, detail={"with": "previous"} if via_previous else None)
    return {"access_token": token, "token_type": "Bearer", "expires_in": TOKEN_TTL_S, "scope": purpose,
            "application": application, "environment": environment}


def sign(principal_id: str, application: str, environment: str, purpose: str, now: datetime, acting: bool = False,
         ring: KeyRing | None = None) -> tuple[str, str, datetime]:
    """(token, jti, expiry): the signed access token. A principal acting for an application (RFC 8693) is the `act`,
    with the application the subject; otherwise the principal is the subject."""
    ring = ring or keyring()
    jti = f"tok-{uuid.uuid4().hex[:20]}"
    exp = now + timedelta(seconds=TOKEN_TTL_S)
    claims = {"iss": issuer(), "aud": issuer(), "iat": int(now.timestamp()), "exp": int(exp.timestamp()), "jti": jti,
              "client_id": principal_id, "application": application, "environment": environment, "purpose": purpose,
              "scope": purpose}
    claims.update({"sub": application, "act": {"sub": principal_id}} if acting else {"sub": principal_id})
    return jwt.encode(claims, ring.private_pem, algorithm=ALG, headers={"kid": ring.kid}), jti, exp


# -- checking ---------------------------------------------------------------------------------------------------------

class Unauthenticated(Exception):
    """No principal to attribute the call to: the gateway's unreceipted 401."""


def verify(token: str, now: datetime, ring: KeyRing | None = None) -> dict:
    """The token's claims, checked: its key, signature, issuer and audience, and its lifetime against the service's own
    clock (the one its receipts are stamped with), with LEEWAY_S of tolerance either side."""
    ring = ring or keyring()
    try:
        if jwt.get_unverified_header(token).get("kid") != ring.kid:
            raise Unauthenticated("unknown signing key")
        claims = jwt.decode(token, ring.public_key, algorithms=[ALG], audience=issuer(), issuer=issuer(),
                            options={"require": ["exp", "iat", "jti", "sub", "iss", "aud"], "verify_exp": False,
                                     "verify_iat": False})
    except jwt.PyJWTError as e:
        raise Unauthenticated(type(e).__name__) from None
    t = now.timestamp()
    if not (claims["iat"] - LEEWAY_S <= t < claims["exp"] + LEEWAY_S):
        raise Unauthenticated("expired or not yet valid")
    return claims


@dataclass
class Caller:
    """The authenticated caller of one request."""
    claims: dict
    principal: dict
    application: dict
    environment: str  # the token's

    @property
    def principal_id(self) -> str:
        return self.principal["buyer_id"]

    @property
    def application_id(self) -> str:
        return self.application["buyer_id"]

    @property
    def purpose(self) -> str:
        return self.claims.get("purpose")

    @property
    def category(self) -> str:
        return CALLER.get(self.principal.get("principal_type"), "client")

    @property
    def fleet(self) -> bool:
        return bool(self.principal.get("fleet") or self.application.get("fleet"))


def bearer(headers: dict) -> str | None:
    value = headers.get("authorization") or ""
    scheme, _, token = value.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def identify(db, headers: dict, now: datetime, ring: KeyRing | None = None) -> Caller:
    """The caller from its bearer token, the principal and application in one query; Unauthenticated otherwise."""
    token = bearer(headers)
    if token is None:
        raise Unauthenticated("no bearer token")
    try:
        claims = verify(token, now, ring)
    except FileNotFoundError as e:
        raise Unauthenticated(str(e)) from None
    principal_id = (claims.get("act") or {}).get("sub") or claims["sub"]
    app_id = claims.get("application")
    found = {b["buyer_id"]: b for b in db["buyers"].find({"buyer_id": {"$in": [principal_id, app_id]}}, {"_id": 0})}
    principal, application = found.get(principal_id), found.get(app_id)
    if principal is None or principal.get("kind") != "principal" or application is None or application.get("kind") != "application" \
            or application.get("status") != "active" or claims.get("environment") not in ENVIRONMENTS:
        raise Unauthenticated("the token names no principal or application here")
    return Caller(claims, principal, application, claims["environment"])


def requested_environment(caller: Caller, headers: dict) -> str:
    """The environment the call was made to: X-Environment stands for which environment's endpoint was called
    (operators serve each from its own host); without it, the token's."""
    return headers.get("x-environment") or caller.environment


def screen(caller: Caller, product: dict, headers: dict) -> str | None:
    """The receipted refusal reason, in the screen's order (suspended, environment, purpose), or None."""
    if caller.principal.get("status") != "active":  # the kill switch: on the next call, whatever tokens it holds
        return "SUSPENDED"
    if requested_environment(caller, headers) != caller.environment or caller.environment not in (caller.principal.get("environments") or []):
        return "ENVIRONMENT"
    if caller.purpose != product.get("purpose"):
        return "PURPOSE"
    return None


def in_scope(caller: Caller, product: dict) -> bool:
    """The principal's allow-list: a product_id or its product_line. No list: no narrowing."""
    allowed = caller.principal.get("allowed_products")
    return allowed is None or product.get("product_id") in allowed or product.get("product_line") in allowed


def trace_id(headers: dict) -> str | None:
    """The caller's own trace id: W3C traceparent's trace-id, else X-Trace-ID, else the CAMARA x-correlator."""
    tp = headers.get("traceparent") or ""
    parts = tp.split("-")
    if len(parts) == 4 and len(parts[1]) == 32:
        return parts[1]
    return headers.get("x-trace-id") or headers.get("x-correlator")


def receipt_fields(caller: Caller, headers: dict, interface: str = "rest", tool: str | None = None) -> dict:
    """Who, how and with which token: what every receipt of an authenticated call carries."""
    out = {"principal_id": caller.principal_id, "caller": caller.category, "token_id": caller.claims.get("jti"),
           "interface": interface}
    if tool:
        out["tool"] = tool
    if (tid := trace_id(headers)) is not None:
        out["trace_id"] = tid[:128]
    if caller.fleet:
        out["traffic"] = "fleet"
    return out


# -- metadata -------------------------------------------------------------------------------------------------------------

def server_metadata() -> dict:
    base = issuer()
    return {"issuer": base, "token_endpoint": f"{base}/oauth/token", "jwks_uri": f"{base}/.well-known/jwks.json",
            "grant_types_supported": ["client_credentials"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
            "response_types_supported": ["token"], "scopes_supported": ["dpv:FraudPreventionAndDetection", "dpv:ServiceProvision"]}


def resource_metadata() -> dict:
    base = issuer()
    return {"resource": base, "authorization_servers": [base], "bearer_methods_supported": ["header"],
            "scopes_supported": ["dpv:FraudPreventionAndDetection", "dpv:ServiceProvision"],
            "resource_signing_alg_values_supported": [ALG]}


def challenge() -> dict:
    """RFC 9728 §5.1: a 401 says where the resource's metadata is."""
    return {"WWW-Authenticate": f'Bearer resource_metadata="{issuer()}/.well-known/oauth-protected-resource"'}
