import { useState } from "react";
import { getJSON, type Table } from "./api";
import { cell } from "./format";
import Reveal from "./Reveal";
import { usePhone } from "./useScreen";

/** One dot per real row in the table, on the same scale for every table. */
function Dots({ n, most, high, id }: { n: number; most: number; high: number; id: string }) {
  const full = Math.floor(n / high), rest = n % high, cols = Math.ceil(n / high);
  return (
    <svg className="dots" viewBox={`0 0 ${cols * 7} ${high * 7}`} style={{ width: `${(100 * cols) / Math.ceil(most / high)}%` }} aria-hidden>
      <defs><pattern id={`dots-${id}`} width="7" height="7" patternUnits="userSpaceOnUse"><rect width="4.4" height="4.4" fill="#c6f432" /></pattern></defs>
      <rect width={full * 7} height={high * 7} fill={`url(#dots-${id})`} />
      {rest > 0 && <rect x={full * 7} width="7" height={rest * 7} fill={`url(#dots-${id})`} />}
    </svg>
  );
}

export type TableInfo = { table: string; rows: number; columns: string[]; description: string };

const LABEL: Record<string, string> = {
  rice_production: "Rice production", rainfall: "Rainfall", education: "Schools (UDISE+)", hospital_beds: "Hospital beds",
  vaccination: "Child vaccination", census_2011: "Census 2011", population_2022: "Population 2022", states: "States & UTs",
};

/** Browse every table: what it means, its columns and a few real rows. */
export default function Explorer({ tables }: { tables: TableInfo[] }) {
  const order = Object.keys(LABEL);
  const list = tables.filter((t) => LABEL[t.table]).sort((a, b) => order.indexOf(a.table) - order.indexOf(b.table));
  const phone = usePhone();
  const most = Math.max(1, ...list.map((t) => t.rows));
  const [open, setOpen] = useState<string | null>(null);
  const [sample, setSample] = useState<Record<string, Table>>({});

  async function toggle(name: string) {
    setOpen((o) => (o === name ? null : name));
    if (!sample[name]) {
      try { const s = await getJSON<Table>(`/api/tables/${name}/sample`); setSample((x) => ({ ...x, [name]: s })); } catch { /* shown as empty */ }
    }
  }

  return (
    <div className="explorer">
      {list.map((t) => {
        const isOpen = open === t.table;
        const s = sample[t.table];
        return (
          <div key={t.table} className={`ex ${isOpen ? "open" : ""}`}>
            <button type="button" className="ex-head" onClick={() => toggle(t.table)} aria-expanded={isOpen}>
              <div className="ex-name">
                <b>{LABEL[t.table]}</b>
                <code>{t.table}</code>
              </div>
              <Reveal kind="fill" className="ex-dots"><Dots n={t.rows} most={most} high={phone ? 10 : 8} id={t.table} /></Reveal>
              <span className="ex-n">{t.rows.toLocaleString("en-IN")}<small>rows</small></span>
              <i className="chev" aria-hidden>+</i>
            </button>
            {isOpen && (
              <div className="ex-body">
                <p>{t.description}</p>
                <div className="ex-cols">{t.columns.map((c) => <code key={c}>{c}</code>)}</div>
                {s ? (
                  <div className="tablewrap mini">
                    <table>
                      <thead><tr>{s.columns.map((c) => <th key={c}>{c.replace(/_/g, " ")}</th>)}</tr></thead>
                      <tbody>{s.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{cell(s.columns[j], v)}</td>)}</tr>)}</tbody>
                    </table>
                  </div>
                ) : <div className="skeleton"><div /><div /></div>}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
