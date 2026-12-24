"""FastAPI server.

GET  /api/health     -> status, whether an AI key is configured
GET  /api/examples   -> example questions for the UI chips
GET  /api/brief      -> all states; /api/brief/OR is the one-page brief of one state (reviewed queries, no AI)
GET  /api/tests      -> the 105 test questions and the last scores; /api/tests/{id} runs the checked query now
GET  /api/tables     -> tables and row counts (for the "Data" panel)
POST /api/ask        -> Server-Sent Events stream of agent steps, ending with the answer
POST /api/feedback   -> thumbs up/down on an answer (by its qid)
GET  /api/stats      -> public usage numbers: questions, answer rate, speed, thumbs (no question text),
                        plus the Pointsman gateway numbers when AID_GATEWAY=pointsman
Static files from frontend/dist are served at / when present (one container for everything).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from app import brief, gateway, questions
from app.agent import has_api_key, run_agent
from app.cache import AnswerCache
from app.catalog import TABLE_NOTES
from app.clientip import client_ip
from app.db import SafeDB
from app.demo import EXAMPLES, find_example, run_demo
from app.usage import UsageLog

app = FastAPI(title="Ask India's Data", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("AID_CORS", "http://localhost:5173").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

db = SafeDB()
cache = AnswerCache()
usage = UsageLog()
RATE = int(os.environ.get("AID_RATE_PER_MIN", "10"))
_hits: dict[str, deque] = defaultdict(deque)


MAX_TRACKED_IPS = 5000  # above this, visitors with no request in the last minute are forgotten


def _forget_quiet_visitors(now: float) -> None:
    for ip in [ip for ip, q in _hits.items() if not q or now - q[-1] > 60]:
        del _hits[ip]


def rate_limited(ip: str) -> bool:
    """Simple per-IP limit so a public demo can't burn through the free AI quota."""
    now = time.time()
    if len(_hits) > MAX_TRACKED_IPS:
        _forget_quiet_visitors(now)
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE:
        return True
    q.append(now)
    return False


class Turn(BaseModel):
    question: str = Field(max_length=500)
    answer: str = Field(max_length=2000)
    sql: str = Field(default="", max_length=4000)


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=3)


class Feedback(BaseModel):
    qid: str = Field(min_length=32, max_length=32)
    vote: str
    note: str = Field(default="", max_length=300)

    @field_validator("vote")
    @classmethod
    def up_or_down(cls, v: str) -> str:
        if v not in ("up", "down"):
            raise ValueError("vote must be up or down")
        return v


@app.get("/api/health")
def health():
    return {"ok": True, "cached_answers": len(cache), "ai": has_api_key(), "model": os.environ.get("AID_MODEL", "gemini-3.8-flash") if has_api_key() else None,
            "backup": bool(os.environ.get("AID_BACKUP_API_KEY"))}


@app.get("/api/examples")
def examples():
    return [{"id": e["id"], "question": e["question"]} for e in EXAMPLES]


@app.get("/api/brief")
def brief_states():
    return brief.states(db)


@lru_cache(maxsize=40)
def _brief(state_id: str):
    return brief.brief(db, state_id)


@app.get("/api/brief/{state_id}")
def state_brief(state_id: str):
    b = _brief(state_id.upper()[:4])
    if b is None:
        raise HTTPException(404, "Unknown state")
    return b


@app.get("/api/tests")
def test_questions():
    return questions.overview()


@app.get("/api/tests/{qid}")
def test_question(qid: str):
    t = questions.truth(db, qid)
    if t is None:
        raise HTTPException(404, "Unknown test question")
    return t


@app.get("/api/tables")
def tables():
    out = []
    for t in db.tables():
        out.append({"table": t, "rows": db.count(t), "columns": [c for c, _ in db.columns(t)],
                    "description": TABLE_NOTES.get(t, "")})
    return out


