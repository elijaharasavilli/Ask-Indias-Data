"""Pointsman inside AID: every AI call of the live site goes through the Pointsman gateway.

Turn it on with AID_GATEWAY=pointsman. Nothing else changes for the visitor.

How it fits together
- Pointsman runs inside this same FastAPI app, mounted at /gw. Same process, same Render service,
  so it costs no extra free hours and no extra keep-awake ping.
- It is built from the same env vars AID already uses (AID_API_KEY, AID_MODEL, AID_FALLBACK_MODELS,
  AID_BACKUP_API_KEY, AID_BACKUP_MODELS ...). No new keys.
- AID calls it over loopback: http://127.0.0.1:$PORT/gw/v1. The config has no teams, so Pointsman
  only answers its own computer. On Render every outside request carries x-forwarded-for, so
  strangers get 401 and can't use the keys.
- Route "smart" holds every model, best first. Pointsman picks the first one that works, checks the
  answer (blank reply, broken tool call) and switches when a model is busy, slow or wrong.
- Gemini 3 thought signatures only work with the model that made them. So once a question got its
  first answer, the rest of that question asks for the route "pin:<that model>", which has only that
  one model in it. Pointsman tells us the model in the x-pointsman-target header.
- Every call is written to the usage log (table gateway_calls): model, tries, ok, time. /api/stats
  shows the totals under "gateway". Those are the real numbers.
"""
from __future__ import annotations

import os
import time
from typing import Any

import yaml

from app.agent import EmptyReply, OpenAICompatible

MOUNT = "/gw"
SMART = "smart"
PIN = "pin:"


def enabled() -> bool:
    return os.environ.get("AID_GATEWAY", "").strip().lower() == "pointsman"


def targets_from_env() -> tuple[dict[str, dict], list[str]]:
    """The providers and the ordered model list, read from AID's own env vars (same order as before)."""
    providers: dict[str, dict] = {}
    order: list[str] = []

    def add(name: str, key_var: str, base_url: str, models: list[str]):
        if not os.environ.get(key_var):
            return
        # the key itself never goes into the config text: Pointsman reads ${VAR} from the environment
        providers[name] = {"base_url": base_url.rstrip("/"), "api_key": "${" + key_var + "}"}
        for m in dict.fromkeys(m.strip() for m in models if m.strip()):
            order.append(f"{name}/{m}")

    base = os.environ.get("AID_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    primary = os.environ.get("AID_MODEL", "gemini-3.8-flash")
    add("gemini" if "googleapis" in base else "main", "AID_API_KEY", base,
        [primary] + os.environ.get("AID_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(","))
    add("backup", "AID_BACKUP_API_KEY",
        os.environ.get("AID_BACKUP_BASE_URL", "https://api.groq.com/openai/v1"),
        os.environ.get("AID_BACKUP_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(","))
    return providers, order


def build_config():
    """A Pointsman Config made from AID's env vars. Raises if there is no AI key."""
    from pointsman.config import parse

    providers, order = targets_from_env()
    if not order:
        raise RuntimeError("AID_GATEWAY=pointsman needs AID_API_KEY")
    # Silent for this many seconds? Pointsman asks the next model too and takes the first good answer. One question once took
    # 51 s because a model said nothing until the 45 s limit. 0 turns it off. Only the first call of a question can do this:
    # the later ones must stay on the model that answered (Gemini 3 thought signatures).
    race = float(os.environ.get("AID_GATEWAY_RACE_AFTER", "12"))
    routes: dict[str, Any] = {SMART: {"targets": order, "race_after": race} if len(order) > 1 else order}
    for t in order:
        routes[PIN + t] = [t]
    data = {
        "providers": providers,
        "routes": routes,
        "settings": {
            # a free model can think for a while before its tool call: same 45 s AID used before
            "attempt_timeout": float(os.environ.get("AID_GATEWAY_ATTEMPT_TIMEOUT", "45")),
            "total_timeout": float(os.environ.get("AID_GATEWAY_TOTAL_TIMEOUT", "100")),
            "database": os.environ.get("AID_GATEWAY_DB", "/tmp/aid-pointsman.db"),
            "admin_key": os.environ.get("AID_GATEWAY_ADMIN_KEY", ""),
        },
    }
    return parse(yaml.safe_dump(data, sort_keys=False))


def attach(app) -> None:
    """Mount Pointsman at /gw. Mounted apps don't get startup/shutdown events, so we close it ourselves."""
    from pointsman.app import Gateway, create_app

    gateway = Gateway(build_config())
    app.mount(MOUNT, create_app(gateway))
    app.router.on_shutdown.append(gateway.close)


def local_url() -> str:
    return os.environ.get("AID_GATEWAY_URL") or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}{MOUNT}/v1"


class PointsmanClient(OpenAICompatible):
    """The same agent client as before, but with one route: the local Pointsman gateway.

    The old failover code stays as a safety net around it: if Pointsman itself says 503 (every model
    busy), we wait and ask again, up to PASSES times, like before."""

    def __init__(self, usage=None):
        from openai import OpenAI

        total = float(os.environ.get("AID_GATEWAY_TOTAL_TIMEOUT", "100"))
        # the key is not checked (loopback, no teams), but the SDK wants one
        client = OpenAI(api_key="local", base_url=local_url(), timeout=total + 10, max_retries=0)
        self.routes = [("pointsman", client, SMART)]
        self.pinned = None
        self.dead: set[str] = set()
        self.notices: list[dict] = []
        self.wait = float(os.environ.get("AID_RETRY_WAIT", "2"))
        self.usage = usage
        self.target = ""  # the real model that answered, e.g. gemini/gemini-3.8-flash

    @property
    def model(self) -> str:
        return self.target or SMART

    def _log(self, ok: bool, started: float, attempts: int = 0, status: int = 200, error: str = ""):
        if self.usage is not None:
            self.usage.log_gateway_call(self.target if ok else "", attempts, ok,
                                        ms=round((time.time() - started) * 1000), status=status, error=error)

    def _try_route(self, route, kw: dict, next_model: str | None):
        from openai import APIConnectionError, APIStatusError, APITimeoutError

        _, client, name = route
        started = time.time()
        try:
            raw = client.chat.completions.with_raw_response.create(model=name, **kw)
            r = raw.parse()
            if not r.choices:
                raise EmptyReply("Pointsman returned no choices")
        except (APIConnectionError, APITimeoutError, EmptyReply) as e:
            self._last = e
            self._log(False, started, status=0, error=type(e).__name__)
            return None, self.wait
        except APIStatusError as e:
            self._last = e
            self._log(False, started, status=e.status_code, error=str(e)[:200])
            if e.status_code not in self.RETRYABLE:
                raise
            from app.agent import retry_delay

            return None, retry_delay(e, default=self.wait * 5) if e.status_code == 429 else self.wait

        target = raw.headers.get("x-pointsman-target", "")
        attempts = int(raw.headers.get("x-pointsman-attempts", "1") or 1)
        if attempts > 1:  # Pointsman saved this call: tell the visitor, like the old switching notice
            self.notices.append({"seconds": 0, "reason": f"Pointsman switched to {target.split('/', 1)[-1]} "
                                                         f"after {attempts - 1} failed {'try' if attempts == 2 else 'tries'}"})
        if target and not self.pinned:
            self.target = target
            self.pinned = ("pointsman", client, PIN + target)
        self._log(True, started, attempts)
        return r, None


def make_llm(usage=None) -> OpenAICompatible:
    """The client for one question: through Pointsman when it is on, else the old direct client."""
    return PointsmanClient(usage) if enabled() else OpenAICompatible()
