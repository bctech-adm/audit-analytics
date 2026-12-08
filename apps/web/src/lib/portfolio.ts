// C6 partner portfolio helpers.
import type { PortfolioRow } from "./types";
import { STAGE_LABELS } from "./format";

// Sign-off levels of the KKP Uji Jurnal (audit_engine.portfolio.SIGNOFF_LEVELS).
const SIGNOFF_LABELS = ["Belum diparaf", "Disusun", "Direviu", "Disetujui"];

export function signoffText(r: PortfolioRow): string {
  return `${SIGNOFF_LABELS[r.signoff_level] ?? r.signoff_level} (${r.signoff_level}/${r.signoff_levels})`;
}

/** "12 hari lagi", "Hari ini", "Lewat 3 hari", or "—" when no report date is set. */
export function daysText(days: number | null): string {
  if (days === null) return "—";
  if (days === 0) return "Hari ini";
  return days > 0 ? `${days} hari lagi` : `Lewat ${-days} hari`;
}

/** Overdue or due within 14 days (and not yet archived). */
export function isUrgent(r: PortfolioRow): boolean {
  return r.days_to_report !== null && r.days_to_report <= 14 && r.stage !== "archived";
}

/** Engagement count per stage, in stage order, including empty stages. */
export function countByStage(rows: PortfolioRow[]): [string, string, number][] {
  return Object.entries(STAGE_LABELS).map(([stage, label]) => [
    stage,
    label,
    rows.filter((r) => r.stage === stage).length,
  ]);
}
