"""Serve the MCP server over HTTP (Streamable HTTP, stateless) at /mcp.

Two ways:
- Inside the AID website (default on Render): app/api.py calls attach(app), so ONE free service serves
  the website, the API and /mcp. One service = one keep-awake ping, no second cold start, and it uses
  no extra free hours.
- On its own: `python -m mcp_server --http` (build_app() below), for any other host.

Protection on the public endpoint:
- DNS-rebinding protection: only known Host headers are accepted (localhost, Render's own host name
  from RENDER_EXTERNAL_HOSTNAME, and anything in AID_MCP_ALLOWED_HOSTS).
- Per-IP rate limit (AID_MCP_RATE_PER_MIN, default 60) using the real visitor IP (app/clientip.py),
  so a script can't dodge it with a fake X-Forwarded-For header.
- Request bodies over 256 KB are refused; every query is still read-only, capped and time-limited.
"""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager

from app.clientip import client_ip_from_scope

MCP_PATH = "/mcp"
MAX_BODY = 256 * 1024


def allowed_hosts() -> list[str]:
    hosts = [h.strip() for h in os.environ.get("AID_MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    render = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()  # set by Render automatically
    if render:
        hosts.append(render)
    return list(dict.fromkeys(hosts))


def mcp_asgi(stateless: bool = True, usage=None):
    """The MCP Starlette app (route /mcp) with transport security. Its lifespan must run (see attach)."""
    from mcp.server.transport_security import TransportSecuritySettings

    from mcp_server import telemetry
    from mcp_server.server import mcp

    telemetry.enable_saving(usage)
    telemetry.init_sentry()
    hosts = allowed_hosts()
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "testserver"]
        + hosts + [f"{h}:*" for h in hosts],
        allowed_origins=["https://claude.ai", "https://claude.com", "http://localhost:*", "http://127.0.0.1:*"]
        + [f"https://{h}" for h in hosts])
    return mcp.streamable_http_app(streamable_http_path=MCP_PATH, stateless_http=stateless, json_response=True,
                                   transport_security=security, max_request_body_size=MAX_BODY,
                                   host=os.environ.get("HOST", "127.0.0.1"))


class RateLimit:
    """Per-IP limit for /mcp: N requests a minute, then HTTP 429 with Retry-After."""

    def __init__(self, app, per_min: int):
        self.app, self.per_min, self.hits = app, per_min, {}
        self._last_sweep = time.monotonic()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.per_min > 0:
            now = time.monotonic()
            ip = client_ip_from_scope(scope)
            recent = [t for t in self.hits.get(ip, ()) if now - t < 60]
            if len(recent) >= self.per_min:
                wait = max(1, int(60 - (now - recent[0])) + 1)
                body = (b'{"jsonrpc":"2.0","id":null,"error":{"code":-32000,'
                        b'"message":"Too many requests. Try again in a minute."}}')
                await send({"type": "http.response.start", "status": 429,
                            "headers": [(b"content-type", b"application/json"), (b"retry-after", str(wait).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
            recent.append(now)
            self.hits[ip] = recent
            if now - self._last_sweep > 300:  # forget old visitors so memory stays small
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < 60}
                self._last_sweep = now
        await self.app(scope, receive, send)


def _rate() -> int:
    return int(os.environ.get("AID_MCP_RATE_PER_MIN", "60"))


def attach(app, usage=None) -> None:
    """Serve /mcp from an existing FastAPI app (the AID website) and run the MCP lifespan with it.
    `usage`: the website's usage log, so MCP calls are counted in the same database."""
    sub = mcp_asgi(usage=usage)
    limited = RateLimit(sub, _rate())

    class Dispatch:
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http" and (scope["path"] == MCP_PATH or scope["path"].startswith(MCP_PATH + "/")):
                return await limited(scope, receive, send)
            return await self.inner(scope, receive, send)

    app.add_middleware(Dispatch)
    inner_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        async with inner_lifespan(a) as state, sub.router.lifespan_context(sub):
            yield state

    app.router.lifespan_context = lifespan


def build_app():
    """Stand-alone HTTP app: /mcp, /health and /stats."""
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from mcp_server import telemetry
    from mcp_server.server import VERSION

    app = mcp_asgi()

    async def health(_request):
        return JSONResponse({"ok": True, "server": "india-data", "version": VERSION, "mcp": MCP_PATH})

    async def stats(_request):
        u = telemetry.usage_log()
        return JSONResponse(u.mcp_stats() if u else {})

    app.router.routes.append(Route("/health", health))
    app.router.routes.append(Route("/stats", stats))
    return _limit_mcp_only(app)


def _limit_mcp_only(app):
    limited = RateLimit(app, _rate())

    async def entry(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(MCP_PATH):
            return await limited(scope, receive, send)
        return await app(scope, receive, send)

    return entry
