// Small pure display helpers.

/** Count items per severity, e.g. {error: 2, warning: 1}. */
export function countBySeverity(items: { severity: string }[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const it of items) out[it.severity] = (out[it.severity] ?? 0) + 1;
  return out;
}

/** Bar width in percent of the largest count (0 when max is 0). */
export function barPercent(count: number, max: number): number {
  if (max <= 0 || count <= 0) return 0;
  return Math.min(100, Math.round((count / max) * 1000) / 10);
}

/** Union of keys across rows, in first-seen order (for drill-down table columns). */
export function columnsOf(rows: Record<string, unknown>[]): string[] {
  const seen = new Set<string>();
  for (const r of rows) for (const k of Object.keys(r)) seen.add(k);
  return [...seen];
}

export function formatCell(v: unknown): string {
  if (v === null || v === undefined) return "";
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

/** Upload may start a run: ingested, done, or failed after ingest (dataset hash present). */
export function canRunAudit(status: string, datasetSha256: string | null): boolean {
  return status === "ingested" || status === "done" || (status === "failed" && !!datasetSha256);
}

export function canConfirmMapping(status: string): boolean {
  return status === "uploaded" || status === "mapping";
}

// C1 stage labels (same as audit_engine.checklists.STAGE_LABELS).
export const STAGE_LABELS: Record<string, string> = {
  acceptance: "Penerimaan perikatan",
  planning: "Perencanaan",
  risk: "Penilaian risiko",
  response: "Respons risiko",
  reporting: "Pelaporan",
  archived: "Arsip",
};
