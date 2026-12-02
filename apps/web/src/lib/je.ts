// Pure helpers for the journal-entry testing dashboard.
import type { AccountPair, ContraPair, EngagementRun, EngagementUpload, JournalHit } from "./types";

const ID_INT = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 0 });
const ID_1 = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });

/** Full rupiah amount, Indonesian grouping: Rp1.750.000.000 (negatives in parentheses). */
export function formatRp(v: number | string | null | undefined): string {
  if (v === null || v === undefined || v === "") return "-";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  const s = `Rp${ID_INT.format(Math.abs(Math.round(n)))}`;
  return n < 0 ? `(${s})` : s;
}

/** Short rupiah for tiles/axes: Rp1,75 M (miliar), Rp125 jt, Rp4,5 T. */
export function formatRpShort(v: number | string | null | undefined): string {
  if (v === null || v === undefined || v === "") return "-";
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  const a = Math.abs(n);
  const [div, unit] =
    a >= 1e12 ? [1e12, " T"] : a >= 1e9 ? [1e9, " M"] : a >= 1e6 ? [1e6, " jt"] : a >= 1e3 ? [1e3, " rb"] : [1, ""];
  const s = `Rp${ID_1.format(a / div)}${unit}`;
  return n < 0 ? `-${s}` : s;
}

export function formatInt(v: number | null | undefined): string {
  return v === null || v === undefined ? "-" : ID_INT.format(v);
}

/** "2026-12-31" -> "31/12/2026" (no timezone shifts). */
export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "-";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

/** "2026-03" -> "Mar 26". */
export function formatMonth(ym: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1].slice(2)}` : ym;
}

/** "4, 41 ,," -> ["4", "41"] */
export function parseList(text: string): string[] {
  return text
    .split(/[,;\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** One pair per line: "12 > 6 Dr Piutang – Cr Beban" (debit prefix > credit prefix label). */
export function parsePairs(text: string): AccountPair[] {
  const out: AccountPair[] = [];
  for (const line of text.split("\n")) {
    const m = /^\s*(\w+)\s*>\s*(\w+)\s*(.*)$/.exec(line);
    if (!m) {
      if (line.trim()) throw new Error(`Format kombinasi akun tidak valid: "${line.trim()}" (contoh: 12 > 6 Dr Piutang – Cr Beban)`);
      continue;
    }
    out.push({ debit_prefix: m[1], credit_prefix: m[2], label: m[3].trim() });
  }
  return out;
}

export function formatPairs(pairs: AccountPair[] | undefined): string {
  return (pairs ?? []).map((p) => `${p.debit_prefix} > ${p.credit_prefix} ${p.label ?? ""}`.trim()).join("\n");
}

/** Same keys as CATEGORIES in audit_engine/tests/_contra.py (the API rejects others). */
export const ACCOUNT_CATEGORIES = [
  "kas",
  "piutang",
  "persediaan",
  "aset_tetap",
  "utang_usaha",
  "ekuitas",
  "pendapatan",
  "beban",
];

/** One category per line: "kas: 1101, 1102". Repeated categories are merged. */
export function parseCategories(text: string): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    const [name, ...rest] = line.split(":");
    const cat = name.trim().toLowerCase().replace(/\s+/g, "_");
    const prefixes = parseList(rest.join(":"));
    if (!ACCOUNT_CATEGORIES.includes(cat) || !prefixes.length)
      throw new Error(`Kategori akun tidak valid: "${line.trim()}" (contoh: kas: 1101, 1102)`);
    out[cat] = [...(out[cat] ?? []), ...prefixes];
  }
  return out;
}

export function formatCategories(cats: Record<string, string[]> | undefined): string {
  return ACCOUNT_CATEGORIES.filter((c) => cats?.[c]?.length)
    .map((c) => `${c}: ${cats![c].join(", ")}`)
    .join("\n");
}

/** Every account that appears in a pair, sorted by account number. */
export function accountsOf(pairs: ContraPair[]): { account: string; name: string | null }[] {
  const m = new Map<string, string | null>();
  for (const p of pairs) {
    m.set(p.debit_account, p.debit_name);
    m.set(p.credit_account, p.credit_name);
  }
  return [...m].map(([account, name]) => ({ account, name })).sort((a, b) => (a.account < b.account ? -1 : 1));
}

/** Counterparts of one account, largest amount first: debit = the account is on the debit side. */
export function contraOf(pairs: ContraPair[], account: string): { debit: ContraPair[]; credit: ContraPair[] } {
  const byAmount = (a: ContraPair, b: ContraPair) => b.amount - a.amount;
  return {
    debit: pairs.filter((p) => p.debit_account === account).sort(byAmount),
    credit: pairs.filter((p) => p.credit_account === account).sort(byAmount),
  };
}

/** Journals hitting a criterion (all when code is null), keeping the server order. */
export function filterJournals<T extends JournalHit>(journals: T[], code: string | null, minCriteria = 1): T[] {
  return journals.filter((j) => (code === null || j.criteria.includes(code)) && j.criteria_count >= minCriteria);
}

/** Most recent run (any status) on the latest general-ledger upload of an engagement. */
export function latestGlRun(runs: EngagementRun[], uploads: EngagementUpload[]): EngagementRun | null {
  const gl = new Set(uploads.filter((u) => u.template_code === "general-ledger").map((u) => u.id));
  return runs.find((r) => gl.has(r.upload_id)) ?? null;
}

/** Latest ingested upload of a template code (uploads are newest first). */
export function latestDataset(uploads: EngagementUpload[], code: string): EngagementUpload | null {
  return uploads.find((u) => u.template_code === code && !!u.dataset_sha256) ?? null;
}

/** Upper bound for a value axis: 1/1.5/2/2.5/3/4/5/6/8 × 10^k at or above max. */
export function niceMax(max: number): number {
  if (max <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(max));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= max) return m * p;
  return 10 * p;
}
