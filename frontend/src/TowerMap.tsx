import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from "react";
import { buildTowers, type Layer, type View } from "./towers";

/** A number on a line above one tower. dx < 0 puts it on the left. */
export type Flag = { code: string; value: string; name?: string; up: number; dx?: number; size: number; small?: number };

type Props = {
  values: Map<string, number>; unit: number; view: View; label: string; flat?: boolean; flags?: Flag[];
  /** show the code on squares without data (dashed) */
  emptyCodes?: boolean;
  /** given on answer maps: a state can be picked with mouse, finger or keyboard */
  selected?: string | null; onSelect?: (code: string) => void; describe?: (code: string, name: string, v: number | null) => string;
  /** how far (degrees) a finger or mouse can turn the map from its normal angle */
  turn?: number;
};

const LIME = "#c6f432";
const Slab = ({ s, delay, mirror }: { s: Layer; delay?: number; mirror?: number }) => (
  <g className={mirror === undefined ? "slab" : undefined} opacity={mirror} style={delay === undefined ? undefined : { animationDelay: `${delay}ms` }}>
    <path d={s.side} fill={s.colors[0]} /><path d={s.front} fill={s.colors[1]} />
    {mirror === undefined && <><path d={s.top} fill={s.colors[2]} /><path d={s.edge} fill="none" stroke={s.colors[3]} /></>}
  </g>
);

/** The 3D tile map. Layers drop in once; after that a drag turns it (up and down still scrolls the page). */
export default function TowerMap({ values, unit, view, label, flat, flags = [], emptyCodes, selected, onSelect, describe, turn = 26 }: Props) {
  const id = useId();
  const [yaw, setYaw] = useState(view.yaw);
  const [settled, setSettled] = useState(false);
  const drag = useRef({ on: false, x: 0, yaw: 0, moved: false, raf: 0 });
  const towers = useMemo(() => buildTowers(values, unit, { ...view, yaw }, flat), [values, unit, view, yaw, flat]);

  useEffect(() => { setYaw(view.yaw); }, [view]);
  useEffect(() => { // stop the drop animation once it has played, so turning the map never replays it
    const t = setTimeout(() => setSettled(true), 2600);
    return () => clearTimeout(t);
  }, []);
  useEffect(() => () => cancelAnimationFrame(drag.current.raf), []);

  const down = (e: PointerEvent<SVGSVGElement>) => { drag.current = { on: true, x: e.clientX, yaw, moved: false, raf: 0 }; };
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d.on) return;
    const by = e.clientX - d.x;
    if (!d.moved && Math.abs(by) < 6) return;
    if (!d.moved) { d.moved = true; setSettled(true); e.currentTarget.setPointerCapture(e.pointerId); }
    const next = Math.max(view.yaw - turn, Math.min(view.yaw + turn, d.yaw - by * 0.16));
    cancelAnimationFrame(d.raf);
    d.raf = requestAnimationFrame(() => setYaw(next));
  };
  const up = () => { drag.current.on = false; };

  return (
    <svg className={`towers ${settled ? "settled" : ""}`} viewBox={`0 0 ${view.w} ${view.h}`} role={onSelect ? "group" : "img"} aria-label={label}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
      <defs><radialGradient id={`${id}g`}><stop offset="0" stopColor={LIME} stopOpacity=".2" /><stop offset="1" stopColor={LIME} stopOpacity="0" /></radialGradient></defs>
      <ellipse cx={view.cx} cy={view.cy + view.h * 0.06} rx={view.w * 0.5} ry={view.h * 0.42} fill={`url(#${id}g)`} />
      <g aria-hidden>{towers.map((t) => t.mirror.map((s, k) => <Slab key={t.code + k} s={s} mirror={0.42 - 0.05 * k} />))}</g>
      {towers.map((t, i) => (
        <g key={t.code} className="tower" tabIndex={onSelect ? 0 : undefined} role={onSelect ? "button" : undefined}
          aria-pressed={onSelect ? selected === t.code : undefined} aria-label={describe?.(t.code, t.name, t.value)}
          onPointerEnter={(e) => { if (e.pointerType === "mouse" && !drag.current.on) onSelect?.(t.code); }}
          onFocus={() => { if (!drag.current.on) onSelect?.(t.code); }} onClick={() => { if (!drag.current.moved) onSelect?.(t.code); }}>
          {t.floor && <path d={t.floor} fill="#0e0e10" stroke="#6b6b70" strokeDasharray="4 4" />}
          {t.layers.map((s, k) => <Slab key={k} s={s} delay={k * 45 + i * 14} />)}
          {t.text && (t.value !== null || emptyCodes) && (
            <text className="code" transform={`matrix(${t.text.matrix})`} textAnchor="middle" y={t.text.size * 0.35} fontSize={t.text.size}
              fill={t.value === null ? "#8f8f95" : t.text.dark ? "#0b0b0c" : "#eaffb0"}>{t.code}</text>
          )}
          {selected === t.code && <path d={t.topPath} fill="none" stroke="#fff" strokeWidth="3" strokeLinejoin="round" />}
        </g>
      ))}
      {flags.map((f) => {
        const t = towers.find((x) => x.code === f.code);
        if (!t || t.value === null) return null;
        const [cx, cy] = t.top, x = cx + (f.dx ?? 0), y = cy - f.up, left = (f.dx ?? 0) < 0;
        return (
          <g key={f.code} className="flag" aria-hidden>
            <path d={`M${cx} ${cy - 10}L${cx} ${y}${f.dx ? `L${x} ${y}` : ""}`} fill="none" stroke={LIME} strokeWidth="1.5" />
            <circle cx={cx} cy={cy - 10} r="3.5" fill="#fff" />
            <text x={x + (left ? -10 : 10)} y={y + f.size * 0.32} textAnchor={left ? "end" : "start"} className="flag-n" fontSize={f.size}>
              {f.value}{f.name && <tspan dx="8" className="flag-s" fontSize={f.small ?? 15}>{f.name}</tspan>}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Small drawing of one layer, with what it stands for. */
export const LayerKey = ({ children }: { children: string }) => (
  <span className="layer-key">
    <svg width="30" height="22" viewBox="0 0 30 22" aria-hidden><path d="M2 8L13 13L28 7L17 2Z" fill="#d3ff3f" /><path d="M2 8L13 13V19L2 14Z" fill="#7d9e1d" /><path d="M13 13L28 7V13L13 19Z" fill="#b0dc28" /></svg>
    {children}
  </span>
);
