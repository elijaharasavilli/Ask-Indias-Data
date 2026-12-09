import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from "recharts";
import type { Chart, Table } from "./api";

const LIME = "#C6F432";
const GRID = "rgba(255,255,255,0.07)";
const AXIS = { stroke: "rgba(255,255,255,0.35)", fontSize: 11, fontFamily: "JetBrains Mono, monospace" };

// Short labels so long state names fit on small screens.
const SHORT: Record<string, string> = {
  "Andaman and Nicobar Islands": "A&N Islands",
  "Dadra and Nagar Haveli and Daman and Diu": "DNH & DD",
  "Jammu and Kashmir": "J&K",
};
const short = (v: unknown) => SHORT[String(v)] ?? String(v);

const fmt = (v: unknown) =>
  typeof v === "number" ? (Math.abs(v) >= 1000 ? v.toLocaleString("en-IN", { maximumFractionDigits: 0 }) : String(+v.toFixed(2))) : String(v);

function Tip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; payload: Record<string, unknown> }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  const title = label ?? (p.state as string) ?? "";
  return (
    <div className="tip">
      {title && <b>{title}</b>}
      {payload.map((x) => (
        <div key={x.name}>
          <span>{x.name.replace(/_/g, " ")}</span> {fmt(x.value)}
        </div>
      ))}
    </div>
  );
}

export default function ChartView({ chart, table }: { chart: Chart; table: Table }) {
  if (chart.type === "none" || !chart.x || !chart.y?.length || !table.rows.length) return null;
  const data = table.rows.map((r) => Object.fromEntries(table.columns.map((c, i) => [c, r[i]])));
  const y = chart.y[0];
  const manyBars = chart.type === "bar" && data.length > 8;
  // Emphasise the first row (the query's own order puts the answer first: top OR lowest);
  // the rest stay softer so the eye goes to the answer.
  const cells = data.map((_, i) => <Cell key={i} fill={LIME} fillOpacity={i === 0 ? 1 : 0.5} />);

  return (
    <figure className="card chart">
      {chart.title && <figcaption>{chart.title}</figcaption>}
      <ResponsiveContainer width="100%" height={manyBars ? Math.max(260, data.length * 24) : 300}>
        {chart.type === "line" ? (
          <LineChart data={data} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey={chart.x} tick={AXIS} tickLine={false} axisLine={false} minTickGap={16} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} tickFormatter={fmt} width={56} />
            <Tooltip content={<Tip />} cursor={{ stroke: "rgba(198,244,50,0.3)" }} />
            <Line type="monotone" dataKey={y} stroke={LIME} strokeWidth={2.5} dot={false}
              activeDot={{ r: 5, fill: LIME, stroke: "#0B0B0C", strokeWidth: 2 }} animationDuration={1200} />
          </LineChart>
        ) : chart.type === "scatter" ? (
          <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
            <CartesianGrid stroke={GRID} />
            <XAxis type="number" dataKey={chart.x} name={chart.x} tick={AXIS} tickLine={false} axisLine={false} domain={["auto", "auto"]} tickFormatter={fmt} />
            <YAxis type="number" dataKey={y} name={y} tick={AXIS} tickLine={false} axisLine={false} domain={["auto", "auto"]} width={48} />
            <Tooltip content={<Tip />} cursor={false} />
            <Scatter data={data} fill={LIME} fillOpacity={0.85} animationDuration={900} />
          </ScatterChart>
        ) : manyBars ? (
          <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} horizontal={false} />
            <XAxis type="number" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={fmt} />
            <YAxis type="category" dataKey={chart.x} tick={{ ...AXIS, fontSize: 10 }} tickLine={false} axisLine={false} width={112} interval={0} tickFormatter={short} />
            <Tooltip content={<Tip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey={y} fill={LIME} radius={[0, 4, 4, 0]} animationDuration={900}>{cells}</Bar>
          </BarChart>
        ) : (
          <BarChart data={data} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey={chart.x} tick={AXIS} tickLine={false} axisLine={false} interval={0} tickFormatter={short} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} tickFormatter={fmt} width={48} />
            <Tooltip content={<Tip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey={y} fill={LIME} radius={[4, 4, 0, 0]} animationDuration={900}>{cells}</Bar>
          </BarChart>
        )}
      </ResponsiveContainer>
    </figure>
  );
}
