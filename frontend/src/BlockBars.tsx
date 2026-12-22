import { LayerKey } from "./TowerMap";
import { layerLabel, mix, niceUnit } from "./towers";

const top = (v: number) => (v >= 1000 ? v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) : v >= 10 && !Number.isInteger(v) ? v.toFixed(1) : String(+v.toFixed(2)));

/** A bar chart built from the same layers as the 3D map: count them and you have the number. */
export default function BlockBars({ rows, column, title, phone }: { rows: [string, number][]; column: string; title?: string; phone: boolean }) {
  const max = Math.max(...rows.map((r) => r[1]));
  const unit = niceUnit(max, 21), most = Math.ceil(max / unit - 1e-9);
  const W = phone ? 318 : 930, head = phone ? 46 : 84, H = (phone ? 262 : 410) + head, foot = phone ? 46 : 60;
  const u = (H - head) / most, bw = Math.min(phone ? 46 : 122, (W / rows.length) * 0.66), pitch = rows.length > 1 ? (W - bw) / (rows.length - 1) : 0;
  const d = bw * 0.14, gap = Math.min(u * 0.22, 4);
  const label = rows.map(([n, v]) => `${n} ${top(v)}`).join(", ");
  return (
    <figure className="card chart">
      <figcaption><span>{title}</span><LayerKey>{layerLabel(unit, column)}</LayerKey></figcaption>
      <svg className="blocks" viewBox={`0 0 ${W} ${H + foot}`} role="img" aria-label={label}>
        {rows.map(([name, v], i) => {
          const x = rows.length > 1 ? i * pitch : (W - bw) / 2, n = v / unit, layers = Math.max(1, Math.ceil(n - 1e-9));
          const words = phone || bw < 90 ? name.split(" ") : [name];
          return (
            <g key={name + i}>
              {Array.from({ length: layers }, (_, k) => {
                const h = (u - gap) * Math.min(1, Math.max(0.12, n - k)), y = H - k * u - h, q = Math.pow((k + 1) / most, 1.1);
                return (
                  <g key={k} className="slab" style={{ animationDelay: `${k * 40 + i * 70}ms` }}>
                    <path d={`M${x + bw - d} ${y}l${d} ${-d * 0.55}v${h}l${-d} ${d * 0.55}z`} fill={mix("0f1408", "86a820", q)} />
                    <path d={`M${x} ${y}l${d} ${-d * 0.55}h${bw - d}l${-d} ${d * 0.55}z`} fill={mix("2a3512", "d9ff52", q)} />
                    <rect x={x} y={y} width={bw - d} height={h} fill={mix("1b230d", "bfe92f", q)} />
                  </g>
                );
              })}
              <text x={x + bw / 2} y={H - n * u - (phone ? 14 : 24)} textAnchor="middle" className="blocks-n" fontSize={phone ? 30 : rows.length > 6 ? 46 : 62}>{top(v)}</text>
              {words.map((w, j) => <text key={j} x={x + bw / 2 - d / 2} y={H + (phone ? 19 : 30) + j * (phone ? 14 : 18)} textAnchor="middle" className="blocks-l" fontSize={phone ? (w.length > 10 ? 10.5 : 12) : 16}>{w}</text>)}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}
