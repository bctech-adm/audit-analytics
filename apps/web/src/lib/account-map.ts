// Account categories for the contra-account rules (K11, rule set id-1) and financial-statement
// lines (set sak-1). docs/API.md "Account map".

export type Confidence = "tinggi" | "sedang" | "rendah" | null;

export interface AccountRow {
  account: string;
  name: string | null;
  journals: number;
  debit: number;
  credit: number;
  confirmed: string | null;
  suggestion: { category: string | null; confidence: Confidence; source: string; reason: string };
  fs_confirmed: string | null;
  fs_suggestion: { fs_line: string | null; confidence: Confidence; source: string; reason: string };
}

export interface AccountRule {
  debit: string;
  credit: string;
  reason: string;
  enabled: boolean;
  disabled_reason: string | null;
}

export interface AccountMapResponse {
  engagement_id: string;
  gl_upload_id: string | null;
  accounts: AccountRow[];
  tb_upload_id: string | null;
  categories: { key: string; label: string; group: string }[];
  fs_line_set: string;
  fs_lines: { key: string; label: string; section: string }[];
  rules: AccountRule[];
  previous_engagement: { id: string; client_name: string; period_end: string } | null;
}

/** Category per account in the form: only what the auditor confirmed ("" = none). Suggestions
 * are never saved without an explicit choice. */
export function initialDraft(rows: AccountRow[]): Record<string, string> {
  return Object.fromEntries(rows.map((r) => [r.account, r.confirmed ?? ""]));
}

/** Financial-statement line per account in the form: only what the auditor confirmed. */
export function initialFsDraft(rows: AccountRow[]): Record<string, string> {
  return Object.fromEntries(rows.map((r) => [r.account, r.fs_confirmed ?? ""]));
}

/** Fill the still empty accounts that have a high-confidence suggestion. */
export function acceptHigh(rows: AccountRow[], draft: Record<string, string>): Record<string, string> {
  const out = { ...draft };
  for (const r of rows) if (!out[r.account] && r.suggestion.confidence === "tinggi" && r.suggestion.category) out[r.account] = r.suggestion.category;
  return out;
}

/** Same for financial-statement lines. */
export function acceptHighFs(rows: AccountRow[], draft: Record<string, string>): Record<string, string> {
  const out = { ...draft };
  for (const r of rows) if (!out[r.account] && r.fs_suggestion.confidence === "tinggi" && r.fs_suggestion.fs_line) out[r.account] = r.fs_suggestion.fs_line;
  return out;
}

/** Accounts the auditor still has to look at: category or line not confirmed and not high
 * confidence. */
export function needsReview(r: AccountRow): boolean {
  return (!r.confirmed && r.suggestion.confidence !== "tinggi") || (!r.fs_confirmed && r.fs_suggestion.confidence !== "tinggi");
}

/** Map to save: only accounts with a category. */
export function toAccountMap(draft: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(draft).filter(([, c]) => c));
}

export function coverage(rows: AccountRow[], draft: Record<string, string>): { mapped: number; total: number } {
  return { mapped: rows.filter((r) => draft[r.account]).length, total: rows.length };
}

/** Disabled rules to save; throws when a disabled rule has no reason. */
export function disabledRules(rules: AccountRule[]): { debit: string; credit: string; reason: string }[] {
  return rules
    .filter((r) => !r.enabled)
    .map((r) => {
      const reason = (r.disabled_reason ?? "").trim();
      if (!reason) throw new Error(`Isi alasan menonaktifkan aturan Dr ${r.debit} – Cr ${r.credit}.`);
      return { debit: r.debit, credit: r.credit, reason };
    });
}

/** The params form only edits some keys: keep the others (account map, disabled rules…). */
export function mergeScreening<T extends object>(saved: object | undefined, edited: T): T {
  return { ...(saved ?? {}), ...edited };
}
