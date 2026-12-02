"use client";

// Hand-written SVG/HTML charts (no chart library, see docs/DECISIONS.md).
// Single series -> one sequential hue (var(--series)), no legend; hover tooltip on every mark.
import { useState } from "react";
import { formatInt, formatMonth, formatRp, formatRpShort, niceMax } from "@/lib/je";
import type { CriterionResult, MonthPoint } from "@/lib/types";

const H = 190;
const PAD = { top: 12, right: 8, bottom: 24, left: 64 };

/** Monthly posting volume (total debit) as columns. */
export function MonthlyColumns({ data }: { data: MonthPoint[] }) {
  const [hover, setHover] = useState<number | null>(null);
  if (data.length === 0) return <p className="muted text-sm">Tidak ada data tanggal posting.</p>;

  const W = Math.max(360, data.length * 44 + PAD.left + PAD.right);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const max = niceMax(Math.max(...data.map((d) => d.debit)));
  const band = plotW / data.length;
  const barW = Math.min(24, band * 0.6);
  const y = (v: number) => PAD.top + plotH - (v / max) * plotH;
  const ticks = [0, max / 2, max];
  const hovered = hover === null ? null : data[hover];

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Total debit per bulan posting">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={PAD.left - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
              {formatRpShort(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const x = PAD.left + i * band + (band - barW) / 2;
          const top = y(d.debit);
          const h = Math.max(0, PAD.top + plotH - top);
          const r = Math.min(4, h);
          // rounded data-end (top), square at the baseline
          const path = `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${top + h} Z`;
          return (
            <g key={d.month}>
              <path d={path} fill="var(--series)" opacity={hover === null || hover === i ? 1 : 0.45} />
              <text x={x + barW / 2} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--muted)">
                {formatMonth(d.month)}
              </text>
              <rect
                x={PAD.left + i * band}
                y={PAD.top}
                width={band}
                height={plotH}
                fill="transparent"
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
              >
                <title>{`${formatMonth(d.month)}: ${formatRp(d.debit)}`}</title>
              </rect>
            </g>
          );
        })}
      </svg>
      {hovered && (
        <div
          className="pointer-events-none absolute top-0 rounded-md border border-black/10 bg-background px-2 py-1 text-xs shadow-sm dark:border-white/20"
          style={{ left: `${(((hover ?? 0) + 0.5) * band + PAD.left) / W * 100}%`, transform: "translateX(-50%)" }}
        >
          <div className="font-medium">{formatMonth(hovered.month)}</div>
          <div className="tabular-nums">Debit {formatRp(hovered.debit)}</div>
          <div className="muted tabular-nums">
            {formatInt(hovered.journals)} jurnal · {formatInt(hovered.lines)} baris
          </div>
        </div>
      )}
    </div>
  );
}

/** K1–K11 journal counts as horizontal bars; click a row to filter the journal list. */
export function CriteriaBars({
  criteria,
  selected,
  onSelect,
}: {
  criteria: CriterionResult[];
  selected: string | null;
  onSelect: (code: string | null) => void;
}) {
  const max = Math.max(1, ...criteria.map((c) => c.journal_count));
  return (
    <ul className="space-y-1.5">
      {criteria.map((c) => {
        const on = selected === c.code;
        const pct = (c.journal_count / max) * 100;
        return (
          <li key={c.code}>
            <button
              type="button"
              disabled={!c.used}
              onClick={() => onSelect(on ? null : c.code)}
              title={c.used ? `${c.code}: ${c.journal_count} jurnal, nilai baris ${formatRp(c.line_value)}` : c.untestable ? `${c.code} tidak dapat diuji: ${c.untestable}` : `${c.code} tidak dipakai (parameter belum diisi)`}
              className={`grid w-full grid-cols-[2.5rem_minmax(0,14rem)_1fr] items-center gap-2 rounded-md px-1 py-0.5 text-left text-sm ${
                on ? "bg-blue-50 dark:bg-blue-950" : "hover:bg-black/5 dark:hover:bg-white/10"
              } disabled:cursor-default disabled:opacity-50 disabled:hover:bg-transparent`}
            >
              <span className="font-mono text-xs font-semibold">{c.code}</span>
              <span className="truncate text-xs">{c.label}</span>
              <span className="flex items-center gap-2">
                {c.used ? (
                  <>
                    <span
                      className="h-3 rounded-r-[4px]"
                      style={{ width: `${Math.max(pct * 0.75, c.journal_count ? 1 : 0)}%`, background: "var(--series)" }}
                    />
                    <span className="whitespace-nowrap text-xs tabular-nums">
                      <b>{formatInt(c.journal_count)}</b> <span className="muted">· {formatRpShort(c.line_value)}</span>
                    </span>
                  </>
                ) : (
                  <span className="muted text-xs italic">
                    {c.untestable ? `tidak dapat diuji – ${c.untestable}` : "tidak dipakai (parameter belum diisi)"}
                  </span>
                )}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
