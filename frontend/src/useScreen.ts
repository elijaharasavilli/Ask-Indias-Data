import { useEffect, useState } from "react";

/** True while the media query matches, for example useMedia("(max-width: 700px)"). */
export function useMedia(query: string): boolean {
  const [on, setOn] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const change = () => setOn(m.matches);
    change();
    m.addEventListener("change", change);
    return () => m.removeEventListener("change", change);
  }, [query]);
  return on;
}
export const usePhone = () => useMedia("(max-width: 700px)");
export const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
