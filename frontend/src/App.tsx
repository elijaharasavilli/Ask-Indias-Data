import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ask, getJSON, sendFeedback, type Stats, type AgentEvent, type Example, type Health, type HistoryTurn, type Table } from "./api";
import Explorer, { type TableInfo } from "./Explorer";
import { cell } from "./format";
import Palette from "./Palette";
import { InsightStrip, Showcase, type Insights } from "./Showcase";
import TileMap, { mapColumns } from "./TileMap";

// The chart library is big, so it loads only when the first answer arrives.
const ChartView = lazy(() => import("./ChartView"));

type Answer = Extract<AgentEvent, { type: "answer" }>;
type TraceItem = { kind: "step" | "sql" | "rows" | "warn" | "docs" | "wait"; text: string; detail?: string; until?: number };
type Turn = { id: number; question: string; trace: TraceItem[]; answer: Answer | null; error: string };

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

export default function App() {
  const [examples, setExamples] = useState<Example[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [tables, setTables] = useState<TableInfo[]>([]);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [q, setQ] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [follow, setFollow] = useState("");
  const [busy, setBusy] = useState(false);
  const [palette, setPalette] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const started = useRef(false);

  useEffect(() => {
    getJSON<Example[]>("/api/examples").then(setExamples).catch(() => {});
    getJSON<Health>("/api/health").then(setHealth).catch(() => setHealth({ ok: false, ai: false, model: null }));
    getJSON<TableInfo[]>("/api/tables").then(setTables).catch(() => {});
    getJSON<Insights>("/api/insights").then(setInsights).catch(() => {});
    getJSON<Stats>("/api/stats").then(setStats).catch(() => {});
  }, []);

  /** Ask a question. followUp=true keeps the thread and sends earlier answers as context. */
  const run = useCallback(async (question: string, followUp = false) => {
    const text = question.trim();
    if (text.length < 3) return;
    abort.current?.abort();
    abort.current = new AbortController();
    const history: HistoryTurn[] = followUp
      ? turns.filter((t) => t.answer).map((t) => ({ question: t.question, answer: t.answer!.answer, sql: t.answer!.sql }))
      : [];
    const id = Date.now();
    const turn: Turn = { id, question: text, trace: [], answer: null, error: "" };
    setTurns((ts) => (followUp ? [...ts, turn] : [turn]));
    if (!followUp) {
      setQ(text);
      const url = new URL(window.location.href);
      url.searchParams.set("q", text);
      window.history.replaceState(null, "", url);
    }
    setFollow("");
    setBusy(true);
    setTimeout(() => document.getElementById(`turn-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
    const update = (f: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === id ? f(t) : t)));
    const addTrace = (item: TraceItem) => update((t) => ({ ...t, trace: [...t.trace, item] }));
    try {
      await ask(text, (e) => {
        if (e.type === "step") addTrace({ kind: "step", text: e.label });
        else if (e.type === "docs") addTrace({ kind: "docs", text: `Searched knowledge base: ${e.titles.length} passage${e.titles.length === 1 ? "" : "s"}`, detail: e.titles.join(" · ") || "no match" });
        else if (e.type === "wait") addTrace({ kind: "wait", text: e.reason, until: e.seconds > 0 ? Date.now() + e.seconds * 1000 : undefined })
        else if (e.type === "sql") addTrace({ kind: "sql", text: e.purpose || "Running SQL", detail: e.sql });
        else if (e.type === "rows") addTrace({ kind: "rows", text: `Got ${e.count} row${e.count === 1 ? "" : "s"}` });
        else if (e.type === "sql_error") addTrace({ kind: "warn", text: "Query failed, fixing it", detail: e.message });
        else if (e.type === "error") update((t) => ({ ...t, error: e.message }));
        else if (e.type === "answer") update((t) => ({ ...t, answer: e }));
      }, abort.current.signal, history);
    } catch (err) {
      if ((err as Error).name !== "AbortError") update((t) => ({ ...t, error: (err as Error).message || "Something went wrong." }));
    } finally {
      setBusy(false);
    }
  }, [turns]);

  const askExample = (id: string) => { const e = examples.find((x) => x.id === id); if (e) run(e.question); };

  // Shared link: /?q=... runs that question once the page has loaded.
  useEffect(() => {
    if (started.current || !health) return;
    const shared = new URLSearchParams(window.location.search).get("q");
    if (shared) { started.current = true; run(shared); }
  }, [health, run]);

  // Ctrl/Cmd + K opens the palette, "/" focuses the main input.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); }
      else if (e.key === "/" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); document.getElementById("main-q")?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const totalRows = tables.filter((t) => !["rainfall_state", "sources"].includes(t.table)).reduce((s, t) => s + t.rows, 0);

  return (
    <div className="page">
      <div className="bg-grid" aria-hidden />
      <header className="nav">
        <a className="logo" href="/" aria-label="AID home">
          <svg viewBox="0 0 64 64" width="22" height="22" aria-hidden><path d="M8 50 L24 30 L36 40 L56 14" fill="none" stroke="currentColor" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" /></svg>
          AID
        </a>
        <nav>
          <a href="#data">Data</a>
          <a href="#how">How it works</a>
          <button type="button" className="kbd-btn" onClick={() => setPalette(true)} aria-label="Open search">
            <kbd>{isMac ? "⌘" : "Ctrl"}</kbd><kbd>K</kbd>
          </button>
          <span className={`pill ${health?.ai ? "on" : ""}`} title={health?.model ?? "Example questions work without an AI key"}>
            <i /> {health === null ? "…" : health.ai ? "AI online" : "Demo mode"}
          </span>
        </nav>
      </header>

      <section className="hero">
        <div className="stat left">
          <b><Count to={tables.length ? 7 : 0} /></b><span>official sources</span>
          <b><Count to={36} /></b><span>states &amp; UTs</span>
        </div>
        <div className="stat right">
          <b><Count to={totalRows} /></b><span>clean rows</span>
          <b>2000–25</b><span>years covered</span>
        </div>

        <p className="eyebrow">Official data · plain English · every number checked</p>
        <h1>Ask <em>India's</em> data.</h1>
        <p className="sub">Rice, rainfall, schools, hospitals, vaccination and the Census. An AI agent writes the SQL, runs it on government data, and shows you the answer, the chart and the source.</p>

        <form className="ask" onSubmit={(e) => { e.preventDefault(); run(q); }}>
          <input id="main-q" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500}
            placeholder={health?.ai ? "e.g. Which state grew the most rice in 2019-20?" : "Pick an example below, or type a question"}
            aria-label="Your question" />
          <button type="submit" disabled={busy || q.trim().length < 3}>{busy ? "Thinking…" : "Ask"}<span aria-hidden>↗</span></button>
        </form>

        <div className="chips">
          {examples.slice(0, 4).map((e) => (
            <button key={e.id} type="button" onClick={() => run(e.question)} disabled={busy}>{e.question}</button>
          ))}
          {examples.length > 4 && (
            <button type="button" className="more" onClick={() => setPalette(true)}>+{examples.length - 4} more <kbd>{isMac ? "⌘" : "Ctrl"} K</kbd></button>
          )}
        </div>
        {health && !health.ai && (
          <p className="note">Demo mode: the example questions run live on the real data. Free-form questions need the AI key.</p>
        )}

        <Showcase insights={insights} tests="94 tests" onAsk={askExample} />
      </section>

      <InsightStrip facts={insights?.facts ?? []} onAsk={askExample} />

      {turns.map((turn, i) => {
        const live = busy && i === turns.length - 1;
        return (
          <section key={turn.id} id={`turn-${turn.id}`} className="result">
            <h2 className="asked">{i > 0 && <span className="fu">Follow-up</span>}“{turn.question}”</h2>
            <div className="grid">
              <aside className="card trace" aria-live="polite">
                <h3>Agent steps</h3>
                <ol>
                  {turn.trace.map((t, j) => (
                    <li key={j} className={t.kind}>
                      <i />
                      <div>
                        <span>{t.text}{t.kind === "wait" && t.until && <Countdown until={t.until} />}</span>
                        {t.detail && t.kind === "sql" && <code>{t.detail.split("\n")[0].slice(0, 70)}…</code>}
                        {t.detail && (t.kind === "warn" || t.kind === "docs") && <code>{t.detail.slice(0, 90)}</code>}
                      </div>
                    </li>
                  ))}
                  {live && <li className="step live"><i /><div><span>Working</span></div></li>}
                  {turn.answer && <li className="done"><i /><div><span>Done in {turn.answer.seconds < 1 ? "under a second" : `${turn.answer.seconds}s`}</span></div></li>}
                </ol>
              </aside>
              <div className="main">
                {turn.error && <div className="card error">{turn.error}</div>}
                {!turn.answer && !turn.error && live && <div className="card skeleton"><div /><div /><div /></div>}
                {turn.answer && <AnswerView a={turn.answer} question={turn.question} />}
              </div>
            </div>
          </section>
        );
      })}
      {turns.length > 0 && !busy && turns[turns.length - 1].answer && (
        <form className="ask follow" onSubmit={(e) => { e.preventDefault(); run(follow, true); }}>
          <input value={follow} onChange={(e) => setFollow(e.target.value)} maxLength={500}
            placeholder={health?.ai ? "Ask a follow-up, e.g. “and in 2015-16?” or “show it per person”" : "Follow-ups need the AI key (demo mode)"}
            aria-label="Follow-up question" disabled={!health?.ai} />
          <button type="submit" disabled={!health?.ai || follow.trim().length < 3}>Follow up<span aria-hidden>↗</span></button>
        </form>
      )}

      <section id="how" className="how">
        <p className="eyebrow left">Under the hood</p>
        <h2>How it <em>works</em></h2>
        <div className="steps3">
          <div className="card"><b>01</b><h4>Understand</h4><p>The agent reads your question, the description of every table (columns, units, years) and, when it needs a definition, searches a small knowledge base.</p></div>
          <div className="card"><b>02</b><h4>Query safely</h4><p>It writes SQL and runs it on a read-only database. Only single SELECT queries are allowed, with row and time limits. Errors go back to the agent so it can fix its own query.</p></div>
          <div className="card"><b>03</b><h4>Show the proof</h4><p>The server re-runs the final query itself, so every chart value comes from the data, never from the model's memory. Every answer names its source.</p></div>
        </div>
        <div className="metrics">
          <div><b>4</b><span>layers of SQL safety</span></div>
          <div><b>105</b><span>benchmark questions</span></div>
          <div><b>198</b><span>automated tests</span></div>
          <div><b>0</b><span>numbers from the model's memory</span></div>
        </div>
      </section>

      <section id="data" className="data">
        <p className="eyebrow left">Seven official sources</p>
        <h2>The <em>data</em></h2>
        <Explorer tables={tables} />
        <p className="note">Sources: RBI Handbook of Statistics on Indian States (Ministry of Agriculture, IMD, CBHI data), UDISE+ (Ministry of Education), NFHS-5 via MoSPI, Census of India 2011 (ORGI) and NCRB population projections. Reproduced with acknowledgement for non-commercial, educational use.</p>
      </section>

      <footer>
        <span>Built by Elijah Arasavilli</span>
        {stats && stats.questions >= 20 && <span className="live">{liveLine(stats)}</span>}
        <span>Open data · honest answers · questions are logged without names to improve AID</span>
      </footer>

      <Palette open={palette} onClose={() => setPalette(false)} examples={examples} onAsk={(x) => run(x)} aiOn={!!health?.ai} />
    </div>
  );
}

/** "1,240 questions in the last 30 days · 96% answered · median 6.1s · 92% thumbs up" (only real numbers) */
function liveLine(s: Stats): string {
  const parts = [`${s.questions.toLocaleString("en-IN")} questions in the last ${s.days} days`,
    `${Math.round((100 * s.answered) / s.questions)}% answered`];
  if (s.median_seconds !== null) parts.push(`median ${s.median_seconds}s`);
  const votes = s.thumbs_up + s.thumbs_down;
  if (votes >= 10) parts.push(`${Math.round((100 * s.thumbs_up) / votes)}% thumbs up`);
  return parts.join(" · ");
}

function toCSV(t: Table): string {
  const cell = (v: unknown) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return [t.columns.map(cell).join(","), ...t.rows.map((r) => r.map(cell).join(","))].join("\n");
}

function AnswerView({ a, question }: { a: Answer; question: string }) {
  const canMap = mapColumns(a.table, a.chart.y?.[0]) !== null;
  const [tab, setTab] = useState<"chart" | "map" | "table" | "sql">(a.chart.type !== "none" ? "chart" : canMap ? "map" : "table");
  const [flash, setFlash] = useState("");
  const note = (m: string) => { setFlash(m); setTimeout(() => setFlash(""), 1600); };
  const copy = (text: string, m: string) => navigator.clipboard?.writeText(text).then(() => note(m)).catch(() => note("Copy blocked"));
  const share = () => {
    const url = new URL(window.location.href);
    url.searchParams.set("q", question);
    copy(url.toString(), "Link copied");
  };
  const download = () => {
    const blob = new Blob([toCSV(a.table)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `aid-${question.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 50)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  const hasTable = a.table.columns.length > 0;
  const cite = a.sources.map((s) => s.title).join("; ");
  return (
    <>
      <div className="card answer">
        <h3>Answer {a.mode === "demo" && <small>reviewed example</small>}{a.cached && <small>instant · asked before</small>}</h3>
        <p>{a.answer}</p>
        <div className="actions">
          <button type="button" onClick={() => copy(`${a.answer}${cite ? `\nSource: ${cite}` : ""}`, "Answer copied")}>Copy answer</button>
          <button type="button" onClick={share}>Share link</button>
          {hasTable && <button type="button" onClick={download}>Download CSV</button>}
          {flash && <span className="flash" role="status">{flash}</span>}
          {a.qid && <Vote qid={a.qid} />}
        </div>
      </div>
      {hasTable && (
        <div className="tabs" role="tablist">
          {a.chart.type !== "none" && <button role="tab" aria-selected={tab === "chart"} onClick={() => setTab("chart")}>Chart</button>}
          {canMap && <button role="tab" aria-selected={tab === "map"} onClick={() => setTab("map")}>Map</button>}
          <button role="tab" aria-selected={tab === "table"} onClick={() => setTab("table")}>Table</button>
          <button role="tab" aria-selected={tab === "sql"} onClick={() => setTab("sql")}>SQL</button>
        </div>
      )}
      {tab === "chart" && hasTable && (
        <Suspense fallback={<div className="card skeleton"><div /><div /></div>}>
          <ChartView chart={a.chart} table={a.table} />
        </Suspense>
      )}
      {tab === "map" && <TileMap table={a.table} preferred={a.chart.y?.[0]} title={a.chart.title} />}
      {tab === "table" && hasTable && (
        <div className="card tablewrap">
          {a.table.error ? <p className="err">{a.table.error}</p> : (
            <table>
              <thead><tr>{a.table.columns.map((c) => <th key={c}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
              <tbody>{a.table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{cell(a.table.columns[j], v)}</td>)}</tr>)}</tbody>
            </table>
          )}
        </div>
      )}
      {tab === "sql" && a.sql && (
        <div className="card sql">
          <button className="copy" onClick={() => copy(a.sql, "SQL copied")}>Copy</button>
          <pre><Typed text={a.sql} /></pre>
        </div>
      )}
      {(a.references?.length ?? 0) > 0 && (
        <div className="refs">
          {a.references!.map((r) => (
            <div key={r.title} className="card"><span>Definition</span><b>{r.title}</b><small>{r.source}</small></div>
          ))}
        </div>
      )}
      {a.sources.length > 0 && (
        <div className="sources">
          {a.sources.map((s) => (
            <a key={s.table_name} href={s.url} target="_blank" rel="noreferrer" className="card">
              <span>Source ↗</span><b>{s.title}</b><small>{s.organisation} · {s.units}</small>
            </a>
          ))}
        </div>
      )}
    </>
  );
}

/** Thumbs up/down under an answer. A thumbs down asks what was wrong (optional). */
function Vote({ qid }: { qid: string }) {
  const [state, setState] = useState<"idle" | "note" | "sent" | "error">("idle");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState("");
  const send = async (vote: "up" | "down", text = "") => {
    try {
      await sendFeedback(qid, vote, text);
      setState("sent");
    } catch (e) {
      setMsg((e as Error).message);
      setState("error");
    }
  };
  if (state === "sent") return <span className="vote flash" role="status">Thanks for the feedback</span>;
  if (state === "error") return <span className="vote err" role="status">{msg}</span>;
  if (state === "note")
    return (
      <form className="vote note" onSubmit={(e) => { e.preventDefault(); send("down", note.trim()); }}>
        <input autoFocus maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What was wrong? (optional)" aria-label="What was wrong" />
        <button type="submit">Send</button>
      </form>
    );
  return (
    <span className="vote">
      <span className="vote-q">Right answer?</span>
      <button type="button" aria-label="Yes, the answer is right" onClick={() => send("up")}>👍</button>
      <button type="button" aria-label="No, the answer is wrong" onClick={() => setState("note")}>👎</button>
    </span>
  );
}

/** "waiting 18s" that counts down live, so a rate-limit pause never looks frozen. */
function Countdown({ until }: { until: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, []);
  const left = Math.max(0, Math.ceil((until - now) / 1000));
  return <em className="cd">{left > 0 ? ` · waiting ${left}s` : " · retrying"}</em>;
}

/** Number that counts up once when it first appears. */
function Count({ to }: { to: number }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!to) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(to); return; }
    const t0 = performance.now();
    let raf = 0;
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / 900);
      setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{n.toLocaleString("en-IN")}</>;
}

/** SQL that types itself out (fast, and skipped for reduced motion). */
function Typed({ text }: { text: string }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(text.length); return; }
    setN(0);
    const step = Math.max(2, Math.ceil(text.length / 60));
    const id = setInterval(() => setN((v) => { if (v >= text.length) { clearInterval(id); return v; } return v + step; }), 16);
    return () => clearInterval(id);
  }, [text]);
  return <>{text.slice(0, n)}<span className="caret" /></>;
}
