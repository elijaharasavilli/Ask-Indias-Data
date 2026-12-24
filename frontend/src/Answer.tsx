import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { sendFeedback, type AgentEvent, type Table } from "./api";
import { cell } from "./format";
import TileMap, { mapColumns } from "./TileMap";
import { dataNumbers, splitNumbers } from "./towers";

// The chart library is big, so it loads only when the first answer arrives.
const ChartView = lazy(() => import("./ChartView"));

export type Answer = Extract<AgentEvent, { type: "answer" }>;
export type TraceItem = { kind: "step" | "sql" | "rows" | "warn" | "docs" | "wait"; text: string; detail?: string; until?: number };

/** The agent's steps, live while it works. */
export function Trace({ items, live, seconds }: { items: TraceItem[]; live: boolean; seconds: number | null }) {
  return (
    <aside className="card trace" aria-live="polite">
      <h3>Agent steps</h3>
      <ol>
        {items.map((t, j) => (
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
        {seconds !== null && <li className="done"><i /><div><span>Done in {seconds < 1 ? "under a second" : `${seconds}s`}</span></div></li>}
      </ol>
    </aside>
  );
}

function toCSV(t: Table): string {
  const cell = (v: unknown) => { const s = v === null || v === undefined ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return [t.columns.map(cell).join(","), ...t.rows.map((r) => r.map(cell).join(","))].join("\n");
}

export function AnswerView({ a, question }: { a: Answer; question: string }) {
  const lit = useMemo(() => dataNumbers(a.table.columns, a.table.rows), [a.table]);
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
        <h3>Answer {a.mode === "demo" && <small>{a.brief ? "reviewed queries" : "reviewed example"}</small>}{a.cached && <small>instant · asked before</small>}</h3>
        <p className={a.answer.length > 420 ? "long" : ""}>{splitNumbers(a.answer, lit).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : p.text))}</p>
        <div className="actions">
          {a.brief && <a className="open" href={`/?brief=${a.brief}`}>Open the full brief</a>}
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

const Thumb = ({ down }: { down?: boolean }) => (
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden style={down ? { transform: "rotate(180deg)" } : undefined}>
    <path d="M7 11v9H3v-9zM7 11l4-8c1.7 0 3 1.3 3 3v3h5.500c1.300 0 2.200 1.200 1.900 2.400l-1.700 7c-.2.900-1 1.600-1.900 1.600H7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
  </svg>
);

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
      <button type="button" aria-label="Yes, the answer is right" onClick={() => send("up")}><Thumb /></button>
      <button type="button" aria-label="No, the answer is wrong" onClick={() => setState("note")}><Thumb down /></button>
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
