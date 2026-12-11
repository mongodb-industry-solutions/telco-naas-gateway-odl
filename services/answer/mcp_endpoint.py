"""The MCP endpoint: the same governed answers, as MCP tools, at /mcp on the answer service.

An agent's door, not a second path. MCP is only an encoding of the deterministic call (no model here):
- **One resource server, one identity.** The bearer token is checked by `auth.identify` before the MCP SDK sees the
  request (no token, or a bad one: 401 with the RFC 9728 challenge, unreceipted, as for REST). No token is passed
  through to anything: the tool runs `AnswerService.answer` in this process, as the caller (MCP's no-passthrough rule).
- **`tools/list` is the caller's own catalog:** one tool per operation of every pull product it could call now, in
  the token's environment, with the token's purpose, published to its application, inside its allow-list, under a
  grant (explicit or implicit). A product line composed in the Studio and promoted appears in the next list.
  A suspended caller lists nothing.
- **`tools/call` is re-checked in full:** the same screen, grant, allow-list, rate limit and quota as REST, one
  receipt with `interface: mcp` and the tool's name. A refusal is a tool result with `isError` and the CAMARA error
  body; the reason is on the receipt only, as on the wire. A name that is no product's operation is a protocol
  error, unreceipted (REST's 404).
- **Transport:** streamable HTTP, stateless, JSON responses (the official SDK, `mcp` 2.3.0: protocol 2026-07-28, and
  the 2025-11-25 handshake for older clients). Host and Origin are checked against the gateway's own (DNS rebinding).

Tool names are `{product_id}__{operation}` (letters, digits, `-` and `_`: what model APIs accept).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlparse

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from services.answer import auth, contract, sessions, site_orders
from services.answer.timing import collect
from services.answer.adapters import adapter_for
from services.governance import entitlement as entitlements

SEP = "__"
INSTRUCTIONS = ("The operator's network gateway. Each tool is one operation of a product your application may call now: "
                "every call is governed at that moment (your token, its purpose and environment, your grant, your "
                "allow-list, the subscriber's legal basis, quotas) and leaves a receipt, named in the result's _meta.")


def tool_name(product_id: str, operation: str) -> str:
    return f"{product_id}{SEP}{operation}"


def parse(name: str) -> tuple[str, str] | None:
    product_id, sep, operation = name.rpartition(SEP)
    return (product_id, operation) if sep and product_id and operation else None


def catalog(service, caller: auth.Caller, headers: dict, now: datetime) -> list[types.Tool]:
    """The caller's tools: what it could call now (a refusal later is still possible: the subscriber, the quota)."""
    if caller.principal.get("status") != "active":
        return []
    environment = auth.requested_environment(caller, headers)
    if environment != caller.environment:
        return []
    tools = []
    for product in service.db["products"].find({"purpose": caller.purpose, "delivery": {"$ne": "push"}}, {"_id": 0}):
        if site_orders.is_site_connectivity(product) or sessions.api_of(product):  # an action or request-time product: its own tools
            if (entitlements.published(product, caller.application_id) and auth.in_scope(caller, product)
                    and entitlements.entitle(service.db, product, caller.application_id, environment, now).grant is not None):
                tools += action_tools(product, environment)
            continue
        adapter = adapter_for(product)
        if adapter is None or not adapter.served or not contract.api_root(product):
            continue
        if not entitlements.published(product, caller.application_id) or not auth.in_scope(caller, product):
            continue
        if entitlements.entitle(service.db, product, caller.application_id, environment, now).grant is None:
            continue
        spec = contract.spec_for(product, service.registry(product))
        if spec is None:
            continue
        for op in adapter.operations:
            tools.append(types.Tool(
                name=tool_name(product["product_id"], op.path), title=f"{product.get('name')}: {op.asks}",
                description=f"{op.asks} {product.get('name')} ({product.get('tier', 'standard')} tier, {environment}). "
                            f"Governed and receipted at the gateway.",
                input_schema=contract.json_schema(spec.doc, spec.request_schema(op.path)),
                annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=False,
                                                  open_world_hint=False),
                meta={"product_id": product["product_id"], "product_line": product.get("product_line"),
                      "operation": op.path, "api_version": product.get("api_version")}))
    return sorted(tools, key=lambda t: t.name)


def operations_of(product: dict | None) -> tuple[tuple, callable] | None:
    """(operations, input-schema function) when the product is an action or request-time one with tools of its own."""
    if site_orders.is_site_connectivity(product):
        return site_orders.OPERATIONS, site_orders.input_schema
    api = sessions.api_of(product)
    return (sessions.OPERATIONS[api], lambda op: sessions.input_schema(api, op)) if api else None


