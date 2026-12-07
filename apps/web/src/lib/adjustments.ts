// Pure helpers for the adjustments screen (mirror audit_engine/adjustments.py check_lines).
import { parseAmount } from "./workpaper";
import type { AdjustmentData, AdjustmentLine, AdjustmentType } from "./types";

export const ADJ_TYPES: { key: AdjustmentType; label: string }[] = [
  { key: "AJE", label: "AJE · koreksi audit" },
  { key: "RJE", label: "RJE · reklasifikasi" },
  { key: "PAJE", label: "PAJE · tidak dikoreksi (tidak masuk TB disesuaikan)" },
];

export type DraftLine = { account: string; debit: string; credit: string };

export const emptyLine = (): DraftLine => ({ account: "", debit: "", credit: "" });

const cents = (n: number) => Math.round(n * 100);

/** Draft rows -> payload lines (blank rows dropped, amounts parsed, blank side = 0). */
export function toLines(draft: DraftLine[]): AdjustmentLine[] {
  return draft
    .filter((l) => l.account.trim() || l.debit.trim() || l.credit.trim())
    .map((l) => ({ account: l.account.trim(), debit: parseAmount(l.debit) ?? 0, credit: parseAmount(l.credit) ?? 0 }));
}

export function lineTotals(lines: AdjustmentLine[]): { debit: number; credit: number } {
  const d = lines.reduce((s, l) => s + cents(l.debit), 0);
  const c = lines.reduce((s, l) => s + cents(l.credit), 0);
  return { debit: d / 100, credit: c / 100 };
}

/** First reason the entry would be refused, or null (the server checks the same and more). */
export function lineError(lines: AdjustmentLine[]): string | null {
  if (lines.length < 2) return "Minimal dua baris.";
  for (const [i, l] of lines.entries()) {
    if (!l.account) return `Baris ${i + 1}: akun wajib diisi.`;
    if (l.debit < 0 || l.credit < 0) return `Baris ${i + 1}: debit/kredit tidak boleh negatif.`;
    if (cents(l.debit) > 0 === cents(l.credit) > 0) return `Baris ${i + 1}: isi debit atau kredit (salah satu).`;
  }
  const t = lineTotals(lines);
  return cents(t.debit) === cents(t.credit) ? null : "Jurnal tidak seimbang.";
}

/** Existing entry -> editable draft rows. */
export function toDraft(data: AdjustmentData): DraftLine[] {
  return data.lines.map((l) => ({
    account: l.account,
    debit: l.debit ? String(l.debit) : "",
    credit: l.credit ? String(l.credit) : "",
  }));
}
