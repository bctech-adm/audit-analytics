"use client";

// A3 tick marks & cross-references shown inline on a working-paper row: the marks (hover = legend
// meaning), outgoing refs and backlinks as clickable links, and a link to edit them.
import Link from "next/link";
import { useEffect } from "react";
import { linksOf, marksOf, targetHref, targetLabel } from "@/lib/tickmarks";
import type { Workpaper } from "@/lib/types";

/** Link to a target; on the same page only the hash changes, so useHashTarget can react. */
function RefLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="whitespace-nowrap underline"
      onClick={(e) => {
        const [path, hash] = href.split("#");
        if (path === window.location.pathname) {
          e.preventDefault();
          window.location.hash = hash;
        }
      }}
    >
      {children}
    </Link>
  );
}

export function TickMarks({ eid, wp, target }: { eid: string; wp: Workpaper; target: string }) {
  const m = marksOf(wp, target);
  const { out, back } = linksOf(wp, target);
  const meaning = Object.fromEntries(wp.legend.map((l) => [l.symbol, l.meaning]));
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
      {m?.symbols.map((s) => (
        <span key={s} title={meaning[s] ?? "simbol tidak ada di legenda"} className="font-semibold">
          {s}
        </span>
      ))}
      {m?.note && (
        <span className="muted max-w-48 truncate" title={m.note}>
          {m.note}
        </span>
      )}
      {out.map((x) => (
        <RefLink key={x.ref} href={targetHref(eid, x.to)}>
          → {targetLabel(x.to)}
        </RefLink>
      ))}
      {back.map((f) => (
        <RefLink key={f} href={targetHref(eid, f)}>
          ← {targetLabel(f)}
        </RefLink>
      ))}
      <Link
        href={`/engagements/${eid}/tickmark#${encodeURIComponent(target)}`}
        className="muted hover:underline"
        title="Ubah tick mark & referensi silang"
      >
        ✎
      </Link>
    </span>
  );
}

/** Reacts to "#kind:ref" in the URL (on load once `ready`, and on every hash change): calls
 * `onTarget` (e.g. to switch KKP tab), then scrolls the row with that id into view. */
export function useHashTarget(ready: boolean, onTarget?: (target: string) => void) {
  useEffect(() => {
    if (!ready) return;
    function go() {
      const t = decodeURIComponent(window.location.hash.slice(1));
      if (!t) return;
      onTarget?.(t);
      setTimeout(() => document.getElementById(t)?.scrollIntoView({ block: "center" }), 50);
    }
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, [ready, onTarget]);
}
