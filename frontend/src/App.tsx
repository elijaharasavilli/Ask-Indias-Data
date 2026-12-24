import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ask, getJSON, type Stats, type Example, type Health, type HistoryTurn } from "./api";
import { AnswerView, Trace, type Answer, type TraceItem } from "./Answer";
import Explorer, { type TableInfo } from "./Explorer";
import Hero from "./Hero";
import HowItWorks from "./HowItWorks";
import Palette from "./Palette";
import Brief, { BriefPicker } from "./Brief";
import Tests from "./Tests";
import Switches from "./Switches";
import { InsightStrip, type Insights } from "./Showcase";

type Turn = { id: number; question: string; trace: TraceItem[]; answer: Answer | null; error: string };

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/** Four pages, one address each: the site, one state on one sheet (?brief=OR), the test questions (?tests) and the AI calls (?switches). */
export default function App() {
  const params = new URLSearchParams(window.location.search);
  const state = params.get("brief");
  if (state) return <Page><Brief id={state} /></Page>;
  if (params.has("tests")) return <Page><Tests /></Page>;
  if (params.has("switches")) return <Page><Switches /></Page>;
  return <Home />;
}

const Logo = () => (
  <a className="logo" href="/" aria-label="AID home">
    <svg viewBox="0 0 64 64" width="25" height="25" aria-hidden><path d="M8 50 L24 30 L36 40 L56 14" fill="none" stroke="currentColor" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" /></svg>
    AID
  </a>
);

function Page({ children }: { children: ReactNode }) {
  return (
    <div className="page">
      <div className="bg-grid" aria-hidden />
      <header className="nav wrap"><Logo /><nav><a href="/">Ask a question</a><a href="/?tests">Tests</a><a href="/?switches">AI calls</a></nav></header>
      {children}
    </div>
  );
}

function Home() {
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
  const last = turns[turns.length - 1];

  return (
    <div className="page">
      <div className="bg-grid" aria-hidden />
      <header className="nav wrap">
        <Logo />
        <nav>
          <a href="#data">Data</a>
          <a href="#how">How it works</a>
          <a href="/?tests">Tests</a>
          <button type="button" className="kbd-btn" onClick={() => setPalette(true)} aria-label="Open search">
            <kbd>{isMac ? "⌘" : "Ctrl"}</kbd><kbd>K</kbd>
          </button>
          <span className={`pill ${health?.ai ? "on" : ""}`} title={health?.model ?? "Example questions work without an AI key"}>
            <i /> {health === null ? "…" : health.ai ? "AI online" : "Demo mode"}
          </span>
        </nav>
      </header>

      <Hero health={health} examples={examples} insights={insights} totalRows={totalRows} sources={tables.length ? 7 : 0}
        q={q} setQ={setQ} busy={busy} cmd={isMac ? "⌘" : "Ctrl"} onAsk={(x) => run(x)} onExample={askExample} onMore={() => setPalette(true)} />

      <InsightStrip facts={insights?.facts ?? []} onAsk={askExample} />

      {turns.map((turn, i) => {
        const live = busy && i === turns.length - 1;
        return (
          <section key={turn.id} id={`turn-${turn.id}`} className="result wrap">
            <h2 className={`asked ${turn.question.length > 90 ? "long" : ""}`}>{i > 0 && <span className="fu">Follow-up</span>}“{turn.question}”</h2>
            <div className="grid">
              <Trace items={turn.trace} live={live} seconds={turn.answer ? turn.answer.seconds : null} />
              <div className="main">
                {turn.error && <div className="card error">{turn.error}</div>}
                {!turn.answer && !turn.error && live && <div className="card skeleton"><div /><div /><div /></div>}
                {turn.answer && <AnswerView a={turn.answer} question={turn.question} />}
              </div>
            </div>
          </section>
        );
      })}
      {last?.answer && !busy && (
        <div className="wrap">
          <form className="ask follow" onSubmit={(e) => { e.preventDefault(); run(follow, true); }}>
            <input value={follow} onChange={(e) => setFollow(e.target.value)} maxLength={500}
              placeholder={health?.ai ? "Ask a follow-up, e.g. “and in 2015-16?” or “show it per person”" : "Follow-ups need the AI key (demo mode)"}
              aria-label="Follow-up question" disabled={!health?.ai} />
            <button type="submit" disabled={!health?.ai || follow.trim().length < 3}>Follow up<span aria-hidden>↗</span></button>
          </form>
        </div>
      )}

      <BriefPicker />

      <HowItWorks />

      <section id="data" className="data wrap">
        <p className="eyebrow">Seven official sources</p>
        <h2 className="big">The <em>data</em></h2>
        <Explorer tables={tables} />
        <p className="note">Sources: RBI Handbook of Statistics on Indian States (Ministry of Agriculture, IMD, CBHI data), UDISE+ (Ministry of Education), NFHS-5 via MoSPI, Census of India 2011 (ORGI) and NCRB population projections. Reproduced with acknowledgement for non-commercial, educational use.</p>
      </section>

      <footer>
        <svg viewBox="0 0 1440 520" preserveAspectRatio="none" aria-hidden><path d="M0 330L450 130L790 238L1440 10V520H0Z" fill="#c6f432" /></svg>
        <div className="wrap">
          <span>Built by Elijah Arasavilli</span>
          {stats && stats.questions >= 20 && <span className="live">{liveLine(stats)}</span>}
          <span>Open data · honest answers · questions are logged without names to improve AID</span>
        </div>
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
