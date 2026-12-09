import { useState } from "react";
import { getJSON, type Table } from "./api";
import { cell } from "./format";

export type TableInfo = { table: string; rows: number; columns: string[]; description: string };

const LABEL: Record<string, string> = {
  rice_production: "Rice production", rainfall: "Rainfall", education: "Schools (UDISE+)", hospital_beds: "Hospital beds",
  vaccination: "Child vaccination", census_2011: "Census 2011", population_2022: "Population 2022", states: "States & UTs",
};

/** Browse every table: what it means, its columns and a few real rows. */
export default function Explorer({ tables }: { tables: TableInfo[] }) {
  const order = Object.keys(LABEL);
  const list = tables.filter((t) => LABEL[t.table]).sort((a, b) => order.indexOf(a.table) - order.indexOf(b.table));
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
          <div key={t.table} className={`card ex ${isOpen ? "open" : ""}`}>
            <button type="button" className="ex-head" onClick={() => toggle(t.table)} aria-expanded={isOpen}>
              <div>
                <b>{LABEL[t.table]}</b>
                <code>{t.table}</code>
              </div>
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