def action_tools(product: dict, environment: str) -> list[types.Tool]:
    """An action or request-time product's operations as tools (site connectivity: order, list, read, cancel; QoD:
    create, read, delete, list a device's sessions; QoS Profiles: list, read). Each is governed and receipted exactly
    as over REST; one that changes the network's state isn't marked read-only."""
    ops, schema = operations_of(product)
    return [types.Tool(
        name=tool_name(product["product_id"], op["op"]), title=f"{product.get('name')}: {op['asks']}",
        description=f"{op['asks']} {product.get('name')} ({product.get('tier', 'action')}, {environment}). Governed and receipted at the gateway.",
        input_schema=schema(op),
        annotations=types.ToolAnnotations(read_only_hint=op["read_only"], destructive_hint=op["op"] in ("cancel-site-order", "delete-session"),
                                          idempotent_hint=op["read_only"], open_world_hint=False),
        meta={"product_id": product["product_id"], "product_line": product.get("product_line"), "operation": op["op"],
              "api_version": product.get("api_version")}) for op in ops]


def build(service, clock: Callable[[], datetime] | None = None) -> tuple[Server, StreamableHTTPSessionManager]:
    clock = clock or service.clock

    def caller_of(ctx) -> tuple[auth.Caller, dict]:
        state = ctx.request.state
        return state.caller, state.headers

    async def list_tools(ctx, params) -> types.ListToolsResult:
        caller, headers = caller_of(ctx)
        tools = await anyio.to_thread.run_sync(catalog, service, caller, headers, clock())
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        caller, headers = caller_of(ctx)
        parsed = parse(params.name)
        product = service.db["products"].find_one({"product_id": parsed[0]}, {"_id": 0}) if parsed else None
        adapter = adapter_for(product) if product else None
        has = operations_of(product)
        action = next((o["op"] for o in has[0] if o["op"] == parsed[1]), None) if has else None
        if action is None and (adapter is None or parsed[1] not in {o.path for o in adapter.operations}):
            raise MCPError(types.INVALID_PARAMS, f"Unknown tool: {params.name}")  # JSON-RPC -32602, as MCP specifies
        arguments = params.arguments or {}

        def answer():
            if action is None:
                return service.answer(parsed[0], f"{adapter.base.strip('/')}/{parsed[1]}", arguments, headers, interface="mcp", tool=params.name)
            orders, where = service.site_orders, dict(interface="mcp", tool=params.name)
            ref = arguments.get("siteOrderId") if isinstance(arguments.get("siteOrderId"), str) else ""
            sid = arguments.get("sessionId") if isinstance(arguments.get("sessionId"), str) else ""
            if action == "create-session":
                return service.sessions.create(parsed[0], arguments, headers, **where)
            if action in ("get-session", "delete-session"):
                return (service.sessions.get(parsed[0], sid, None, headers, **where) if action == "get-session"
                        else service.sessions.delete(parsed[0], sid, headers, **where))
            if action == "retrieve-sessions":
                return service.sessions.get(parsed[0], None, arguments, headers, **where)
            if action == "retrieve-qos-profiles":
                return service.qos_profiles.call(parsed[0], None, arguments, headers, **where)
            if action == "get-qos-profile":
                return service.qos_profiles.call(parsed[0], arguments.get("name") if isinstance(arguments.get("name"), str) else "", None, headers, **where)
            if action == "create-site-order":
                return orders.create(parsed[0], arguments, headers, **where)
            if action == "cancel-site-order":
                return orders.cancel(parsed[0], ref, headers, **where)
            return orders.get(parsed[0], ref if action == "get-site-order" else None, headers, **where)

        def call():  # its steps' times collected in the worker thread (services/answer/timing.py)
            with collect() as found:
                t0 = time.perf_counter()
                result = answer()
                return result, found, (time.perf_counter() - t0) * 1000

        (status, body, out), found, total = await anyio.to_thread.run_sync(call)
        meta = {"httpStatus": status, "receiptId": out.get("X-Receipt-Id"), "gatewayMs": round(total, 1),
                "timings": {k: round(v, 1) for k, v in found.items()}}
        ok = 200 <= status < 300
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(body))],
                                    structured_content=body if ok and isinstance(body, dict) else None,
                                    is_error=not ok, meta=meta)

    server = Server("network-gateway", version="0.5.5", title="Network Gateway", instructions=INSTRUCTIONS,
                    on_list_tools=list_tools, on_call_tool=call_tool)
    issuer = urlparse(auth.issuer())
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*", issuer.netloc]
    security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts,
                                         allowed_origins=[f"http://{h}" for h in hosts[:3]] + [f"{issuer.scheme}://{issuer.netloc}"])
    manager = StreamableHTTPSessionManager(app=server, stateless=True, json_response=True, security_settings=security)
    return server, manager


class Endpoint:
    """/mcp as an ASGI app: the bearer token checked here (one identity, REST's), then the SDK's transport."""

    def __init__(self, service, manager: StreamableHTTPSessionManager):
        self.service, self.manager = service, manager

    async def __call__(self, scope, receive, send) -> None:
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        try:
            caller = await anyio.to_thread.run_sync(lambda: auth.identify(self.service.db, headers, self.service.clock(), self.service.ring))
        except auth.Unauthenticated:
            await JSONResponse({"error": "invalid_token", "error_description": "A valid bearer token from the gateway's /oauth/token is required."},
                               status_code=401, headers=auth.challenge())(scope, receive, send)
            return
        scope.setdefault("state", {}).update(caller=caller, headers=headers)
        await self.manager.handle_request(scope, receive, send)
