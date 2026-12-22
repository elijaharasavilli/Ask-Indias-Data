import type { ReactNode } from "react";
import { TESTS } from "./Showcase";
import Reveal from "./Reveal";

/** 01: the words of a real question, and the columns the agent matches them to. */
function Words() {
  const pairs = [["5 states", "states.", "state_name"], ["the most rice", "rice_production.", "production_thousand_tonnes"], ["2024-25", "rice_production.", "crop_year"]];
  return (
    <div className="v-words">
      <p>“Which <u>5 states</u> produced <u>the most rice</u> in <u>2024-25</u>?”</p>
      <ul>{pairs.map(([w, t, c]) => <li key={w}><b>{w}</b><i aria-hidden /><code><span>{t}</span>{c}</code></li>)}</ul>
    </div>
  );
}

/** 02: the reviewed query, and a dangerous one with the exact message the safety check gives. */
function SafeQuery() {
  const k = (t: string) => <span className="k">{t}</span>;
  return (
    <div className="v-sql">
      <pre className="card">
        {k("SELECT")} s.state_name {k("AS")} state,{"\n  "}{k("round")}(r.production_thousand_tonnes / 1000, 2){"\n    "}{k("AS")} million_tonnes{"\n"}
        {k("FROM")} rice_production r{"\n"}{k("JOIN")} states s {k("USING")} (state_id){"\n"}{k("WHERE")} r.crop_year = '2024-25'{"\n"}
        {k("ORDER BY")} million_tonnes {k("DESC LIMIT")} 5
      </pre>
      <div className="refused"><code>DROP TABLE rice_production</code><span>Only SELECT queries are allowed (got DROP).</span></div>
    </div>
  );
}

/** 03: the official table the answer comes from (RBI Handbook, Table 58, top five rows). */
function Paper() {
  const rows = [["Uttar Pradesh", "16,143.2", "15,990.4", "20,758.7"], ["Telangana", "15,877.3", "16,874.1", "17,445.7"], ["West Bengal", "15,484.3", "15,686.6", "16,019.4"],
    ["Punjab", "12,990.5", "14,356.4", "14,360.9"], ["Chhattisgarh", "9,811.5", "9,702.9", "10,368.5"]];
  return (
    <div className="v-paper">
      <div className="paper">
        <div className="paper-head"><span>RBI Handbook</span><span>Table 58 · thousand tonnes</span></div>
        <p>State-wise Production of Foodgrains, Rice</p>
        <table>
          <thead><tr><th scope="col"><span className="sr">State</span></th><th scope="col">2022-23</th><th scope="col">2023-24</th><th scope="col">2024-25</th></tr></thead>
          <tbody>{rows.map((r, i) => <tr key={r[0]}>{r.map((c, j) => <td key={j}>{i === 0 && j === 3 ? <mark>{c}</mark> : c}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="paper-tag"><b>20.8</b><span>million t</span></div>
    </div>
  );
}

const Step = ({ n, title, children, visual, kind }: { n: string; title: string; children: string; visual: ReactNode; kind: string }) => (
  <div className="how-step">
    <div className="step-text"><b>{n}</b><h3>{title}</h3><p>{children}</p></div>
    <Reveal kind={kind} className="step-visual">{visual}</Reveal>
  </div>
);

export default function HowItWorks() {
  const numbers = [["4", "layers of SQL safety"], ["105", "benchmark questions"], [String(TESTS), "automated tests"], ["0", "numbers from the model's memory"]];
  return (
    <>
      <section id="how" className="how wrap">
        <p className="eyebrow">Under the hood</p>
        <h2 className="big">How it <em>works</em></h2>
        <Step n="01" title="Understand" kind="k-words" visual={<Words />}>The agent reads your question, the description of every table (columns, units, years) and, when it needs a definition, searches a small knowledge base.</Step>
        <Step n="02" title="Query safely" kind="k-sql" visual={<SafeQuery />}>It writes SQL and runs it on a read-only database. Only single SELECT queries are allowed, with row and time limits. Errors go back to the agent so it can fix its own query.</Step>
        <Step n="03" title="Show the proof" kind="k-proof" visual={<Paper />}>The server re-runs the final query itself, so every chart value comes from the data, never from the model's memory. Every answer names its source.</Step>
      </section>
      <section className="metrics" aria-label="AID in numbers">
        <div className="wrap">{numbers.map(([n, t]) => <Reveal key={t} kind="up"><b>{n}</b><span>{t}</span></Reveal>)}</div>
      </section>
    </>
  );
}
