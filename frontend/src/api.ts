// Types for the events the server streams, and a small SSE reader for POST requests.

export type Chart = { type: "bar" | "line" | "scatter" | "none"; x?: string; y?: string[]; title?: string };
export type Source = { table_name: string; title: string; organisation: string; url: string; units: string };
export type Reference = { title: string; source: string };
export type Table = { columns: string[]; rows: (string | number | null)[][]; truncated?: boolean; error?: string };

export type AgentEvent =
  | { type: "step"; label: string }
  | { type: "sql"; sql: string; purpose: string }
  | { type: "rows"; count: number; columns: string[] }
  | { type: "docs"; query: string; titles: string[] }
  | { type: "wait"; seconds: number; reason: string }
  | { type: "sql_error"; message: string }
  | { type: "error"; message: string }
  | { type: "answer"; answer: string; sql: string; table: Table; chart: Chart; sources: Source[]; references?: Reference[]; seconds: number; mode?: string; cached?: boolean; qid?: string; brief?: string };

export type Example = { id: string; question: string };
export type Health = { ok: boolean; ai: boolean; model: string | null };

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

/** POST a question and call onEvent for every streamed event. */
export type HistoryTurn = { question: string; answer: string; sql: string };

export async function ask(question: string, onEvent: (e: AgentEvent) => void, signal?: AbortSignal, history: HistoryTurn[] = []) {
  const r = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history: history.slice(-3) }),
    signal,
  });
  if (r.status === 429) throw new Error("Too many questions. Please wait a minute and try again.");
  if (r.status === 422) throw new Error("Please type a question of at least 3 characters.");
  if (!r.ok || !r.body) throw new Error(`Server error (${r.status}).`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const line = chunk.split("\n").find((l) => l.startsWith("data: "));
      if (line) onEvent(JSON.parse(line.slice(6)));
    }
  }
}

/** Thumbs up or down on one answer. The note is optional and only sent with a thumbs down. */
export async function sendFeedback(qid: string, vote: "up" | "down", note = "") {
  const r = await fetch("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ qid, vote, note: note.slice(0, 300) }),
  });
  if (!r.ok) throw new Error(r.status === 429 ? "Too many votes, try again in a minute." : "Could not send feedback.");
}

/** Public usage numbers from /api/stats (no question text). */
export type Stats = { questions: number; answered: number; ai_answers: number; median_seconds: number | null;
  p95_seconds: number | null; thumbs_up: number; thumbs_down: number; days: number };