@app.get("/api/tables/{name}/sample")
def sample(name: str):
    if name not in db.tables():  # only known tables; the name is never trusted into SQL otherwise
        raise HTTPException(404, "Unknown table")
    res = db.sample(name, 8)
    return {"columns": res.columns, "rows": res.rows, "types": dict(db.columns(name))}


@app.get("/api/insights")
def insights():
    """Headline facts computed live from the data, for the home page strip."""
    return _insights()


@lru_cache(maxsize=1)
def _insights():
    q = lambda s: db.query(s).rows  # noqa: E731
    out = []
    r = q("SELECT s.state_name, production_thousand_tonnes FROM rice_production JOIN states s USING (state_id) "
          "WHERE crop_year='2024-25' ORDER BY 2 DESC LIMIT 1")[0]
    out.append({"value": f"{r[1] / 1000:.1f} Mt", "label": f"rice from {r[0]} in 2024-25, India's top producer", "ask": "top-rice"})
    a, b = (x[0] for x in q("SELECT production_thousand_tonnes FROM rice_production WHERE state_id='PB' "
                            "AND crop_year IN ('2004-05','2024-25') ORDER BY start_year"))
    out.append({"value": f"+{100 * (b - a) / a:.0f}%", "label": "growth in Punjab's rice output since 2004-05", "ask": "punjab-rice"})
    r = q("SELECT max(rainfall_mm), arg_max(year, rainfall_mm) FROM rainfall_state WHERE state_id='OR'")[0]
    out.append({"value": f"{r[0]:,.0f} mm", "label": f"Odisha's wettest year since 2000 ({r[1]})", "ask": "odisha-rain"})
    r = q("SELECT s.state_name, round(b.govt_beds_total / p.population_lakh) FROM hospital_beds b "
          "JOIN population_2022 p USING (state_id) JOIN states s USING (state_id) ORDER BY 2 ASC LIMIT 1")[0]
    out.append({"value": f"{r[1]:.0f}", "label": f"government beds per lakh people in {r[0]}, the lowest", "ask": "beds-per-lakh"})
    r = q("SELECT s.state_name, ptr_secondary FROM education JOIN states s USING (state_id) "
          "WHERE academic_year='2024-25' ORDER BY 2 DESC LIMIT 1")[0]
    out.append({"value": f"{r[1]:.0f}:1", "label": f"secondary students per teacher in {r[0]}", "ask": "ptr-meaning"})
    r = q("SELECT s.state_name, pct_measles FROM vaccination JOIN states s USING (state_id) ORDER BY 2 LIMIT 1")[0]
    out.append({"value": f"{r[1]:.1f}%", "label": f"measles vaccination in {r[0]}, the lowest (NFHS-5)", "ask": "measles-low"})
    r = q("SELECT literacy_rate_pct FROM census_2011 WHERE state_id='KL'")[0]
    out.append({"value": f"{r[0]:.0f}%", "label": "literacy in Kerala, Census 2011", "ask": "literacy-teachers"})
    spark = [x[0] for x in q("SELECT production_thousand_tonnes FROM rice_production WHERE state_id='PB' ORDER BY start_year")]
    towers = {c: round(v / 1000, 3) for c, v in q(
        "SELECT state_id, production_thousand_tonnes FROM rice_production "
        "WHERE crop_year='2024-25' AND production_thousand_tonnes IS NOT NULL ORDER BY 2 DESC")}
    return {"facts": out, "spark": {"label": "Punjab rice, 2004-25", "values": spark}, "towers": towers}


def sse(events):
    for ev in events:
        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


def logged(events, question: str, mode: str, follow_up: bool, llm=None):
    """Pass events through, tag the answer with a qid (for thumbs up/down), then log how it went."""
    qid, started, sql_calls, ok, error = uuid.uuid4().hex, time.time(), 0, False, ""
    try:
        for ev in events:
            t = ev.get("type")
            if t == "sql":
                sql_calls += 1
            elif t == "error":
                error = ev.get("message", "")
            elif t == "answer":
                ok = not (ev.get("table") or {}).get("error") and bool(ev.get("answer"))
                ev = {**ev, "qid": qid}
            yield ev
    finally:  # also runs when the visitor closes the page mid-answer
        model = getattr(llm, "model", "") if llm is not None and mode == "ai" else ""
        usage.log_question(qid, question, mode, ok, error=error, seconds=round(time.time() - started, 2),
                           sql_calls=sql_calls, model=model, follow_up=follow_up)


