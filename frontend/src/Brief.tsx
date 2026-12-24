import { useEffect, useState } from "react";
import { getJSON, type Source } from "./api";

type Line = { id: string; group: string; label: string; unit: string; period: string; better: "high" | "low" | "none"; source: string; sql: string;
  note: string; of: number; value: number | null; text: string; rank?: number; middle?: string; position?: number[]; place?: string };
type Series = { id: string; title: string; source: string; points: [string, number][]; text: string };
type BriefData = { id: string; name: string; lines: Line[]; charts: Series[]; strong: string[]; weak: string[]; sources: Source[] };
type State = { id: string; name: string };

const useStates = () => {
  const [states, setStates] = useState<State[]>([]);
  useEffect(() => { getJSON<State[]>("/api/brief").then(setStates).catch(() => {}); }, []);
  return states;
};

/** Every state as a small line, this one as a thick line. The better side is always on the right. */
function Strip({ line }: { line: Line }) {
  const all = line.position ?? [];
  const lo = all[0], hi = all[all.length - 1];
  const at = (v: number) => { const p = hi === lo ? 0.5 : (v - lo) / (hi - lo); return 3 + 194 * (line.better === "low" ? 1 - p : p); };
  return (
    <svg className="strip-all" viewBox="0 0 200 22" preserveAspectRatio="none" role="img" aria-label={`Rank ${line.rank} of ${line.of}`}>
      {all.map((v, i) => <path key={i} d={`M${at(v).toFixed(1)} 6V16`} />)}
      <path className="me" d={`M${at(line.value!).toFixed(1)} 1V21`} />
    </svg>
  );
}

function Trend({ s }: { s: Series }) {
  const v = s.points.map((p) => p[1]);
  const hi = Math.max(...v), W = 300, H = 92;
  const xy = v.map((y, i) => `${(4 + (i / (v.length - 1)) * (W - 8)).toFixed(1)} ${(H - 6 - (y / (hi || 1)) * (H - 14)).toFixed(1)}`);
  return (
    <figure>
      <figcaption>{s.title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${s.title}. ${s.text}`}>
        <path className="base" d={`M4 ${H - 6}H${W - 4}`} />
        <path className="line" d={`M${xy.join("L")}`} />
        <circle cx={xy[xy.length - 1].split(" ")[0]} cy={xy[xy.length - 1].split(" ")[1]} r="4" />
      </svg>
      <div className="years"><span>{s.points[0][0]}</span><span>{s.points[s.points.length - 1][0]}</span></div>
      <p>{s.text}</p>
    </figure>
  );
}

export default function Brief({ id }: { id: string }) {
  const [b, setB] = useState<BriefData | null>(null);
  const [error, setError] = useState(false);
  const [sql, setSql] = useState(false);
  const states = useStates();
  useEffect(() => { getJSON<BriefData>(`/api/brief/${encodeURIComponent(id)}`).then((d) => { setB(d); document.title = `${d.name} in one page | AID`; }).catch(() => setError(true)); }, [id]);
  if (error) return <main className="wrap brief-wrap"><p className="card error">There is no state with the code “{id}”. <a href="/">Go to the start page</a></p></main>;
  if (!b) return <main className="wrap brief-wrap"><div className="card skeleton"><div /><div /><div /></div></main>;
  const groups = [...new Set(b.lines.map((l) => l.group))];
  return (
    <main className="wrap brief-wrap">
      <div className="brief-bar">
        <label>State <select value={b.id} onChange={(e) => { window.location.href = `/?brief=${e.target.value}`; }}>
          {(states.length ? states : [{ id: b.id, name: b.name }]).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <button type="button" onClick={() => setSql((x) => !x)} aria-pressed={sql}>{sql ? "Hide the queries" : "Show the queries"}</button>
        <button type="button" className="go" onClick={() => window.print()}>Print or save as PDF</button>
      </div>
      <article className="sheet">
        <header><h1>{b.name}</h1><p>One page from India's official open data. Every number is a query on the source table. No AI wrote any of it.</p></header>
        {(b.strong.length > 0 || b.weak.length > 0) && (
          <div className="points">
            {b.strong.length > 0 && <div><h2>Doing well</h2><ul>{b.strong.map((x) => <li key={x}>{x}</li>)}</ul></div>}
            {b.weak.length > 0 && <div><h2>Needs attention</h2><ul>{b.weak.map((x) => <li key={x}>{x}</li>)}</ul></div>}
          </div>
        )}
        {groups.map((g) => (
          <section key={g}>
            <h2>{g}</h2>
            {b.lines.filter((l) => l.group === g).map((l) => (
              <div className="bline" key={l.id}>
                <div className="bwhat"><b>{l.label}</b><small>{l.period}{l.note && `. ${l.note}`}</small></div>
                <div className={`bval ${l.value === null ? "none" : ""}`}>{l.text}{l.value !== null && l.unit && <small>{l.unit}</small>}</div>
                {l.value !== null ? <div className="bwhere"><Strip line={l} /><small>{l.place} of {l.of}, middle state {l.middle}</small></div> : <div />}
                {sql && <pre>{l.sql}</pre>}
              </div>
            ))}
          </section>
        ))}
        {b.charts.length > 0 && <div className="trends">{b.charts.map((s) => <Trend key={s.id} s={s} />)}</div>}
        <footer>
          <p>In the small strips each line is one state, the thick one is {b.name}. The middle state has half of the states above it and half below.</p>
          <ul>{b.sources.map((s) => <li key={s.table_name}><a href={s.url} target="_blank" rel="noreferrer">{s.title}</a>, {s.organisation}</li>)}</ul>
        </footer>
      </article>
    </main>
  );
}

/** On the start page: choose a state, get its page. */
export function BriefPicker() {
  const states = useStates();
  const [id, setId] = useState("OR");
  if (!states.length) return null;
  return (
    <section className="wrap pick">
      <div><h2 className="big">One state,<br /><em>one page</em></h2>
        <p>People, health, schools, farming and rain, with the rank among all states and a source for every number. It takes no AI, so there is nothing to make up.</p></div>
      <form className="card" onSubmit={(e) => { e.preventDefault(); window.location.href = `/?brief=${id}`; }}>
        <label htmlFor="pick-state">Choose a state</label>
        <select id="pick-state" value={id} onChange={(e) => setId(e.target.value)}>{states.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <button type="submit">Open the page</button>
      </form>
    </section>
  );
}
