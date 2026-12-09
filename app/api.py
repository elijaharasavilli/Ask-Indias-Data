"""FastAPI server.

GET  /api/health     -> status, whether an AI key is configured
GET  /api/examples   -> example questions for the UI chips
GET  /api/tables     -> tables and row counts (for the "Data" panel)
POST /api/ask        -> Server-Sent Events stream of agent steps, ending with the answer
Static files from frontend/dist are served at / when present (one container for everything).
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import OpenAICompatible, has_api_key, run_agent
from app.cache import AnswerCache
from app.catalog import TABLE_NOTES
from app.db import SafeDB
from app.demo import EXAMPLES, find_example, run_demo

app = FastAPI(title="Ask India's Data", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("AID_CORS", "http://localhost:5173").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

db = SafeDB()
cache = AnswerCache()
RATE = int(os.environ.get("AID_RATE_PER_MIN", "10"))
_hits: dict[str, deque] = defaultdict(deque)


def rate_limited(ip: str) -> bool:
    """Simple per-IP limit so a public demo can't burn through the free AI quota."""
    now = time.time()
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


@app.get("/api/health")
def health():
    return {"ok": True, "cached_answers": len(cache), "ai": has_api_key(), "model": os.environ.get("AID_MODEL", "gemini-3.8-flash") if has_api_key() else None,
            "backup": bool(os.environ.get("AID_BACKUP_API_KEY"))}


@app.get("/api/examples")
def examples():
    return [{"id": e["id"], "question": e["question"]} for e in EXAMPLES]


@app.get("/api/tables")
def tables():
    out = []
    for t in db.tables():
        n = db.query(f'SELECT count(*) AS n FROM "{t}"').rows[0][0]
        out.append({"table": t, "rows": n, "columns": [c for c, _ in db.columns(t)],
                    "description": TABLE_NOTES.get(t, "")})
    return out


@app.get("/api/tables/{name}/sample")
def sample(name: str):
    if name not in db.tables():  # only known tables; the name is never trusted into SQL otherwise
        raise HTTPException(404, "Unknown table")
    res = db.query(f'SELECT * FROM "{name}" LIMIT 8')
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
    return {"facts": out, "spark": {"label": "Punjab rice, 2004-25", "values": spark}}


def sse(events):
    for ev in events:
        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


@app.post("/api/ask")
def ask(body: Ask, request: Request):
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    ex = None if body.history else find_example(body.question)
    if ex:  # reviewed examples always work, even without a key, and cost nothing
        stream = run_demo(ex, db)
    elif not has_api_key():
        stream = iter([{"type": "error", "message":
                        "Free-form and follow-up questions need an AI key on the server. Try one of the example questions."}])
    elif not body.history and (hit := cache.get(body.question)) is not None:
        stream = cache.replay(hit)  # asked before: instant, and costs no AI quota
    elif rate_limited(ip):
        raise HTTPException(429, "Too many questions. Please wait a minute.")
    elif body.history:
        stream = run_agent(body.question, db, OpenAICompatible(), [t.model_dump() for t in body.history])
    else:
        stream = cache.record(body.question, run_agent(body.question, db, OpenAICompatible()))
    return StreamingResponse(sse(stream), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
