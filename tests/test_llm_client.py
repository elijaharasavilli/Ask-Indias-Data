"""End-to-end check of the real OpenAI-compatible client against a local fake server.

This proves the exact HTTP messages we send (tools, tool results, follow-ups) are
valid OpenAI chat format, so the agent works with Gemini/Groq/OpenAI without changes.
"""
import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request

from app.agent import OpenAICompatible, run_agent
from app.db import SafeDB

fake = FastAPI()
calls: list[dict] = []
SQL = "SELECT s.state_name AS state, r.production_thousand_tonnes AS t FROM rice_production r JOIN states s USING (state_id) WHERE crop_year='2024-25' ORDER BY t DESC LIMIT 2"


def tool_reply(name, args, i):
    return {"id": f"r{i}", "object": "chat.completion", "created": 0, "model": "fake",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": f"call_{i}", "type": "function",
                                "function": {"name": name, "arguments": json.dumps(args)},
                                # like Gemini 3: a thought signature that must come back unchanged
                                "extra_content": {"google": {"thought_signature": f"sig-{i}"}}}]}}]}


@fake.post("/v1/chat/completions")
async def completions(req: Request):
    body = await req.json()
    calls.append(body)
    if body["model"] == "retired-model":  # like gemini-2.5-flash after it was retired
        return __import__("fastapi").responses.JSONResponse({"error": {"message": "model not found", "code": "model_not_found"}}, 404)
    if body["model"] == "empty-model":  # some gateways answer 200 with no choices
        return {"id": "e", "object": "chat.completion", "created": 0, "model": "empty-model", "choices": []}
    if body["model"] == "busy-model":  # like an overloaded free tier
        return __import__("fastapi").responses.JSONResponse({"error": {"message": "overloaded"}}, 503)
    if body.get("tool_choice") == "required" and len(calls) == 1:
        # first call: behave like a provider that rejects tool_choice=required
        return __import__("fastapi").responses.JSONResponse({"error": {"message": "tool_choice 'required' is not supported"}}, 400)
    for m in body["messages"]:  # like Gemini 3: reject tool calls sent back without their signature
        for tc in m.get("tool_calls") or []:
            if not tc.get("extra_content", {}).get("google", {}).get("thought_signature"):
                return __import__("fastapi").responses.JSONResponse({"error": {"message": "missing thought_signature"}}, 400)
    n = sum(1 for m in body["messages"] if m["role"] == "tool")
    if n == 0:
        return tool_reply("run_sql", {"sql": SQL, "purpose": "top 2"}, len(calls))
    return tool_reply("final_answer", {"answer": "UP then Telangana.", "sql": SQL,
                                       "chart": {"type": "bar", "x": "state", "y": ["t"]}, "sources": ["rice_production"]}, len(calls))


@pytest.fixture(scope="module")
def server():
    cfg = uvicorn.Config(fake, port=8799, log_level="error")
    s = uvicorn.Server(cfg)
    t = threading.Thread(target=s.run, daemon=True)
    t.start()
    for _ in range(50):
        if s.started:
            break
        time.sleep(0.1)
    yield "http://127.0.0.1:8799/v1"
    s.should_exit = True


def test_real_client_round_trip(server, monkeypatch):
    monkeypatch.setenv("AID_API_KEY", "test")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "fake")
    calls.clear()
    events = list(run_agent("top rice?", SafeDB(), OpenAICompatible()))
    assert events[-1]["type"] == "answer", events
    assert events[-1]["table"]["rows"][0][0] == "Uttar Pradesh"
    # the request after the tool call must contain a valid assistant tool_calls message + tool result
    last = calls[-1]["messages"]
    asst = [m for m in last if m["role"] == "assistant"][-1]
    assert asst["tool_calls"][0]["type"] == "function"
    assert asst["tool_calls"][0]["extra_content"]["google"]["thought_signature"].startswith("sig-")
    tool = [m for m in last if m["role"] == "tool"][-1]
    assert tool["tool_call_id"] == asst["tool_calls"][0]["id"] and "Uttar Pradesh" in tool["content"]
    # fell back to tool_choice=auto after the provider rejected "required"
    assert calls[-1]["tool_choice"] == "auto"


