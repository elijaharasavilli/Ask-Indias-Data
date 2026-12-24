import { useEffect, useState } from "react";
import { calm } from "./useScreen";

export type Insight = { value: string; label: string; ask: string };
/** towers = million tonnes of rice per state code, for the 3D map */
export type Insights = { facts: Insight[]; spark: { label: string; values: number[] }; towers: Record<string, number> };

/** Automated tests in the repo (Python + the 3D map). Shown on the page, so keep it true: README says how to count. */
export const TESTS = 242;

/** Tiny line chart drawn with SVG (no library), animating its stroke in. */
export function Spark({ values, h = 80 }: { values: number[]; h?: number }) {
  if (values.length < 2) return null;
  const w = 220;
  const min = Math.min(...values), max = Math.max(...values);
  const pts = values.map((v, i) => [3 + (i / (values.length - 1)) * (w - 7), h - 6 - ((v - min) / (max - min || 1)) * (h - 12)]);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const [lx, ly] = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="spark" aria-hidden>
      <defs>
        <linearGradient id="sparkfill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#C6F432" stopOpacity="0.28" />
          <stop offset="1" stopColor="#C6F432" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${d} L${lx} ${h} L3 ${h} Z`} fill="url(#sparkfill)" className="spark-fill" />
      <path d={d} fill="none" stroke="#C6F432" strokeWidth="1.6" strokeLinejoin="round" pathLength={1} className="spark-line" />
      <circle cx={lx} cy={ly} r="3" fill="#C6F432" className="spark-dot" />
    </svg>
  );
}

const DEMO_STEPS = ["Reading your question", "Choosing tables: rice_production", "SELECT state_name, production …", "Got 5 rows", "Writing the answer"];

/** The three "product shot" cards under the hero. The console replays a fake trace on a loop. */
export function Showcase({ insights, onAsk }: { insights: Insights | null; onAsk: (id: string) => void }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (calm()) { setN(DEMO_STEPS.length); return; }
    const id = setInterval(() => setN((v) => (v >= DEMO_STEPS.length + 2 ? 0 : v + 1)), 700);
    return () => clearInterval(id);
  }, []);
  const top = insights?.facts[0];
  return (
    <div className="showcase">
      <div className="sc card">
        <div className="sc-head"><i className="dot" />Agent trace<span>live</span></div>
        <ol className="sc-steps">
          {DEMO_STEPS.map((s, i) => (
            <li key={s} className={i < n ? "on" : ""}><i />{s}</li>
          ))}
        </ol>
      </div>
      <button type="button" className="sc card sc-mid" onClick={() => top && onAsk(top.ask)} disabled={!top}>
        <div className="sc-head"><i className="dot" />Top rice producer<span>2024-25</span></div>
        <b className="sc-big">{top ? top.value.replace(" Mt", "") : "…"}<small> million t</small></b>
        <p>{top ? "Uttar Pradesh. Tap to see the top 5 →" : ""}</p>
      </button>
      <div className="sc card">
        <div className="sc-head"><i className="dot" />{insights?.spark.label ?? "Trend"}<span>{TESTS} tests</span></div>
        {insights && <Spark values={insights.spark.values} />}
        <div className="sc-foot"><span>2004-05</span><span>2024-25</span></div>
      </div>
    </div>
  );
}

/** Horizontally scrolling strip of real facts. Each one runs its example question. */
export function InsightStrip({ facts, onAsk }: { facts: Insight[]; onAsk: (id: string) => void }) {
  if (!facts.length) return <div className="strip" aria-hidden />;
  const loop = [...facts, ...facts];
  return (
    <div className="strip" role="list" aria-label="Facts from the data">
      <div className="strip-track">
        {loop.map((f, i) => (
          <button key={i} type="button" role="listitem" className="fact" onClick={() => onAsk(f.ask)} tabIndex={i < facts.length ? 0 : -1}>
            <b>{f.value}</b><span>{f.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
