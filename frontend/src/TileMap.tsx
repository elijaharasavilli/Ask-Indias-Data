import { useMemo, useState } from "react";
import type { Table } from "./api";
import TowerMap, { LayerKey } from "./TowerMap";
import { TILES, layerLabel, niceUnit, stateCode, type View } from "./towers";
import { usePhone } from "./useScreen";

/** Which column holds states, and which number to colour by. null if this result is not per-state. */
export function mapColumns(table: Table, preferred?: string): { state: number; value: number } | null {
  if (table.rows.length < 5) return null;
  const state = table.columns.findIndex((_, i) => table.rows.filter((r) => stateCode(r[i])).length >= Math.min(5, table.rows.length));
  if (state < 0) return null;
  const numeric = (i: number) => i !== state && table.rows.every((r) => r[i] === null || typeof r[i] === "number");
  const pref = preferred ? table.columns.indexOf(preferred) : -1;
  const value = pref >= 0 && numeric(pref) ? pref : table.columns.findIndex((_, i) => numeric(i));
  return value < 0 ? null : { state, value };
}

const fmt = (v: number) => (Math.abs(v) >= 1000 ? v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) : String(+v.toFixed(2)));

// A high camera, so towers in front never hide the states behind them.
const LAPTOP: View = { w: 1012, h: 760, cx: 545, cy: 392, scale: 97, yaw: 11, pitch: 58, dist: 26, layer: 0.092, gap: 0.3 };
const PHONE: View = { w: 354, h: 370, cx: 180, cy: 186, scale: 36.5, yaw: 8, pitch: 61, dist: 30, layer: 0.09, gap: 0.3 };

/** The answer as a 3D map. It opens on the first row, because the query's own order puts the answer first. */
export default function TileMap({ table, preferred, title }: { table: Table; preferred?: string; title?: string }) {
  const phone = usePhone();
  const cols = useMemo(() => mapColumns(table, preferred), [table, preferred]);
  const values = useMemo(() => {
    const m = new Map<string, number>();
    if (cols) for (const r of table.rows) {
      const code = stateCode(r[cols.state]), v = r[cols.value];
      if (code && typeof v === "number") m.set(code, v);
    }
    return m;
  }, [table, cols]);
  const [picked, setPicked] = useState<string | null>(() => [...values.keys()][0] ?? null);
  if (!cols || !values.size) return null;

  const nums = [...values.values()], min = Math.min(...nums), max = Math.max(...nums);
  const column = table.columns[cols.value], metric = column.replace(/_/g, " ").replace(/^pct /, "% ");
  const flat = min < 0;
  const unit = niceUnit(max, 15);
  const name = TILES.find((t) => t[0] === picked)?.[1];
  const v = picked ? values.get(picked) : undefined;
  const big = v === undefined ? "–" : fmt(v);

  return (
    <figure className="card tilemap">
      <figcaption>{title ?? metric} <span>· tile map, one square per state</span></figcaption>
      <div className="tm-read">
        <b>{name}</b>
        <strong className={big.length > 6 ? "long" : ""}>{big}</strong>
        <span>{v === undefined ? "no data" : metric}</span>
      </div>
      <TowerMap values={values} unit={unit} view={phone ? PHONE : LAPTOP} flat={flat} emptyCodes selected={picked} onSelect={setPicked}
        label={`Map of ${metric} by state`} describe={(_, n, x) => `${n}: ${x === null ? "no data" : `${fmt(x)} ${metric}`}`} />
      <div className="tm-legend">
        <div>
          {!flat && <LayerKey>{layerLabel(unit, column)}</LayerKey>}
          {values.size < TILES.length && <small>{values.size} states with data. Dashed squares: no data for this question.</small>}
        </div>
        <div className="tm-scale"><div className="bar" /><div className="ends"><span>{fmt(min)}</span><span>{fmt(max)}</span></div></div>
      </div>
    </figure>
  );
}
