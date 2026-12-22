// AID's tile map, stood up in 3D. Each state is a tower and each layer is one real unit
// (for example one million tonnes). Plain maths, no 3D library: it returns SVG path strings.

/** [code, name, column, row]: one square per state/UT, placed roughly where it is in India.
 *  (A tile map avoids drawing official borders and keeps small states visible.) */
export const TILES: [string, string, number, number][] = [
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
/** "Tamil Nadu" or "TN" -> "TN"; undefined if it is not a state. */
export const stateCode = (v: unknown) => LOOKUP.get(key(v));

/** A round number per layer (1, 2, 2.5, 5 x 10^n), so the tallest tower has at most `layers` layers. */
export function niceUnit(max: number, layers: number): number {
  if (!(max > 0)) return 1;
  const raw = max / layers;
  const pow = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = [1, 2, 2.5, 5, 10].find((x) => x * pow >= raw * (1 - 1e-9)) ?? 10;
  return Number((m * pow).toPrecision(3));
}

/** Mix two hex colours (without #). t = 0 gives a, t = 1 gives b. */
export function mix(a: string, b: string, t: number): string {
  const k = Math.min(1, Math.max(0, t));
  const part = (i: number) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - k) + parseInt(b.slice(i, i + 2), 16) * k);
  return "#" + [0, 2, 4].map((i) => part(i).toString(16).padStart(2, "0")).join("");
}

export type View = {
  w: number; h: number; cx: number; cy: number; scale: number;
  /** degrees: turn left/right, and how far the camera looks down (90 = straight down) */
  yaw: number; pitch: number;
  /** camera distance in tiles (bigger = flatter), layer height in tiles, empty part between two layers */
  dist: number; layer: number; gap: number;
};
export type Layer = { side: string; front: string; top: string; edge: string; colors: [string, string, string, string] };
export type Tower = {
  code: string; name: string; value: number | null;
  floor: string; layers: Layer[]; mirror: Layer[];
  /** outline of the top, its centre on screen, and the matrix that lays the code flat on it */
  topPath: string; top: [number, number]; text: { matrix: string; size: number; dark: boolean } | null;
};

const EDGE = 0.07; // empty border around each tile
const DEPTH = 1 - 2 * EDGE;

/** How much of a tile (0 to DEPTH, from its front edge) is covered by the taller towers in front of it. */
function covered(gx: number, gy: number, height: number, heights: Map<string, number>, pitch: number): number {
  let most = 0;
  for (let ahead = 1; ahead <= 2; ahead++) {
    const h = heights.get(`${gx},${gy + ahead}`);
    if (h === undefined || h <= height) continue;
    most = Math.max(most, (h - height) / Math.tan((pitch * Math.PI) / 180) - 2 * EDGE - (ahead - 1));
  }
  return Math.min(DEPTH, Math.max(0, most));
}

