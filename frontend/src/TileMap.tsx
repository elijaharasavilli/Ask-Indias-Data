import { useState } from "react";
import type { Table } from "./api";

// Tile-grid map: one square per state/UT, placed roughly where it is in India.
// (A tile map avoids drawing official borders and keeps small states visible.)
const TILES: [string, string, number, number][] = [
  // [code, name, column, row]
  ["JK", "Jammu and Kashmir", 2, 0], ["LA", "Ladakh", 3, 0],
  ["PB", "Punjab", 2, 1], ["HP", "Himachal Pradesh", 3, 1],
  ["CH", "Chandigarh", 2, 2], ["HR", "Haryana", 3, 2], ["UT", "Uttarakhand", 4, 2], ["AR", "Arunachal Pradesh", 8, 2],
  ["RJ", "Rajasthan", 2, 3], ["DL", "Delhi", 3, 3], ["UP", "Uttar Pradesh", 4, 3], ["BR", "Bihar", 5, 3],
  ["SK", "Sikkim", 6, 3], ["AS", "Assam", 7, 3], ["NL", "Nagaland", 8, 3],
  ["GJ", "Gujarat", 1, 4], ["MP", "Madhya Pradesh", 3, 4], ["CT", "Chhattisgarh", 4, 4], ["JH", "Jharkhand", 5, 4],
  ["WB", "West Bengal", 6, 4], ["ML", "Meghalaya", 7, 4], ["MN", "Manipur", 8, 4],
  ["DH", "Dadra and Nagar Haveli and Daman and Diu", 1, 5], ["MH", "Maharashtra", 2, 5], ["TG", "Telangana", 3, 5],
  ["OR", "Odisha", 5, 5], ["TR", "Tripura", 7, 5], ["MZ", "Mizoram", 8, 5],
  ["GA", "Goa", 2, 6], ["KA", "Karnataka", 3, 6], ["AP", "Andhra Pradesh", 4, 6],
  ["LD", "Lakshadweep", 1, 7], ["KL", "Kerala", 3, 7], ["TN", "Tamil Nadu", 4, 7], ["PY", "Puducherry", 5, 7],
  ["AN", "Andaman and Nicobar Islands", 7, 7],
];

const key = (s: unknown) => String(s).toLowerCase().replace(/&/g, "and").replace(/[^a-z]/g, "");
const LOOKUP = new Map<string, string>();
for (const [code, name] of TILES) { LOOKUP.set(key(name), code); LOOKUP.set(key(code), code); }

/** Which column holds states, and which number to colour by. null if this result is not per-state. */
export function mapColumns(table: Table, preferred?: string): { state: number; value: number } | null {
  if (table.rows.length < 5) return null;
  const state = table.columns.findIndex((_, i) => table.rows.filter((r) => LOOKUP.has(key(r[i]))).length >= Math.min(5, table.rows.length));
  if (state < 0) return null;
  const numeric = (i: number) => i !== state && table.rows.every((r) => r[i] === null || typeof r[i] === "number");
  const pref = preferred ? table.columns.indexOf(preferred) : -1;
  const value = pref >= 0 && numeric(pref) ? pref : table.columns.findIndex((_, i) => numeric(i));
  return value < 0 ? null : { state, value };
}

const fmt = (v: number) => (Math.abs(v) >= 1000 ? v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) : String(+v.toFixed(2)));

export default function TileMap({ table, preferred, title }: { table: Table; preferred?: string; title?: string }) {
  const cols = mapColumns(table, preferred);
  const [hover, setHover] = useState<string | null>(null);
  if (!cols) return null;
  const values = new Map<string, number>();
  for (const r of table.rows) {
    const code = LOOKUP.get(key(r[cols.state]));
    const v = r[cols.value];
    if (code && typeof v === "number") values.set(code, v);
  }
  const nums = [...values.values()];
  const min = Math.min(...nums), max = Math.max(...nums);
  const t = (v: number) => (max === min ? 1 : (v - min) / (max - min));
  const metric = table.columns[cols.value].replace(/_/g, " ");
  const hovered = hover ? TILES.find((x) => x[0] === hover) : null;

  return (
    <figure className="card tilemap">
      <figcaption>{title ?? metric} <span>· tile map, one square per state</span></figcaption>
      <div className="tm-wrap">
        <svg viewBox="0 0 9 8" role="img" aria-label={`Map of ${metric} by state`}>
          {TILES.map(([code, name, c, r], i) => {
            const v = values.get(code);
            const has = v !== undefined;
            return (
              <g key={code} transform={`translate(${c} ${r})`} onMouseEnter={() => setHover(code)} onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(code)} onBlur={() => setHover(null)} tabIndex={0}
                aria-label={`${name}: ${has ? fmt(v) : "no data"}`} style={{ animationDelay: `${i * 18}ms` }} className="tm-tile">
                <rect x={0.05} y={0.05} width={0.9} height={0.9} rx={0.14}
                  fill={has ? `rgba(198,244,50,${0.12 + 0.88 * t(v)})` : "transparent"}
                  stroke={hover === code ? "#fff" : has ? "rgba(198,244,50,0.25)" : "rgba(255,255,255,0.12)"}
                  strokeWidth={hover === code ? 0.05 : 0.02} strokeDasharray={has ? undefined : "0.06 0.06"} />
                <text x={0.5} y={0.58} textAnchor="middle" fontSize={0.26}
                  fill={has && t(v) > 0.55 ? "#0b0b0c" : "rgba(255,255,255,0.7)"}>{code}</text>
              </g>
            );
          })}
        </svg>
        <div className="tm-side">
          <div className="tm-read">
            {hovered ? (<><b>{hovered[1]}</b><span>{values.has(hovered[0]) ? `${fmt(values.get(hovered[0])!)} ${metric}` : "no data"}</span></>)
              : (<><b>Hover a state</b><span>{values.size} states with data</span></>)}
          </div>
          <div className="tm-legend">
            <div className="bar" />
            <div className="ends"><span>{fmt(min)}</span><span>{fmt(max)}</span></div>
            <small>Dashed squares: no data for this question.</small>
          </div>
        </div>
      </div>
    </figure>
  );
}
