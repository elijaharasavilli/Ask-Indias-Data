"""Pointsman in front of AID, end to end, with no real AI key.

A fake AI provider runs on one port. The real AID app runs on another, with AID_GATEWAY=pointsman,
exactly like on Render. We ask a real question through /api/ask and check:
- the first model is busy (503), Pointsman switches to the next one, and the visitor sees a notice
- the rest of the question stays on the model that answered (Gemini thought signatures)
- the thought signatures reach the provider unchanged
- /api/stats counts the call that Pointsman saved
- strangers on the internet can't use the gateway (and so can't use our keys)
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

pytest.importorskip("pointsman")

ROOT = Path(__file__).resolve().parent.parent
SQL = ("SELECT s.state_name AS state, r.production_thousand_tonnes AS t FROM rice_production r "
       "JOIN states s USING (state_id) WHERE crop_year='2024-25' ORDER BY t DESC LIMIT 2")
fake = FastAPI()
calls: list[dict] = []


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tool_reply(name, args, i):
    return {"id": f"r{i}", "object": "chat.completion", "created": 0, "model": "fake",
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": f"call_{i}", "type": "function",
                                "function": {"name": name, "arguments": json.dumps(args)},
                                "extra_content": {"google": {"thought_signature": f"sig-{i}"}}}]}}]}


@fake.post("/v1/chat/completions")
async def completions(req: Request):
    body = await req.json()
    calls.append(body)
    if body["model"] == "busy-model":  # like an overloaded free tier
        return JSONResponse({"error": {"message": "overloaded"}}, 503)
    for m in body["messages"]:  # like Gemini 3: tool calls must come back with their signature
        for tc in m.get("tool_calls") or []:
            if not tc.get("extra_content", {}).get("google", {}).get("thought_signature"):
                return JSONResponse({"error": {"message": "missing thought_signature"}}, 400)
    n = sum(1 for m in body["messages"] if m["role"] == "tool")
    if n == 0:
        return tool_reply("run_sql", {"sql": SQL, "purpose": "top 2"}, len(calls))
    return tool_reply("final_answer", {"answer": "Telangana, then Uttar Pradesh.", "sql": SQL,
                                       "chart": {"type": "bar", "x": "state", "y": ["t"]},
                                       "sources": ["rice_production"]}, len(calls))


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    fake_port, port = free_port(), free_port()
    server = uvicorn.Server(uvicorn.Config(fake, port=fake_port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    tmp = tmp_path_factory.mktemp("gw")
    env = {**os.environ, "AID_GATEWAY": "pointsman", "PORT": str(port), "AID_API_KEY": "test-key",
           "AID_BASE_URL": f"http://127.0.0.1:{fake_port}/v1", "AID_MODEL": "busy-model",
           "AID_FALLBACK_MODELS": "good-model", "AID_BACKUP_API_KEY": "", "AID_USAGE_DB_URL": "",
           "AID_USAGE_SQLITE": str(tmp / "usage.sqlite"), "AID_GATEWAY_DB": str(tmp / "pm.db"),
           "AID_MCP": "0", "AID_RETRY_WAIT": "0.1", "SENTRY_DSN": ""}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.api:app", "--port", str(port), "--log-level", "error"],
                            cwd=ROOT, env=env)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("AID did not start")
    yield base
    proc.terminate()
    proc.wait(10)
    server.should_exit = True


def ask(base: str, question: str) -> list[dict]:
    events = []
    with httpx.stream("POST", base + "/api/ask", json={"question": question}, timeout=60) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_question_goes_through_pointsman(site):
    calls.clear()
    events = ask(site, "Which two states grew the most rice in 2024-25, by tonnes, please?")
    answer = [e for e in events if e.get("type") == "answer"]
    assert answer and answer[0]["answer"].startswith("Telangana"), events
    assert answer[0]["table"]["rows"], "the final SQL ran on the real database"

    notices = json.dumps(events)
    assert "Pointsman switched to good-model" in notices, "the visitor sees that a switch happened"

    models = [c["model"] for c in calls]
    assert models[0] == "busy-model" and "good-model" in models
    after = models[models.index("good-model"):]
    assert set(after) == {"good-model"}, f"pinned to the model that answered first, got {models}"


def test_stats_show_the_saved_call(site):
    g = httpx.get(site + "/api/stats", timeout=5).json()["gateway"]
    assert g["name"] == "pointsman"
    assert g["calls"] >= 2 and g["failed"] == 0
    assert g["saved_by_switch"] >= 1
    assert list(g["by_model"]) == ["main/good-model"]


def test_strangers_cannot_use_the_gateway(site):
    body = {"model": "smart", "messages": [{"role": "user", "content": "hi"}]}
    r = httpx.post(site + "/gw/v1/chat/completions", json=body, headers={"x-forwarded-for": "8.8.8.8"}, timeout=5)
    assert r.status_code == 401
    r = httpx.get(site + "/gw/api/state", headers={"x-forwarded-for": "8.8.8.8"}, timeout=5)
    assert r.status_code == 401


def test_website_routes_still_work(site):
    assert httpx.get(site + "/api/health", timeout=5).json()
    assert httpx.get(site + "/api/examples", timeout=5).status_code == 200


def test_off_by_default(monkeypatch):
    from app import gateway
    from app.agent import OpenAICompatible

    monkeypatch.delenv("AID_GATEWAY", raising=False)
    monkeypatch.setenv("AID_API_KEY", "k")
    llm = gateway.make_llm()
    assert type(llm) is OpenAICompatible


def test_config_never_holds_the_key(monkeypatch):
    from app import gateway

    monkeypatch.setenv("AID_API_KEY", "secret-123")
    monkeypatch.setenv("AID_BACKUP_API_KEY", "groq-456")
    providers, order = gateway.targets_from_env()
    assert "secret-123" not in json.dumps(providers) and "groq-456" not in json.dumps(providers)
    assert order[0].startswith("gemini/") and any(t.startswith("backup/") for t in order)
    cfg = gateway.build_config()
    assert cfg.providers["gemini"].api_key == "secret-123"  # read from the environment by Pointsman
    assert [t.id for t in cfg.routes["smart"].targets] == order
    assert all(len(cfg.routes["pin:" + t].targets) == 1 for t in order)


def test_a_silent_model_gets_company_after_12_seconds(monkeypatch):
    """The first call may ask a second model when the first is silent. The next calls of the same question stay on one model."""
    from app import gateway

    monkeypatch.setenv("AID_API_KEY", "k")
    monkeypatch.delenv("AID_GATEWAY_RACE_AFTER", raising=False)
    cfg = gateway.build_config()
    assert cfg.routes["smart"].race_after == 12
    assert all(r.race_after == 0 for name, r in cfg.routes.items() if name.startswith("pin:"))
    monkeypatch.setenv("AID_GATEWAY_RACE_AFTER", "0")
    assert gateway.build_config().routes["smart"].race_after == 0
