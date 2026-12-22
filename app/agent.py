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


class EmptyReply(Exception):
    """HTTP 200 but no choices: retried like a busy model."""


class OpenAICompatible:
    """Works with any OpenAI-compatible API: Google Gemini, Groq, OpenAI.

    Configure with env vars:
      AID_API_KEY, AID_BASE_URL, AID_MODEL, AID_FALLBACK_MODELS       (main provider, default Gemini)
      AID_BACKUP_API_KEY, AID_BACKUP_BASE_URL, AID_BACKUP_MODELS      (optional second provider, default Groq)

    Free AI tiers are often busy (503) or rate-limited (429), and each provider has its own quota.
    So every call walks through a list of routes (provider + model) and moves to the next one
    straight away when one is busy; only if all are busy does it wait and try again.
    Once a route has answered, the rest of that question stays on it, because Gemini's
    thought signatures are only valid for the model that made them.
    One instance is created per question."""

    RETRYABLE = (429, 500, 502, 503, 504)
    PASSES = 3

    def __init__(self):
        from openai import OpenAI
        self.routes: list[tuple[str, Any, str]] = []  # (provider, client, model)

        def add(provider: str, key: str | None, base_url: str, models: list[str]):
            if not key:
                return
            client = OpenAI(api_key=key, base_url=base_url, timeout=45, max_retries=0)
            for m in dict.fromkeys(m.strip() for m in models if m.strip()):
                self.routes.append((provider, client, m))

        primary = os.environ.get("AID_MODEL", "gemini-3.8-flash")
        add("gemini" if "google" in os.environ.get("AID_BASE_URL", "googleapis") else "main",
            os.environ["AID_API_KEY"],
            os.environ.get("AID_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
            [primary] + os.environ.get("AID_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.5-flash-lite").split(","))
        add("backup", os.environ.get("AID_BACKUP_API_KEY"),
            os.environ.get("AID_BACKUP_BASE_URL", "https://api.groq.com/openai/v1"),
            os.environ.get("AID_BACKUP_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b").split(","))
        self.pinned: tuple[str, Any, str] | None = None
        self.dead: set[str] = set()  # models that answered 404 (retired / no access)
        self.notices: list[dict] = []  # "waiting"/"switching" messages, shown live in the UI
        self.wait = float(os.environ.get("AID_RETRY_WAIT", "2"))

    @property
    def models(self) -> list[str]:
        return [m for _, _, m in self.routes]

    @property
    def model(self) -> str:
        return (self.pinned or self.routes[0])[2]

    tool_choice = "required"  # force a tool call; some providers only accept "auto"

    def _try_route(self, route, kw: dict, next_model: str | None) -> tuple[Any, float | None]:
        """One model, once. Returns (reply, None), (None, seconds to wait) when it's busy,
        or (None, None) when the model is gone for good. Errors that no retry can fix are raised."""
        from openai import APIConnectionError, APIStatusError, APITimeoutError
        _, client, model = route
        try:
            r = client.chat.completions.create(model=model, **kw)
            if not r.choices:  # some gateways answer 200 with no choices: treat it as busy
                raise EmptyReply(f"{model} returned no choices")
            self.pinned = route
            return r, None
        except (APIConnectionError, APITimeoutError, EmptyReply) as e:
            self._last = e
            return None, self.wait
        except APIStatusError as e:
            self._last = e
            if e.status_code == 404 and not self.pinned:
                # model retired or not available for this key (it happened with gemini-2.5-flash):
                # skip it for good and use the next model right away
                self.dead.add(model)
                if next_model:
                    self.notices.append({"seconds": 0, "reason": f"{model} is not available, switching to {next_model}"})
                return None, None
            if e.status_code not in self.RETRYABLE:
                raise
            return None, retry_delay(e, default=self.wait * 5) if e.status_code == 429 else self.wait

    def _one_pass(self, routes: list, kw: dict) -> tuple[Any, bool, float]:
        """Try every route once. Returns (reply or None, was anything busy, how long to wait)."""
        delay, busy = 0.0, False
        for i, route in enumerate(routes):
            next_model = routes[i + 1][2] if i + 1 < len(routes) else None
            r, d = self._try_route(route, kw, next_model)
            if r is not None:
                return r, busy, delay
            if d is None:
                continue
            busy = True
            delay = max(delay, d) if delay else d
            if next_model:  # another provider/model may still have quota: switch now
                self.notices.append({"seconds": 0, "reason": f"{route[2]} is busy, switching to {next_model}"})
        return None, busy, delay

    def _create(self, **kw):
        self._last: Exception | None = None
        for attempt in range(self.PASSES):
            routes = [self.pinned] if self.pinned else [r for r in self.routes if r[2] not in self.dead]
            if not routes:
                break
            r, busy, delay = self._one_pass(routes, kw)
            if r is not None:
                return r
            if not busy:  # nothing busy, only unavailable models: waiting won't help
                break
            if attempt + 1 < self.PASSES:  # everything was busy: wait, then try the whole list again
                secs = min(30.0, delay * (attempt + 1))
                self.notices.append({"seconds": round(secs), "reason": "All free AI models are busy, waiting"})
                time.sleep(secs)
        raise self._last or RuntimeError("no AI model is available")  # every route stayed busy or unavailable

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
    res = db.query("SELECT table_name, title, organisation, url, units FROM sources "
                   "WHERE list_contains(?, table_name)", params=[tables])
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
    if code == 404:
        return "The configured AI model is not available any more. The site owner needs to update AID_MODEL."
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


def _ask_model(model: ChatModel, messages: list[dict]):
    """Ask the model for its next step. Yields "waiting" events while models are busy; returns the reply."""
    reply = None
    for item in _chat_with_notices(model, messages):
        if "notice" in item:
            yield {"type": "wait", **item["notice"]}
        else:
            reply = item["reply"]
    return reply


def _assistant_message(reply: dict, calls: list[dict]) -> dict:
    """The model's tool calls, written back into the conversation exactly as the API expects them."""
    return {"role": "assistant", "content": reply.get("content"),
            "tool_calls": [{"id": c["id"], "type": "function",
                            "function": {"name": c["name"], "arguments": c["arguments"]
                                         if isinstance(c["arguments"], str) else json.dumps(c["arguments"])},
                            **({"extra_content": c["extra_content"]} if c.get("extra_content") else {})}
                           for c in calls]}


def _run_sql_tool(db: SafeDB, a: dict):
    sql = a.get("sql", "")
    yield {"type": "sql", "sql": sql, "purpose": a.get("purpose", "")}
    try:
        res = db.query(sql)
    except (UnsafeQuery, TimeoutError) as e:
        yield {"type": "sql_error", "message": str(e)}
        return f"REJECTED: {e}"
    except Exception as e:  # noqa: BLE001 - DuckDB errors go back to the model to self-correct
        msg = str(e).split("\n")[0]
        yield {"type": "sql_error", "message": msg}
        return f"ERROR: {msg}\nFix the query and try again."
    yield {"type": "rows", "count": len(res.rows), "columns": res.columns}
    return res.preview()


def _run_tool(db: SafeDB, name: str, a: dict):
    """Run search_docs or run_sql for the model. Yields events for the page; returns the text for the model."""
    if name == "search_docs":
        q = str(a.get("query", ""))[:200]
        hits = search_docs(q)
        yield {"type": "docs", "query": q, "titles": [h["title"] for h in hits]}
        return format_hits(hits)
    if name != "run_sql":
        return f"Unknown tool {name}."
    return (yield from _run_sql_tool(db, a))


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
            reply = yield from _ask_model(model, messages)
        except Exception as e:  # noqa: BLE001
            yield {"type": "error", "message": friendly_error(e)}
            return
        calls = reply.get("tool_calls") or []
        if not calls:
            messages.append({"role": "assistant", "content": reply.get("content") or ""})
            messages.append({"role": "user", "content": "Use run_sql or final_answer."})
            continue
        messages.append(_assistant_message(reply, calls))
        for c in calls:
            a = _args(c["arguments"])
            if c["name"] == "final_answer":
                yield {"type": "step", "label": "Writing the answer"}
                yield final_event(db, a, started)
                return
            out = yield from _run_tool(db, c["name"], a)
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
    yield {"type": "error", "message": "I could not finish within the step limit. Try asking more specifically."}
