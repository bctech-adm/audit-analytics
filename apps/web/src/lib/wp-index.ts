// C4 working-paper index helpers.
import type { IndexSign, IndexStatus } from "./types";

export const STATUS_LABEL: Record<IndexStatus, string> = {
  not_started: "Belum mulai",
  in_progress: "Berjalan",
  done: "Selesai",
};

export const STATUS_TONE: Record<IndexStatus, "none" | "warning" | "good"> = {
  not_started: "none",
  in_progress: "warning",
  done: "good",
};

// Page (under /engagements/{id}) that holds each KKP ref; "" = the engagement dashboard.
const REF_PAGE: Record<string, string> = {
  "JE-0": "kertas-kerja", "JE-1": "kertas-kerja", "JE-4": "kertas-kerja", "JE-5": "kertas-kerja", "JE-6": "kertas-kerja",
  "JE-2": "", "JE-2B": "", "JE-3": "", "JE-3B": "",
  C2: "materialitas", LS: "lead-sheet", AR: "analitis", AJE: "penyesuaian", SAD: "sad",
  RR: "risiko", CL: "tahapan", EV: "bukti",
};

export function refHref(engagementId: string, ref: string): string {
  const page = REF_PAGE[ref] ?? "";
  return `/engagements/${engagementId}${page ? `/${page}` : ""}`;
}

/** "Ani · 2026-12-01 (manager, kedaluwarsa)" or "—". */
export function signText(s: IndexSign | null): string {
  if (!s || !s.name) return "—";
  const tags = [s.slot, s.stale ? "kedaluwarsa" : null].filter(Boolean).join(", ");
  return `${s.name}${s.date ? ` · ${s.date}` : ""}${tags ? ` (${tags})` : ""}`;
}
