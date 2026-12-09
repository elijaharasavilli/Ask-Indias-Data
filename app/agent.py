"""The AID agent: question -> SQL -> checked result -> answer + chart + sources.

The loop is small on purpose (easy to explain in an interview):
  1. The model gets the schema and the question.
  2. It may call run_sql several times (to explore, then to answer).
     If SQL fails, the error goes back to the model so it can fix its own query.
  3. It ends by calling final_answer with the text, the SQL to chart, and the sources.
  4. The server RE-RUNS that final SQL itself, so every number in the chart comes
     from the database, never from the model's memory.
Every step is yielded as an event so the UI can show the agent "thinking" live.
"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Iterator, Protocol

from app.catalog import schema_text
from app.db import SafeDB, UnsafeQuery
from app.knowledge import format_hits, search_docs

MAX_STEPS = 8

SYSTEM = """You are AID (Ask India's Data), a careful data analyst for official Indian government statistics.
You answer ONLY from the DuckDB tables below, by writing SQL (DuckDB dialect) and calling run_sql.
Never invent numbers. Every number in your answer must come from a query result in this conversation.
Work in small steps: check values first if unsure (e.g. which years exist), then write the final query.
For questions about meanings, definitions, units, methods or what the data covers, call search_docs
and base your explanation on the passages it returns (list their titles in final_answer.docs).
When done, call final_answer exactly once. Keep the answer short: 2-4 sentences, plain English, with
the key numbers, their units and their year/period. Mention a caveat only when it matters.

{schema}"""

TOOLS = [
    {"type": "function", "function": {
        "name": "run_sql",
        "description": "Run one read-only DuckDB SELECT query and get the result (max 200 rows).",
        "parameters": {"type": "object", "properties": {
            "sql": {"type": "string", "description": "A single SELECT query."},
            "purpose": {"type": "string", "description": "One short line: what this query checks."}},
            "required": ["sql", "purpose"]}}},
    {"type": "function", "function": {
        "name": "search_docs",
        "description": "Search AID's knowledge base: definitions (PTR, literacy, sex ratio), units, sources, "
                       "boundaries (Telangana/Ladakh in 2011) and what the data cannot answer.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "What to look up, in a few words."}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "final_answer",
        "description": "Give the final answer to the user. Call once, at the end.",
        "parameters": {"type": "object", "properties": {
            "answer": {"type": "string", "description": "2-4 sentence answer with numbers, units and periods."},
            "sql": {"type": "string", "description": "The SELECT whose result should be shown as a table/chart. "
                                                     "Empty string if the answer needs no data (e.g. a definition)."},
            "chart": {"type": "object", "properties": {
                "type": {"type": "string", "enum": ["bar", "line", "scatter", "none"]},
                "x": {"type": "string", "description": "Column for the x axis (category or year)."},
                "y": {"type": "array", "items": {"type": "string"}, "description": "Numeric column(s) to plot."},
                "title": {"type": "string"}},
                "required": ["type"]},
            "sources": {"type": "array", "items": {"type": "string"},
                        "description": "Table names used, e.g. ['rice_production','states']."},
            "docs": {"type": "array", "items": {"type": "string"},
                     "description": "Titles of knowledge-base passages used, if any."}},
            "required": ["answer", "sql", "chart", "sources"]}}},
]


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> dict: ...


def retry_delay(err: Exception, default: float, cap: float = 30.0) -> float:
    """Seconds to wait after a 429. Uses the Retry-After header or Gemini's 'retryDelay' if present."""
    resp = getattr(err, "response", None)
    try:
        ra = resp.headers.get("retry-after") if resp is not None else None
        if ra:
            return min(cap, float(ra))
    except (TypeError, ValueError):
        pass
    m = re.search(r"retry\w*[^0-9]{0,20}(\d+(?:\.\d+)?)\s*s", str(err), re.I)
    return min(cap, float(m.group(1))) if m else min(cap, default)


class OpenAICompatible:
    """Works with any OpenAI-compatible API: Google Gemini (free tier), Groq, OpenAI.
    Configure with env vars: AID_API_KEY, AID_BASE_URL, AID_MODEL, AID_FALLBACK_MODELS.

    Free AI tiers are sometimes overloaded (503) or rate-limited (429). Each call retries
    with a short wait, and the first call of a question can fall back to backup models.
    Once a model has answered, the rest of that question stays on the same model,
    because Gemini's thought signatures are only valid for the model that made them.
    One instance is created per question."""

    RETRYABLE = (429, 500, 502, 503, 504)

    def __init__(self):
        from openai import OpenAI
        self.client = OpenAI(
            api_key=os.environ["AID_API_KEY"],
            base_url=os.environ.get("AID_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
            timeout=60, max_retries=0)  # retries are handled below, with model fallback
        primary = os.environ.get("AID_MODEL", "gemini-3.8-flash")
        backups = os.environ.get("AID_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite")
        self.models = [primary] + [m.strip() for m in backups.split(",") if m.strip() and m.strip() != primary]
        self.pinned: str | None = None
        self.notices: list[dict] = []  # "waiting for the rate limit" messages, shown live in the UI
        self.wait = float(os.environ.get("AID_RETRY_WAIT", "2"))

    @property
    def model(self) -> str:
        return self.pinned or self.models[0]

    tool_choice = "required"  # force a tool call; some providers only accept "auto"

    def _create(self, **kw):
        from openai import APIConnectionError, APIStatusError, APITimeoutError
        last: Exception | None = None
        for model in [self.pinned] if self.pinned else self.models:
            for attempt in range(3):
                try:
                    r = self.client.chat.completions.create(model=model, **kw)
                    self.pinned = model
                    return r
                except (APIConnectionError, APITimeoutError) as e:
                    last = e
                except APIStatusError as e:
                    if e.status_code not in self.RETRYABLE:
                        raise
                    last = e
                    if e.status_code == 429:  # rate limit: wait as long as the provider asks (capped)
                        secs = retry_delay(e, default=self.wait * 5 * (attempt + 1))
                        self.notices.append({"seconds": round(secs), "reason": "Free AI tier is busy (rate limit)"})
                        time.sleep(secs)
                        continue
                secs = self.wait * (attempt + 1)
                self.notices.append({"seconds": round(secs), "reason": f"{model} is overloaded, retrying"})
                time.sleep(secs)
        raise last  # every model was busy

    def chat(self, messages, tools):
        from openai import BadRequestError
        try:
            r = self._create(messages=messages, tools=tools, tool_choice=self.tool_choice, temperature=0)
        except BadRequestError as e:
            if self.tool_choice != "required" or "tool_choice" not in str(e):
                raise
            OpenAICompatible.tool_choice = "auto"  # remember for the rest of this process
            r = self._create(messages=messages, tools=tools, tool_choice="auto", temperature=0)
        m = r.choices[0].message
        calls = []
        for t in m.tool_calls or []:
            c = {"id": t.id, "name": t.function.name, "arguments": t.function.arguments}
            # Gemini 3 attaches a "thought signature" to tool calls (extra_content.google.thought_signature).
            # It must be sent back unchanged in the next request, or Gemini answers 400.
            extra = (t.model_dump(exclude_none=True) or {}).get("extra_content")
            if extra:
                c["extra_content"] = extra
            calls.append(c)
        return {"content": m.content, "tool_calls": calls}


def has_api_key() -> bool:
    return bool(os.environ.get("AID_API_KEY"))


def _args(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}


def source_list(db: SafeDB, tables: list[str]) -> list[dict]:
    tables = [t for t in tables if t not in ("states", "sources")]
    if not tables:
        return []
    names = ", ".join("'" + t.replace("'", "") + "'" for t in tables)
    res = db.query(f"SELECT table_name, title, organisation, url, units FROM sources WHERE table_name IN ({names})")
    return [dict(zip(res.columns, r)) for r in res.rows]


def references(titles: list[str]) -> list[dict]:
    """The knowledge passages the model said it used (only real ones, matched by title)."""
    from app.knowledge import passages
    want = {str(t).strip().lower() for t in titles or []}
    return [{"title": p.title, "source": p.source} for p in passages() if p.title.lower() in want]


def final_event(db: SafeDB, a: dict, started: float) -> dict:
    """Re-run the final SQL ourselves so the chart only shows real database values."""
    table = {"columns": [], "rows": []}
    if (a.get("sql") or "").strip():
        try:
            res = db.query(a["sql"])
            table = {"columns": res.columns, "rows": res.rows, "truncated": res.truncated}
        except Exception as e:  # noqa: BLE001 - shown to the user, not fatal
            table = {"columns": [], "rows": [], "error": str(e)}
    chart = a.get("chart") or {"type": "none"}
    cols = table["columns"]
    if chart.get("type") != "none" and (chart.get("x") not in cols or not all(y in cols for y in chart.get("y", []) or [None])):
        chart = {"type": "none"}  # model referenced columns that don't exist: don't draw a wrong chart
    return {"type": "answer", "answer": a.get("answer", ""), "sql": a.get("sql", ""), "table": table,
            "chart": chart, "sources": source_list(db, a.get("sources", [])), "references": references(a.get("docs", [])),
            "seconds": round(time.time() - started, 1)}


def _chat_with_notices(model: ChatModel, messages: list[dict]) -> Iterator[dict]:
    """Call the model in a worker thread; meanwhile pass on any 'waiting' notices it records,
    so the UI can show a countdown instead of a frozen 'Thinking'."""
    notices = getattr(model, "notices", None)
    seen = len(notices) if notices is not None else 0
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(model.chat, messages, TOOLS)
        while True:
            try:
                reply = fut.result(timeout=0.25)
                break
            except FutureTimeout:
                pass
            finally:
                if notices is not None and len(notices) > seen:
                    for n in notices[seen:]:
                        yield {"notice": n}
                    seen = len(notices)
    yield {"reply": reply}


def friendly_error(e: Exception) -> str:
    code = getattr(e, "status_code", None)
    if code == 429:
        return ("The free AI tier has reached its limit for now. Please try again in a few minutes, "
                "or try one of the example questions (they work instantly).")
    if code in (500, 502, 503, 504):
        return "The AI service is overloaded right now. Please try again in a minute."
    return f"The AI service failed: {e}"


def history_messages(history: list[dict] | None) -> list[dict]:
    """Earlier turns, so follow-ups like 'and in 2023?' work. Only text + SQL are kept (no big tables)."""
    out = []
    for h in (history or [])[-3:]:
        q, a, sql = str(h.get("question", ""))[:500], str(h.get("answer", ""))[:1500], str(h.get("sql", ""))[:2000]
        if q and a:
            out += [{"role": "user", "content": q},
                    {"role": "assistant", "content": f"{a}\n\nSQL used:\n{sql}"}]
    return out


def run_agent(question: str, db: SafeDB, model: ChatModel, history: list[dict] | None = None) -> Iterator[dict]:
    started = time.time()
    yield {"type": "step", "label": "Reading your question" if not history else "Reading your follow-up"}
    messages = [{"role": "system", "content": SYSTEM.format(schema=schema_text(db))},
                *history_messages(history),
                {"role": "user", "content": question}]
    for step in range(MAX_STEPS):
        if step == MAX_STEPS - 2:  # don't let the agent explore forever: make it answer with what it has
            messages.append({"role": "user", "content": "You are almost out of steps. Call final_answer now, "
                             "using the query results you already have."})
        yield {"type": "step", "label": "Thinking"}
        try:
            reply = None
            for item in _chat_with_notices(model, messages):
                if "notice" in item:
                    yield {"type": "wait", **item["notice"]}
                else:
                    reply = item["reply"]
        except Exception as e:  # noqa: BLE001
            yield {"type": "error", "message": friendly_error(e)}
            return
        calls = reply.get("tool_calls") or []
        if not calls:
            messages.append({"role": "assistant", "content": reply.get("content") or ""})
            messages.append({"role": "user", "content": "Use run_sql or final_answer."})
            continue
        messages.append({"role": "assistant", "content": reply.get("content"),
                         "tool_calls": [{"id": c["id"], "type": "function",
                                         "function": {"name": c["name"], "arguments": c["arguments"]
                                                      if isinstance(c["arguments"], str) else json.dumps(c["arguments"])},
                                         **({"extra_content": c["extra_content"]} if c.get("extra_content") else {})}
                                        for c in calls]})
        for c in calls:
            a = _args(c["arguments"])
            if c["name"] == "final_answer":
                yield {"type": "step", "label": "Writing the answer"}
                yield final_event(db, a, started)
                return
            if c["name"] == "search_docs":
                q = str(a.get("query", ""))[:200]
                hits = search_docs(q)
                yield {"type": "docs", "query": q, "titles": [h["title"] for h in hits]}
                out = format_hits(hits)
            elif c["name"] != "run_sql":
                out = f"Unknown tool {c['name']}."
            else:
                sql = a.get("sql", "")
                yield {"type": "sql", "sql": sql, "purpose": a.get("purpose", "")}
                try:
                    res = db.query(sql)
                    yield {"type": "rows", "count": len(res.rows), "columns": res.columns}
                    out = res.preview()
                except (UnsafeQuery, TimeoutError) as e:
                    yield {"type": "sql_error", "message": str(e)}
                    out = f"REJECTED: {e}"
                except Exception as e:  # noqa: BLE001 - DuckDB errors go back to the model to self-correct
                    msg = str(e).split("\n")[0]
                    yield {"type": "sql_error", "message": msg}
                    out = f"ERROR: {msg}\nFix the query and try again."
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
    yield {"type": "error", "message": "I could not finish within the step limit. Try asking more specifically."}
