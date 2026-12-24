import { useEffect, useMemo, useState } from "react";
import { getJSON, type Table } from "./api";
import { cell } from "./format";

type Q = { id: string; set: string; question: string; kind: string; refuse: boolean };
type Score = { id: string; name: string; questions: number; correct: number; date: string };
type Overview = { scoreboard: { model: string; sets: Score[] }; questions: Q[] };
type Truth = Q & { sql: string; note: string; words: string[]; table: Table | null };

const KIND: Record<string, string> = { refuse: "trap", rag: "knowledge" };
const nice = (k: string) => (KIND[k] ?? k).replace(/-/g, " ");

function Row({ q }: { q: Q }) {
  const [open, setOpen] = useState(false);
  const [t, setT] = useState<Truth | null>(null);
  const [failed, setFailed] = useState(false);
  const toggle = () => {
    setOpen((o) => !o);
    if (!t) getJSON<Truth>(`/api/tests/${encodeURIComponent(q.id)}`).then(setT).catch(() => setFailed(true));
  };
  return (
    <li className={open ? "open" : ""}>
      <button type="button" onClick={toggle} aria-expanded={open}><span>{q.question}</span><small>{nice(q.kind)}</small></button>
      {open && (
        <div className="truth">
          {failed && <p>The server did not answer. Try again in a minute.</p>}
          {t?.refuse && <p>The data can't answer this one. The right answer is to say so, and not to guess.</p>}
          {!!t?.words.length && <p>This one asks for a definition from AID's knowledge base. The answer must contain: {t.words.join(", ")}.</p>}
          {t?.note && <p>{t.note}</p>}
          {t?.table && (
            <>
              <h3>The right answer, from the database now</h3>
              <div className="tablewrap"><table>
                <thead><tr>{t.table.columns.map((c) => <th key={c}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
                <tbody>{t.table.rows.slice(0, 12).map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{cell(t.table!.columns[j], v)}</td>)}</tr>)}</tbody>
              </table></div>
              {t.table.rows.length > 12 && <p>and {t.table.rows.length - 12} more rows</p>}
              <h3>The query, checked by hand</h3><pre>{t.sql}</pre>
            </>
          )}
          <a className="try" href={`/?q=${encodeURIComponent(q.question)}`}>Ask AID this question and compare</a>
        </div>
      )}
    </li>
  );
}

export default function Tests() {
  const [d, setD] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);
  const [kind, setKind] = useState("");
  const [set, setSet] = useState("");
  useEffect(() => { document.title = "The test questions | AID"; getJSON<Overview>("/api/tests").then(setD).catch(() => setFailed(true)); }, []);
  const kinds = useMemo(() => [...new Set((d?.questions ?? []).map((q) => q.kind))].sort(), [d]);
  if (failed) return <main className="wrap tests"><p className="card error">The questions did not load. Please open the page again.</p></main>;
  if (!d) return <main className="wrap tests"><div className="card skeleton"><div /><div /><div /></div></main>;
  const shown = d.questions.filter((q) => (!kind || q.kind === kind) && (!set || q.set === set));
  return (
    <main className="wrap tests">
      <h1>Don't trust it. <em>Test it.</em></h1>
      <p className="lead">These are all the questions AID is tested with. Open one to see the right answer and the query behind it, then ask AID the same thing.</p>
      <div className="scores">
        {d.scoreboard.sets.map((s) => (
          <div key={s.id} className="card"><b>{s.correct}<small>of {s.questions} right</small></b><p>{s.name}</p><span>Tested on {s.date}</span></div>
        ))}
      </div>
      <p className="note">Model: {d.scoreboard.model}. An answer counts only if its table has the same values as the checked query. An AI can still be wrong on a question that is not on this list.</p>
      <div className="pickers">
        <label>Set <select value={set} onChange={(e) => setSet(e.target.value)}><option value="">All</option>{d.scoreboard.sets.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label>Kind <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All</option>{kinds.map((k) => <option key={k} value={k}>{nice(k)}</option>)}</select></label>
        <span>{shown.length} questions</span>
      </div>
      <ul className="qs">{shown.map((q) => <Row key={q.id} q={q} />)}</ul>
    </main>
  );
}