def test_busy_model_falls_back(server, monkeypatch):
    monkeypatch.setenv("AID_API_KEY", "test")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "busy-model")
    monkeypatch.setenv("AID_FALLBACK_MODELS", "fake")
    monkeypatch.setenv("AID_RETRY_WAIT", "0")
    calls.clear()
    events = list(run_agent("top rice?", SafeDB(), OpenAICompatible()))
    assert events[-1]["type"] == "answer"
    models = [c["model"] for c in calls]
    assert models[0] == "busy-model" and models.count("busy-model") == 1   # busy: switch at once, no waiting
    assert set(models[1:]) == {"fake"}                                    # and stay on it for the whole question


def test_retry_delay_reads_provider_hint():
    from app.agent import retry_delay

    class E(Exception):
        response = None
    assert retry_delay(E('429 ... "retryDelay": "17s"'), default=5) == 17
    assert retry_delay(E("429 quota exceeded"), default=5) == 5
    assert retry_delay(E('"retryDelay": "300s"'), default=5) == 30   # capped


def test_switches_to_backup_provider_when_main_is_busy(server, monkeypatch):
    """Gemini busy -> Groq (a different provider with its own key and quota)."""
    monkeypatch.setenv("AID_API_KEY", "gemini-key")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "busy-model")
    monkeypatch.setenv("AID_FALLBACK_MODELS", "busy-model")
    monkeypatch.setenv("AID_BACKUP_API_KEY", "groq-key")
    monkeypatch.setenv("AID_BACKUP_BASE_URL", server)
    monkeypatch.setenv("AID_BACKUP_MODELS", "fake")
    monkeypatch.setenv("AID_RETRY_WAIT", "0")
    model = OpenAICompatible()
    assert [p for p, _, _ in model.routes] == ["main", "backup"]
    calls.clear()
    events = list(run_agent("top rice?", SafeDB(), model))
    assert events[-1]["type"] == "answer"
    waits = [e for e in events if e["type"] == "wait"]
    assert waits and "switching to fake" in waits[0]["reason"]


def test_all_busy_waits_then_gives_up(server, monkeypatch):
    monkeypatch.setenv("AID_API_KEY", "k")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "busy-model")
    monkeypatch.setenv("AID_FALLBACK_MODELS", "busy-model")
    monkeypatch.delenv("AID_BACKUP_API_KEY", raising=False)
    monkeypatch.setenv("AID_RETRY_WAIT", "0")
    calls.clear()
    events = list(run_agent("q", SafeDB(), OpenAICompatible()))
    assert events[-1]["type"] == "error" and "overloaded" in events[-1]["message"]
    assert len(calls) == OpenAICompatible.PASSES             # tried again after waiting, then stopped
    assert any("All free AI models are busy" in e.get("reason", "") for e in events if e["type"] == "wait")


def test_retired_and_empty_models_are_skipped(server, monkeypatch):
    """Found by ChaosLLM (github.com/elijaharasavilli/chaosllm): a 404 model used to end the question,
    and a 200 reply with no choices crashed with IndexError."""
    monkeypatch.setenv("AID_API_KEY", "test")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "retired-model")
    monkeypatch.setenv("AID_FALLBACK_MODELS", "empty-model,fake")
    monkeypatch.setenv("AID_RETRY_WAIT", "0")
    monkeypatch.delenv("AID_BACKUP_API_KEY", raising=False)
    calls.clear()
    model = OpenAICompatible()
    events = list(run_agent("top rice?", SafeDB(), model))
    assert events[-1]["type"] == "answer", events
    assert "retired-model" in model.dead and model.model == "fake"
    waits = [e for e in events if e["type"] == "wait"]
    assert any("not available" in e["reason"] for e in waits)


def test_only_retired_models_gives_a_clear_error(server, monkeypatch):
    monkeypatch.setenv("AID_API_KEY", "test")
    monkeypatch.setenv("AID_BASE_URL", server)
    monkeypatch.setenv("AID_MODEL", "retired-model")
    monkeypatch.setenv("AID_FALLBACK_MODELS", "")
    monkeypatch.delenv("AID_BACKUP_API_KEY", raising=False)
    t = time.monotonic()
    events = list(run_agent("top rice?", SafeDB(), OpenAICompatible()))
    assert events[-1]["type"] == "error" and "not available" in events[-1]["message"]
    assert time.monotonic() - t < 5  # no pointless waiting
