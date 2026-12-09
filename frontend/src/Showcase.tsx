import { useEffect, useState } from "react";

export type Insight = { value: string; label: string; ask: string };
export type Insights = { facts: Insight[]; spark: { label: string; values: number[] } };

/** Tiny line chart drawn with SVG (no library), animating its stroke in. */
export function Spark({ values, h = 56 }: { values: number[]; h?: number }) {
  if (values.length < 2) return null;
  const w = 220;
  const min = Math.min(...values), max = Math.max(...values);
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 6 - ((v - min) / (max - min || 1)) * (h - 12)]);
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
      <path d={`${d} L${w} ${h} L0 ${h} Z`} fill="url(#sparkfill)" className="spark-fill" />
      <path d={d} fill="none" stroke="#C6F432" strokeWidth="2" pathLength={1} className="spark-line" />
      <circle cx={lx} cy={ly} r="3.5" fill="#C6F432" className="spark-dot" />
    </svg>
  );
}

const DEMO_STEPS = ["Reading your question", "Choosing tables: rice_production", "SELECT state_name, production …", "Got 5 rows", "Writing the answer"];

/** The three "product shot" cards under the hero. The console replays a fake trace on a loop. */
export function Showcase({ insights, tests, onAsk }: { insights: Insights | null; tests: string; onAsk: (id: string) => void }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(DEMO_STEPS.length); return; }
    const id = setInterval(() => setN((v) => (v >= DEMO_STEPS.length + 2 ? 0 : v + 1)), 700);
    return () => clearInterval(id);
  }, []);
  const top = insights?.facts[0];
  return (
    <div className="showcase" aria-hidden="false">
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
        <div className="sc-head"><i className="dot" />{insights?.spark.label ?? "Trend"}<span>{tests}</span></div>
        {insights && <Spark values={insights.spark.values} />}
        <div className="sc-foot"><span>2004-05</span><span>2024-25</span></div>
      </div>
    </div>
  );
}

/** Horizontally scrolling strip of real facts. Each one runs its example question. */
export function InsightStrip({ facts, onAsk }: { facts: Insight[]; onAsk: (id: string) => void }) {
  if (!facts.length) return null;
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
