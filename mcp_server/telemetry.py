"""Usage numbers and logs for the MCP server: one line per tool call, never the arguments.

- Every tool call writes one log line: tool, ok/error, milliseconds, which app called it.
  Render shows these lines in its Logs tab.
- When saving is switched on (the public HTTP server does this), the same facts go to the usage
  database (Neon Postgres if AID_USAGE_DB_URL is set) on a background thread, so a slow database
  never slows an answer. GET /api/mcp/stats shows the totals.
- If SENTRY_DSN is set and sentry-sdk is installed, crashes are reported to Sentry.

Arguments (SQL, state names, claims) are never stored: only the tool name.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import time
from typing import Any

log = logging.getLogger("india_data.mcp")

_queue: queue.Queue | None = None
_usage = None


def enable_saving(usage=None) -> None:
    """Start the background writer (called by the HTTP server). Safe to call twice.
    `usage`: an existing app.usage.UsageLog to share (the AID website passes its own)."""
    global _queue, _usage
    if os.environ.get("AID_MCP_USAGE", "1") == "0":
        return
    if usage is not None:
        _usage = usage
    if _queue is not None:
        return
    if _usage is None:
        from app.usage import UsageLog

        _usage = UsageLog()
    _queue = queue.Queue(maxsize=10000)
    threading.Thread(target=_writer, name="mcp-usage-writer", daemon=True).start()


def usage_log():
    if _usage is None:
        enable_saving()
    return _usage


def _writer() -> None:
    while True:
        item = _queue.get()
        try:
            _usage.log_mcp_call(**item)
        except Exception as e:  # noqa: BLE001 - logging must never crash anything
            log.warning("usage write failed: %s", e)


def record(tool: str, ok: bool, ms: float, client: str, error: str = "") -> None:
    log.info("tool=%s ok=%d ms=%.0f client=%s%s", tool, ok, ms, client, f" error={error[:120]!r}" if error else "")
    if _queue is not None:
        try:
            _queue.put_nowait({"tool": tool, "ok": ok, "ms": round(ms, 1), "client": client, "error": error})
        except queue.Full:
            pass


def _client_name(ctx: Any) -> str:
    try:
        cp = ctx.session.client_params
        if cp and cp.client_info and cp.client_info.name:
            return cp.client_info.name
    except Exception:  # noqa: BLE001
        pass
    req = getattr(ctx, "request", None)
    ua = ""
    try:
        ua = req.headers.get("user-agent", "") if req is not None else ""
    except Exception:  # noqa: BLE001
        pass
    if ua:
        return ua.split("/")[0].split(" ")[0][:40] or "unknown"
    return "stdio" if req is None else "unknown"


def _is_error(result: Any) -> tuple[bool, str]:
    if result is None:
        return False, ""
    is_err = getattr(result, "is_error", None)
    content = getattr(result, "content", None)
    if is_err is None and isinstance(result, dict):
        is_err, content = result.get("isError"), result.get("content")
    if not is_err:
        return False, ""
    text = ""
    for c in content or []:
        text += (getattr(c, "text", None) or (c.get("text", "") if isinstance(c, dict) else "")) + " "
    return True, text.strip()


async def middleware(ctx: Any, call_next):
    """MCP server middleware: times every tools/call and records it."""
    if ctx.method != "tools/call":
        return await call_next(ctx)
    tool = str((ctx.params or {}).get("name", "?"))
    t0 = time.perf_counter()
    try:
        result = await call_next(ctx)
    except Exception as e:
        record(tool, False, 1000 * (time.perf_counter() - t0), _client_name(ctx), type(e).__name__ + ": " + str(e))
        raise
    bad, why = _is_error(result)
    record(tool, not bad, 1000 * (time.perf_counter() - t0), _client_name(ctx), why)
    return result


def init_sentry() -> None:
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed (pip install sentry-sdk)")
        return
    sentry_sdk.init(dsn=dsn, traces_sample_rate=0.0, send_default_pii=False,
                    environment=os.environ.get("RENDER_SERVICE_NAME", "local"))