@app.post("/api/ask")
def ask(body: Ask, request: Request):
    ip = client_ip(request.headers, request.client.host if request.client else None)
    ex = None if body.history else find_example(body.question)
    llm = None
    if not body.history and (state := brief.asked_for(body.question, db)):  # "a brief on Odisha": reviewed queries, no AI
        stream, mode = brief.run_brief(state, db), "demo"
    elif ex:  # reviewed examples always work, even without a key, and cost nothing
        stream, mode = run_demo(ex, db), "demo"
    elif not has_api_key():
        stream, mode = iter([{"type": "error", "message":
                              "Free-form and follow-up questions need an AI key on the server. Try one of the example questions."}]), "no_key"
    elif not body.history and (hit := cache.get(body.question)) is not None:
        stream, mode = cache.replay(hit), "cache"  # asked before: instant, and costs no AI quota
    elif rate_limited(ip):
        raise HTTPException(429, "Too many questions. Please wait a minute.")
    elif body.history:
        llm = gateway.make_llm(usage)
        stream, mode = run_agent(body.question, db, llm, [t.model_dump() for t in body.history]), "ai"
    else:
        llm = gateway.make_llm(usage)
        stream, mode = cache.record(body.question, run_agent(body.question, db, llm)), "ai"
    stream = logged(stream, body.question, mode, bool(body.history), llm)
    return StreamingResponse(sse(stream), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/feedback")
def feedback(body: Feedback, request: Request):
    ip = client_ip(request.headers, request.client.host if request.client else None)
    if rate_limited("fb:" + ip):
        raise HTTPException(429, "Too many votes. Please wait a minute.")
    if not usage.known(body.qid):
        raise HTTPException(404, "Unknown answer")
    usage.give_feedback(body.qid, body.vote, body.note.strip())
    return {"ok": True}


@app.get("/api/stats")
def stats():
    out = usage.stats()
    if gateway.enabled():
        out["gateway"] = {"name": "pointsman", **usage.gateway_stats()}
    return out


# India Data MCP server on the same service: https://<this site>/mcp (AI assistants connect here).
# One service means one keep-awake ping and no extra free hours. AID_MCP=0 switches it off.
if os.environ.get("AID_MCP", "1") != "0":
    try:
        from mcp_server.web import attach as _attach_mcp
    except ImportError as _e:  # mcp package missing: the website still works
        import logging

        logging.getLogger("aid").warning("MCP server not started: %s", _e)
    else:
        _attach_mcp(app, usage)

        @app.get("/api/mcp/stats")
        def mcp_stats():
            """Public MCP usage numbers: tool calls, success rate, speed, top tools and apps (no arguments)."""
            return usage.mcp_stats()


# Pointsman gateway in front of the AI models (AID_GATEWAY=pointsman): mounted at /gw, same service.
# It only answers this computer, so outside callers get 401. If it can't start, AID calls the models directly.
if gateway.enabled() and has_api_key():
    try:
        gateway.attach(app)
    except Exception as _e:  # noqa: BLE001 - the site must still work
        import logging

        logging.getLogger("aid").error("Pointsman not started, calling the models directly: %s", _e)
        os.environ["AID_GATEWAY"] = "off"


DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str, request: Request):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        # Social sites (LinkedIn, WhatsApp) need an absolute image URL for the preview card.
        base = str(request.base_url).rstrip("/")
        if request.headers.get("x-forwarded-proto") == "https":
            base = base.replace("http://", "https://", 1)
        html = (DIST / "index.html").read_text(encoding="utf-8").replace('content="/og.png"', f'content="{base}/og.png"')
        return HTMLResponse(html)
