// Pure helpers for the working-paper screens (mirror apps/api/app/workpaper.py).
import { useSyncExternalStore } from "react";
import type { Attributes, Tick } from "./types";

export const ATTRS: { key: keyof Attributes; label: string }[] = [
  { key: "A", label: "A. Dok. pendukung" },
  { key: "B", label: "B. Otorisasi" },
  { key: "C", label: "C. Akun & periode" },
  { key: "D", label: "D. Nilai akurat" },
  { key: "E", label: "E. Rasional bisnis" },
];
export const TICKS: Exclude<Tick, null>[] = ["✓", "✗", "N/A"];
export const SIGNOFF_ROLES: { key: string; label: string }[] = [
  { key: "prepared", label: "Disusun oleh" },
  { key: "senior", label: "Direviu oleh (Senior)" },
  { key: "manager", label: "Direviu oleh (Manajer)" },
  { key: "partner", label: "Direviu oleh (Partner)" },
  { key: "eqr", label: "Direviu oleh (EQR, jika ada)" },
];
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

// The reviewer's name is remembered per browser (until real user auth exists).
const AUTHOR_KEY = "wp-author";
const listeners = new Set<() => void>();

export function setAuthor(name: string) {
  localStorage.setItem(AUTHOR_KEY, name);
  listeners.forEach((l) => l());
}

export function useAuthor(): string {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => localStorage.getItem(AUTHOR_KEY) ?? "",
    () => "",
  );
}
