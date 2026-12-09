/** Format a table cell for display. Years stay as plain numbers ("2011", not "2,011"). */
export function cell(column: string, v: unknown): string {
  if (v === null || v === undefined) return "–";
  if (typeof v !== "number") return String(v);
  if (/(^|_)year$|^year/.test(column) && Number.isInteger(v)) return String(v);
  return v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
}
