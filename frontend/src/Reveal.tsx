import { useEffect, useRef, useState, type ReactNode } from "react";

/** Plays a CSS entrance ("rv <kind>") the first time this part scrolls into view. Always visible with reduced motion. */
export default function Reveal({ kind = "up", className = "", children }: { kind?: string; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (seen || !ref.current) return;
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) setSeen(true); }, { rootMargin: "0px 0px -12% 0px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [seen]);
  return <div ref={ref} className={`rv ${kind} ${seen ? "in" : ""} ${className}`}>{children}</div>;
}
