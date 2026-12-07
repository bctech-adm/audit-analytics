// Pure helpers of the engagement dashboard: filters, aggregates and the attention list.
import { formatInt, formatRpShort } from "./je";
import type { JournalHit, Overview } from "./types";

export type Journal = JournalHit & { row_refs: number[] };
export type Tab = "ringkasan" | "risiko" | "lawan" | "saldo" | "data";

export interface JournalFilter {
  month: string | null; // "2024-03"
  criterion: string | null;
  account: string | null;
  minCriteria: number;
  text: string;
}

export const NO_FILTER: JournalFilter = { month: null, criterion: null, account: null, minCriteria: 1, text: "" };

const touches = (j: JournalHit, account: string) =>
  j.debit_accounts.includes(account) || j.credit_accounts.includes(account);

export function applyFilter(journals: Journal[], f: JournalFilter): Journal[] {
  const q = f.text.trim().toLowerCase();
  return journals.filter(
    (j) =>
      (!f.month || j.posting_date.startsWith(f.month)) &&
      (!f.criterion || j.criteria.includes(f.criterion)) &&
      (!f.account || touches(j, f.account)) &&
      j.criteria_count >= f.minCriteria &&
      (!q ||
        [j.journal_no, j.description, j.created_by, j.approved_by, ...j.debit_accounts, ...j.credit_accounts].some((v) =>
          v?.toLowerCase().includes(q),
        )),
  );
}

export type SortKey = "criteria_count" | "debit_total" | "posting_date" | "journal_no";

export function sortJournals(journals: Journal[], key: SortKey, desc: boolean): Journal[] {
  const sign = desc ? -1 : 1;
  return [...journals].sort((a, b) => {
    const [x, y] = [a[key], b[key]];
    return x === y ? (a.journal_no < b.journal_no ? -1 : 1) : x < y ? -sign : sign;
  });
}

export interface HeatCell {
  count: number;
  value: number;
}

/** Flagged journals per criterion and month. */
export function heatmap(journals: Journal[], criteria: string[], months: string[]): HeatCell[][] {
  const row = new Map(criteria.map((c, i) => [c, i]));
  const col = new Map(months.map((m, i) => [m, i]));
  const cells = criteria.map(() => months.map(() => ({ count: 0, value: 0 })));
  for (const j of journals) {
    const m = col.get(j.posting_date.slice(0, 7));
    if (m === undefined) continue;
    for (const c of j.criteria) {
      const r = row.get(c);
      if (r === undefined) continue;
      cells[r][m].count += 1;
      cells[r][m].value += j.debit_total;
    }
  }
  return cells;
}

export const HEAT_STEPS = 6;

/** 0 = empty, 1..HEAT_STEPS = darker; square root so that small counts stay distinguishable. */
export function heatStep(count: number, max: number): number {
  if (count <= 0 || max <= 0) return 0;
  return Math.max(1, Math.ceil(Math.sqrt(count / max) * HEAT_STEPS));
}

export interface AccountCount {
  account: string;
  count: number;
}

/** Accounts touched by the most journals. */
export function topAccounts(journals: Journal[], n: number): AccountCount[] {
  const counts = new Map<string, number>();
  for (const j of journals)
    for (const a of new Set([...j.debit_accounts, ...j.credit_accounts])) counts.set(a, (counts.get(a) ?? 0) + 1);
  return [...counts]
    .map(([account, count]) => ({ account, count }))
    .sort((a, b) => b.count - a.count || (a.account < b.account ? -1 : 1))
    .slice(0, n);
}

/** Flagged journals per month ("2024-03" -> count). */
export function flaggedByMonth(journals: Journal[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const j of journals) {
    const m = j.posting_date.slice(0, 7);
    out.set(m, (out.get(m) ?? 0) + 1);
  }
  return out;
}

export interface Attention {
  level: "critical" | "warning" | "none";
  title: string;
  detail: string;
  tab: Tab;
}

/** What the auditor should look at first; only facts of the run, most severe first. */
export function attention(ov: Overview): Attention[] {
  const { je_balance: bal, je_risk_screening: scr, tb_rollforward: rf } = ov.summaries;
  const { gl_running_balance: glb, contra_accounts: contra } = ov.summaries;
  const out: Attention[] = [];
  if (bal && bal.data.unbalanced_count > 0)
    out.push({
      level: "critical",
      title: `${formatInt(bal.data.unbalanced_count)} jurnal tidak seimbang`,
      detail: bal.data.derived_journal_count
        ? "No Jurnal dibentuk sistem: periksa dulu aturan pengelompokannya."
        : "Total debit dan kredit per nomor jurnal berbeda.",
      tab: "saldo",
    });
  if (rf && rf.data.exception_count > 0)
    out.push({
      level: "critical",
      title: `${formatInt(rf.data.exception_count)} akun berselisih di rollforward`,
      detail: "Saldo awal + mutasi GL tidak sama dengan saldo akhir TB.",
      tab: "saldo",
    });
  if (glb?.data.break_count)
    out.push({
      level: "critical",
      title: `Saldo berjalan putus di ${formatInt(glb.data.break_count)} akun`,
      detail: "Ada baris buku besar yang hilang atau berubah.",
      tab: "saldo",
    });
  if (scr && scr.data.priority_journals > 0)
    out.push({
      level: "warning",
      title: `${formatInt(scr.data.priority_journals)} jurnal prioritas`,
      detail: `Terkena ≥${scr.data.priority_min_criteria} kriteria risiko, diuji 100% di JE-4.`,
      tab: "risiko",
    });
  if (contra && contra.data.anomaly_count > 0)
    out.push({
      level: "warning",
      title: `${formatInt(contra.data.anomaly_count)} pasangan akun anomali`,
      detail: `Dari ${formatInt(contra.data.pair_count)} pasangan debit–kredit.`,
      tab: "lawan",
    });
  if (glb?.data.conflict_count)
    out.push({
      level: "warning",
      title: `${formatInt(glb.data.conflict_count)} konflik nomor/nama akun`,
      detail: "Satu nomor untuk beberapa nama akun, atau sebaliknya.",
      tab: "saldo",
    });
  const untestable = scr?.data.criteria.filter((c) => c.untestable) ?? [];
  if (untestable.length)
    out.push({
      level: "none",
      title: `${untestable.map((c) => c.code).join(", ")} tidak dapat diuji`,
      detail: "Kolom yang dibutuhkan kosong di data GL; minta ke klien.",
      tab: "risiko",
    });
  if (!rf)
    out.push({
      level: "none",
      title: "Kelengkapan GL belum terbukti",
      detail: "Neraca Saldo (TB) belum diuji pada run ini.",
      tab: "saldo",
    });
  if (bal?.data.derived_journal_count)
    out.push({
      level: "none",
      title: "No Jurnal dibentuk sistem",
      detail: `${formatInt(bal.data.derived_journal_count)} nomor AUTO-… tidak berasal dari klien.`,
      tab: "saldo",
    });
  return out;
}

/** Criteria that were really tested, of all criteria. */
export function coverage(ov: Overview): { tested: number; total: number } {
  const c = ov.summaries.je_risk_screening?.data.criteria ?? [];
  return { tested: c.filter((x) => x.used).length, total: c.length };
}

export const heatLabel = (c: HeatCell) => `${formatInt(c.count)} jurnal · ${formatRpShort(c.value)}`;
