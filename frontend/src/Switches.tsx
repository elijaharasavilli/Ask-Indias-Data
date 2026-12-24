import { useEffect, useState } from "react";
import { getJSON } from "./api";

type Gateway = { days: number; calls: number; ok: number; failed: number; saved_by_switch: number; success_pct: number | null;
  median_ms: number | null; p95_ms: number | null; by_model: Record<string, number> };

const seconds = (ms: number | null) => (ms === null ? "–" : `${(ms / 1000).toFixed(1)} s`);

/** What Pointsman, the gateway in front of the AI models, really did on this site. Everything comes from /api/stats. */
export default function Switches() {
  const [g, setG] = useState<Gateway | null | "off" | "error">(null);
  useEffect(() => {
    document.title = "Every AI call of this site | AID";
    getJSON<{ gateway?: Gateway }>("/api/stats").then((s) => setG(s.gateway ?? "off")).catch(() => setG("error"));
  }, []);
  if (g === null) return <main className="wrap tests"><div className="card skeleton"><div /><div /><div /></div></main>;
  const data = typeof g === "object" ? g : null;
  const top = data ? Math.max(1, ...Object.values(data.by_model)) : 1;
  return (
    <main className="wrap tests">
      <h1>A model fails. <em>Another one answers.</em></h1>
      <p className="lead">Every AI call of this site goes through <a href="https://github.com/elijaharasavilli/pointsman" target="_blank" rel="noreferrer">Pointsman</a>, my gateway.
        When a model is busy, silent or sends something broken, another one takes over. These are the real numbers{data ? ` of the last ${data.days} days` : ""}, good or bad.</p>
      {g === "error" && <p className="card error">The numbers did not load. Please open the page again.</p>}
      {g === "off" && <p className="card">The gateway is switched off right now, so there is nothing to show.</p>}
      {data && data.calls === 0 && <p className="card">No AI call yet in this time. <a href="/">Ask a question</a> and come back.</p>}
      {data && data.calls > 0 && (
        <>
          <div className="scores">
            <div className="card"><b>{data.saved_by_switch}</b><p>calls saved by a switch</p><span>The first model failed, another one answered</span></div>
            <div className="card"><b>{data.ok}<small>of {data.calls} calls answered</small></b><p>{data.failed === 0 ? "none lost" : `${data.failed} lost, every model failed`}</p><span>One question needs a few calls</span></div>
            <div className="card"><b>{seconds(data.median_ms)}</b><p>half of the calls are faster than this</p><span>95 of 100 are faster than {seconds(data.p95_ms)}</span></div>
          </div>
          <h2 className="who">Who answered</h2>
          <ul className="models">{Object.entries(data.by_model).map(([m, n]) => (
            <li key={m}><span>{m.split("/").slice(1).join("/") || m}</span><i style={{ width: `${(56 * n) / top}%` }} /><b>{n}</b></li>
          ))}</ul>
          {data.calls < 100 && <p className="note">Only {data.calls} calls so far, so these numbers can still change a lot.</p>}
        </>
      )}
    </main>
  );
}
