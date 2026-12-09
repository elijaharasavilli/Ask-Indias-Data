import { useEffect, useMemo, useRef, useState } from "react";
import type { Example } from "./api";

/** Ctrl/Cmd + K command palette: search the example questions or ask anything. */
export default function Palette({ open, onClose, examples, onAsk, aiOn }: {
  open: boolean; onClose: () => void; examples: Example[]; onAsk: (q: string) => void; aiOn: boolean;
}) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const items = useMemo(() => {
    const f = examples.filter((e) => e.question.toLowerCase().includes(q.toLowerCase().trim()));
    return aiOn && q.trim().length >= 3 ? [{ id: "__ask", question: q.trim() }, ...f] : f;
  }, [q, examples, aiOn]);

  useEffect(() => { if (open) { setQ(""); setI(0); setTimeout(() => input.current?.focus(), 10); } }, [open]);
  useEffect(() => setI(0), [q]);
  if (!open) return null;

  const pick = (k: number) => { const it = items[k]; if (it) { onAsk(it.question); onClose(); } };
  return (
    <div className="pal-bg" onMouseDown={onClose}>
      <div className="pal card" role="dialog" aria-modal="true" aria-label="Ask or search examples" onMouseDown={(e) => e.stopPropagation()}>
        <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder={aiOn ? "Ask anything, or search examples…" : "Search example questions…"}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowDown") { e.preventDefault(); setI((v) => Math.min(items.length - 1, v + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setI((v) => Math.max(0, v - 1)); }
            else if (e.key === "Enter") { e.preventDefault(); pick(i); }
          }} />
        <ul>
          {items.map((it, k) => (
            <li key={it.id + k}>
              <button type="button" className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onClick={() => pick(k)}>
                <span>{it.id === "__ask" ? "Ask AI" : "Example"}</span>{it.question}
              </button>
            </li>
          ))}
          {!items.length && <li className="empty">No matching example.</li>}
        </ul>
        <div className="pal-foot"><kbd>↑</kbd><kbd>↓</kbd> move <kbd>Enter</kbd> ask <kbd>Esc</kbd> close</div>
      </div>
    </div>
  );
}
