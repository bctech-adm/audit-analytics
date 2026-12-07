// Pure helpers for the working-paper screens (mirror apps/api/app/workpaper.py).
import type { Attributes, Tick } from "./types";

export const ATTRS: { key: keyof Attributes; label: string }[] = [
  { key: "A", label: "A. Dok. pendukung" },
  { key: "B", label: "B. Otorisasi" },
  { key: "C", label: "C. Akun & periode" },
  { key: "D", label: "D. Nilai akurat" },
  { key: "E", label: "E. Rasional bisnis" },
];
export const TICKS: Exclude<Tick, null>[] = ["✓", "✗", "N/A"];
// Mirrors api/app/workpaper.py SIGNOFF_SLOTS; the server enforces it, this only greys out buttons.
export const SIGNOFF_ROLES: { key: string; label: string; level: string; minRole: string }[] = [
  { key: "prepared", label: "Disusun oleh", level: "Disusun", minRole: "staff" },
  { key: "senior", label: "Direviu oleh (Senior)", level: "Direviu", minRole: "senior" },
  { key: "manager", label: "Direviu oleh (Manajer)", level: "Direviu", minRole: "manager" },
  { key: "partner", label: "Direviu oleh (Partner)", level: "Disetujui", minRole: "partner" },
  { key: "eqr", label: "Direviu oleh (EQR, jika ada)", level: "Disetujui", minRole: "partner" },
];
const ROLE_RANK: Record<string, number> = { staff: 1, senior: 2, manager: 3, partner: 4 };
export const roleCanSign = (role: string | undefined, minRole: string) =>
  (ROLE_RANK[role ?? ""] ?? 0) >= ROLE_RANK[minRole];
export const NOTE_STATUS: Record<string, string> = { open: "Terbuka", answered: "Dijawab", closed: "Ditutup" };
/** Mirrors api review_note_error: closing/reopening is for the note's opener or a manager/partner. */
export const canCloseNote = (openedBy: string | undefined, me: { id: string; role: string } | null) =>
  !!me && (openedBy === me.id || roleCanSign(me.role, "manager"));
export const TOPSIDE_TYPES = ["Penyesuaian akhir periode", "Top-side", "Reklasifikasi", "Eliminasi konsolidasi"];
export const CATEGORIES = ["Salah saji", "Defisiensi pengendalian", "Indikasi kecurangan", "Lainnya"];
export const CHANNELS = [
  "SAD – usulan koreksi (SA 450)",
  "Management letter (SA 265)",
  "Komunikasi TCWG (SA 260/240)",
  "Tidak perlu",
];

/** KKP "Hasil (auto)": any ✗ -> Pengecualian; all five filled -> Memuaskan. */
export function attributeResult(attrs: Attributes | undefined): "Pengecualian" | "Memuaskan" | "Belum selesai" {
  const vals = ATTRS.map((a) => attrs?.[a.key] ?? null);
  if (vals.includes("✗")) return "Pengecualian";
  if (vals.every(Boolean)) return "Memuaskan";
  return "Belum selesai";
}

/** Status for StatusLine: Pengecualian = critical, Memuaskan = good, else none. */
export function resultStatus(result: string): "good" | "critical" | "none" {
  return result === "Pengecualian" ? "critical" : result === "Memuaskan" ? "good" : "none";
}

/** "1.750.000.000" / "1750000000" -> 1750000000; blank -> null. */
export function parseAmount(text: string): number | null {
  const t = text.trim();
  if (!t) return null;
  const neg = /^\(.*\)$|^-/.test(t);
  const digits = t.replace(/[^\d]/g, "");
  return digits ? (neg ? -1 : 1) * Number(digits) : null;
}
