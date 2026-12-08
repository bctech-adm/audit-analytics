// Pure helpers for A3 tick marks & cross-references (mirror audit_engine/tickmarks.py).
import type { TargetKind, TickmarkData, Workpaper } from "./types";

export const TARGET_KINDS: Record<TargetKind, string> = {
  je_test: "JE-4",
  topside: "JE-5",
  finding: "JE-6",
  fs_line: "Baris LK",
  adjustment: "Penyesuaian",
};
// Where each target kind is shown in the web (KKP tab for the working-paper kinds).
const PAGES: Record<TargetKind, { page: string; tab?: "je4" | "je5" | "je6" }> = {
  je_test: { page: "kertas-kerja", tab: "je4" },
  topside: { page: "kertas-kerja", tab: "je5" },
  finding: { page: "kertas-kerja", tab: "je6" },
  fs_line: { page: "lead-sheet" },
  adjustment: { page: "penyesuaian" },
};

export function parseTarget(target: string): { kind: TargetKind; ref: string } | null {
  const i = target.indexOf(":");
  const kind = target.slice(0, i) as TargetKind;
  const ref = target.slice(i + 1).trim();
  return i > 0 && kind in TARGET_KINDS && ref ? { kind, ref } : null;
}

/** "finding:2" -> "JE-6 2". */
export function targetLabel(target: string): string {
  const t = parseTarget(target);
  return t ? `${TARGET_KINDS[t.kind]} ${t.ref}` : target;
}

/** Link that opens the page (and KKP tab) showing the target, scrolled to its row. */
export function targetHref(engagementId: string, target: string): string {
  const t = parseTarget(target);
  return t ? `/engagements/${engagementId}/${PAGES[t.kind].page}#${encodeURIComponent(target)}` : "#";
}

/** KKP tab of a working-paper target (kertas-kerja page), else null. */
export function targetTab(target: string): "je4" | "je5" | "je6" | null {
  const t = parseTarget(target);
  return (t && PAGES[t.kind].tab) || null;
}

export function marksOf(wp: Workpaper, target: string): TickmarkData | null {
  return wp.entries.tickmark.find((m) => m.ref === target)?.data ?? null;
}

/** Outgoing cross-refs (with their entry ref, for deleting) and backlinks of a target. */
export function linksOf(wp: Workpaper, target: string): { out: { ref: string; to: string }[]; back: string[] } {
  return {
    out: wp.entries.xref.filter((x) => x.data.from_ref === target).map((x) => ({ ref: x.ref, to: x.data.to_ref })),
    back: wp.backlinks[target] ?? [],
  };
}