/** Build every tower, sorted back to front. `flat` keeps every tile one layer high (used for negative numbers). */
export function buildTowers(values: Map<string, number>, unit: number, v: View, flat = false): Tower[] {
  const ya = (v.yaw * Math.PI) / 180, pa = (v.pitch * Math.PI) / 180;
  const cosY = Math.cos(ya), sinY = Math.sin(ya), cosP = Math.cos(pa), sinP = Math.sin(pa);
  type P = [number, number];
  const at = (px: number, py: number, z: number): P => {
    const x = px - 4.6, y = py - 4.2;
    const X = x * cosY - y * sinY, Y = x * sinY + y * cosY;
    const k = (v.scale * v.dist) / (v.dist - Y * cosP - z * sinP);
    return [v.cx + X * k, v.cy + (Y * sinP - z * cosP) * k];
  };
  const line = (ps: P[]) => "M" + ps.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L");
  const shape = (ps: P[]) => line(ps) + "Z";

  const nums = [...values.values()];
  const min = Math.min(...nums), max = Math.max(...nums);
  const share = (n: number) => (max === min ? 1 : (n - min) / (max - min));
  const units = (n: number) => (flat ? 1 : Math.max(0.12, n / unit));
  const topOf = (n: number) => {
    const u = units(n), full = Math.ceil(u - 1e-9);
    return (full - 1) * v.layer + v.layer * (1 - v.gap) * Math.max(0.12, u - full + 1);
  };
  const heights = new Map<string, number>();
  for (const [code, , gx, gy] of TILES) { const n = values.get(code); if (n !== undefined) heights.set(`${gx},${gy}`, topOf(n)); }

  const far = (t: (typeof TILES)[number]) => t[2] * sinY + t[3] * cosY;
  return [...TILES].sort((a, b) => far(a) - far(b)).map(([code, name, gx, gy]) => {
    const x0 = gx + EDGE, x1 = gx + 1 - EDGE, y0 = gy + EDGE, y1 = gy + 1 - EDGE;
    const base = (z: number): P[] => [at(x0, y0, z), at(x1, y0, z), at(x1, y1, z), at(x0, y1, z)];
    const n = values.get(code);
    const ink = (z: number, shift = 0) => {
      const mx = (x0 + x1) / 2, my = (y0 + y1) / 2 - shift;
      const c = at(mx, my, z), u = at(mx + 0.1, my, z), d = at(mx, my + 0.1, z);
      return [(u[0] - c[0]) / 10, (u[1] - c[1]) / 10, (d[0] - c[0]) / 10, (d[1] - c[1]) / 10, c[0], c[1]].map((q) => q.toFixed(3)).join(" ");
    };
    // A code half hidden by the tower in front slides back to the part that can be seen.
    const lay = (z: number, dark: boolean) => {
      const cover = covered(gx, gy, z, heights, v.pitch), seen = DEPTH - cover;
      return seen < 0.2 ? null : { matrix: ink(z, cover ? cover / 2 + 0.03 : 0), size: Math.min(34, Math.round(seen * 70)), dark };
    };
    if (n === undefined) {
      return { code, name, value: null, floor: shape(base(0)), layers: [], mirror: [], topPath: shape(base(0)), top: at((x0 + x1) / 2, (y0 + y1) / 2, 0), text: lay(0, false) };
    }
    const sx = ya < 0 ? x0 : x1, ox = ya < 0 ? x1 : x0; // the side that faces the camera, and the other one
    const slab = (z0: number, z1: number, q: number): Layer => ({
      side: shape([at(sx, y0, z0), at(sx, y1, z0), at(sx, y1, z1), at(sx, y0, z1)]),
      front: shape([at(x0, y1, z0), at(x1, y1, z0), at(x1, y1, z1), at(x0, y1, z1)]),
      top: shape(base(z1)),
      edge: line([at(sx, y0, z1), at(sx, y1, z1), at(ox, y1, z1)]),
      colors: [mix("0c0f07", "7d9e1d", Math.pow(q, 1.35) * 0.8), mix("12170a", "b9e62b", Math.pow(q, 1.35) * 0.86), mix("1e260d", "d3ff3f", Math.pow(q, 0.95)), mix("6f8a1c", "f4ffc6", q)],
    });
    const u = units(n), full = Math.ceil(u - 1e-9), t = share(n);
    const layers: Layer[] = [], mirror: Layer[] = [];
    for (let k = 0; k < full; k++) {
      const z0 = k * v.layer, z1 = z0 + v.layer * (1 - v.gap) * Math.min(1, Math.max(0.12, u - k));
      const q = Math.min(1, (t * (k + 1)) / full + 0.03);
      layers.push(slab(z0, z1, q));
      if (k < 8) mirror.push(slab(-z0 - 0.02, -z1 - 0.02, q));
    }
    const z = topOf(n), text = lay(z, t + 0.03 > 0.36);
    return { code, name, value: n, floor: "", layers, mirror, topPath: shape(base(z)), top: at((x0 + x1) / 2, (y0 + y1) / 2, z), text };
  });
}

/** "One layer is 25 beds per lakh." Column names that don't read as a unit are left out. */
export function layerLabel(unit: number, column: string): string {
  const n = unit.toLocaleString("en-IN", { maximumFractionDigits: 3 });
  if (/pct|percent/i.test(column)) return `One layer is ${n}%.`;
  const words = column.replace(/_/g, " ");
  const isUnit = /tonnes|mm$|beds|hospitals|schools|teachers|students|people|persons|households/i.test(words) && !/per teacher|ratio/i.test(words);
  return isUnit ? `One layer is ${n} ${words}.` : `One layer is ${n}.`;
}

/** Numbers in an answer that really are in its result table, so the page can light up those and nothing else. */
export function dataNumbers(columns: string[], rows: (string | number | null)[][]): Set<string> {
  const out = new Set<string>();
  columns.forEach((c, i) => {
    if (/year/i.test(c)) return;
    for (const r of rows) {
      const v = r[i];
      if (typeof v !== "number") continue;
      const a = Math.abs(v);
      for (const d of [1, 2]) out.add(a.toFixed(d));
      if (Number.isInteger(v) ? a >= 10 : a >= 100) out.add(a.toFixed(0));
    }
  });
  return out;
}
/** Split an answer into plain and highlighted parts. */
export function splitNumbers(text: string, data: Set<string>): { text: string; hit: boolean }[] {
  // "2024-25" and "30:1" stay whole and plain: they are a year and a norm, not values from the table
  return text.split(/(\d+(?:[-–:]\d+)+|\d[\d,]*(?:\.\d+)?)/).filter(Boolean)
    .map((p) => ({ text: p, hit: /^\d/.test(p) && !/[-–:]/.test(p) && data.has(p.replace(/,/g, "")) }));
}
