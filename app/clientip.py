"""The real visitor IP behind Render's proxy, for per-IP rate limits.

Why not just X-Forwarded-For[0]? Render's proxy APPENDS to X-Forwarded-For and never clears it,
so the first value is whatever the caller typed. A script could send a new fake IP with every
request and never hit the limit. Render sits behind Cloudflare, which sets True-Client-IP
(and CF-Connecting-IP) itself and overwrites anything the caller sent, so those are trusted first.

Order: True-Client-IP -> CF-Connecting-IP -> the LAST X-Forwarded-For value (added by the proxy
nearest to us, not by the caller) -> the socket address.
Set AID_CLIENT_IP_HEADER to use a different trusted header on another host.

These headers are trusted ONLY behind a proxy that sets them: on Render (it sets RENDER=true by itself)
or when AID_TRUST_PROXY=1. Anywhere else a caller could type them, so the socket address is used.
"""
from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping


def _valid(ip: str) -> str:
    ip = ip.strip()
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        return ""
    return ip


def behind_proxy() -> bool:
    v = os.environ.get("AID_TRUST_PROXY", "").strip().lower()
    if v:
        return v in ("1", "true", "yes")
    return os.environ.get("RENDER", "").lower() == "true"


def client_ip(headers: Mapping[str, str], peer: str | None = None) -> str:
    """`headers` with lower-case names (Starlette/FastAPI headers work as they are)."""
    if not behind_proxy():
        return peer or "?"
    custom = os.environ.get("AID_CLIENT_IP_HEADER", "").strip().lower()
    for name in ([custom] if custom else []) + ["true-client-ip", "cf-connecting-ip"]:
        ip = _valid(headers.get(name, "") or "")
        if ip:
            return ip
    xff = [p for p in (headers.get("x-forwarded-for", "") or "").split(",") if p.strip()]
    if xff:
        ip = _valid(xff[-1])
        if ip:
            return ip
    return peer or "?"


def client_ip_from_scope(scope: dict) -> str:
    """Same as client_ip, for a raw ASGI scope (used by ASGI middleware)."""
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
    peer = (scope.get("client") or (None,))[0]
    return client_ip(headers, peer)
