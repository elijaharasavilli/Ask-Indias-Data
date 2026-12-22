import { useMemo } from "react";
import type { Example, Health } from "./api";
import Count from "./Count";
import { Showcase, type Insights } from "./Showcase";
import TowerMap, { LayerKey, type Flag } from "./TowerMap";
import { TILES, type View } from "./towers";
import { usePhone } from "./useScreen";

const LAPTOP: View = { w: 1440, h: 900, cx: 715, cy: 520, scale: 128, yaw: -20, pitch: 40, dist: 20, layer: 0.165, gap: 0.24 };
const PHONE: View = { w: 390, h: 500, cx: 190, cy: 280, scale: 48, yaw: -20, pitch: 42, dist: 17, layer: 0.19, gap: 0.24 };
const name = (code: string) => TILES.find((t) => t[0] === code)![1];

/** Labels over the tallest towers. The places are tuned by hand so they never cover another tower. */
function flags(v: Record<string, number>, phone: boolean): Flag[] {
  const at: Omit<Flag, "value">[] = phone
    ? [{ code: "UP", up: 44, size: 46, small: 13, name: name("UP") }, { code: "WB", up: 34, size: 30 }]
    : [{ code: "UP", up: 76, size: 64, small: 16, name: name("UP") }, { code: "TG", up: 128, dx: -46, size: 48, name: name("TG") },
       { code: "WB", up: 70, size: 48, name: name("WB") }, { code: "PB", up: 56, dx: -40, size: 48, name: name("PB") }];
  return at.filter((f) => v[f.code] !== undefined).map((f) => ({ ...f, value: v[f.code].toFixed(1) }));
}

type Props = {
  health: Health | null; examples: Example[]; insights: Insights | null; totalRows: number; sources: number;
  q: string; setQ: (q: string) => void; busy: boolean; cmd: string;
  onAsk: (q: string) => void; onExample: (id: string) => void; onMore: () => void;
};

/** First screen: the question box, and India standing up as towers of rice (real numbers from the database). */
export default function Hero({ health, examples, insights, totalRows, sources, q, setQ, busy, cmd, onAsk, onExample, onMore }: Props) {
  const phone = usePhone();
  const towers = insights?.towers;
  const values = useMemo(() => new Map(Object.entries(towers ?? {})), [towers]);
  const labels = useMemo(() => flags(towers ?? {}, phone), [towers, phone]);
  return (
    <section className="hero">
      <div className="wrap">
        <p className="eyebrow">Official data · plain English · every number checked</p>
        <h1>Ask <em>India's</em> data.</h1>
        <p className="sub">Rice, rainfall, schools, hospitals, vaccination and the Census. An AI agent writes the SQL, runs it on government data, and shows you the answer, the chart and the source.</p>

        <form className="ask" onSubmit={(e) => { e.preventDefault(); onAsk(q); }}>
          <input id="main-q" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500}
            placeholder={health?.ai ? "e.g. Which state grew the most rice in 2019-20?" : "Pick an example below, or type a question"}
            aria-label="Your question" />
          <button type="submit" disabled={busy || q.trim().length < 3}>{busy ? "Thinking…" : "Ask"}<span aria-hidden>↗</span></button>
        </form>

        <div className="chips">
          {examples.slice(0, 4).map((e) => (
            <button key={e.id} type="button" onClick={() => onAsk(e.question)} disabled={busy}>{e.question}</button>
          ))}
          {examples.length > 4 && (
            <button type="button" className="more" onClick={onMore}>+{examples.length - 4} more <kbd>{cmd} K</kbd></button>
          )}
        </div>
        {health && !health.ai && (
          <p className="note">Demo mode: the example questions run live on the real data. Free-form questions need the AI key.</p>
        )}
      </div>

      <div className="land">
        <div className="land-map">
          {values.size > 0 && (
            <TowerMap key={phone ? "p" : "l"} values={values} unit={1} view={phone ? PHONE : LAPTOP} flags={labels} turn={9}
              label="Rice production 2024-25 by state, drawn as towers. Uttar Pradesh is the tallest." />
          )}
        </div>
        <div className="stat left">
          <div><b><Count to={sources} /></b><span>official sources</span></div>
          <div><b><Count to={36} /></b><span>states &amp; UTs</span></div>
        </div>
        <div className="stat right">
          <div><b><Count to={totalRows} /></b><span>clean rows</span></div>
          <div><b>2000–25</b><span>years covered</span></div>
        </div>
        <div className="land-key"><LayerKey>{phone ? "Rice, 2024-25. One layer = 1 million tonnes." : "Rice, 2024-25. One layer is one million tonnes."}</LayerKey></div>
      </div>

      <Showcase insights={insights} onAsk={onExample} />
    </section>
  );
}
