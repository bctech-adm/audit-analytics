"use client";

// Hand-written SVG/HTML charts (no chart library, see docs/DECISIONS.md).
// Single series -> one sequential hue (var(--series)), no legend; hover tooltip on every mark.
import { useState } from "react";
import { formatInt, formatMonth, formatRp, formatRpShort, niceMax } from "@/lib/je";
import type { CriterionResult, MonthPoint } from "@/lib/types";

const H = 300;
const PAD = { top: 24, right: 8, bottom: 24, left: 64 };

type Metric = "debit" | "journals" | "flagged";
const METRICS: [Metric, string][] = [
  ["debit", "Nilai debit"],
  ["journals", "Jumlah jurnal"],
  ["flagged", "Jurnal berisiko"],
];

/** One measure per posting month as columns; click a month to open its journals. */
export function MonthlyColumns({
  data,
  flagged,
  onSelect,
}: {
  data: MonthPoint[];
  flagged: Map<string, number>;
  onSelect: (month: string) => void;
}) {
  const [metric, setMetric] = useState<Metric>("debit");
  const [hover, setHover] = useState<number | null>(null);
  if (data.length === 0) return <p className="muted text-sm">Tidak ada data tanggal posting.</p>;

  const value = (d: MonthPoint) => (metric === "flagged" ? (flagged.get(d.month) ?? 0) : d[metric]);
  const show = (v: number) => (metric === "debit" ? formatRpShort(v) : formatInt(v));
  const W = Math.max(480, data.length * 48 + PAD.left + PAD.right);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const top1 = Math.max(...data.map(value));
  const max = niceMax(top1) || 1;
  const band = plotW / data.length;
  const barW = Math.min(24, band * 0.6);
  const y = (v: number) => PAD.top + plotH - (v / max) * plotH;
  const hovered = hover === null ? null : data[hover];

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2 mb-0">{METRICS.find(([k]) => k === metric)![1]} per bulan posting</h2>
        <div className="flex gap-1" role="group" aria-label="Ukuran grafik">
          {METRICS.map(([k, label]) => (
            <button key={k} className={`chip ${metric === k ? "chip-on" : ""}`} aria-pressed={metric === k} onClick={() => setMetric(k)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <p className="muted min-h-8 text-xs" aria-hidden>
        {hovered ? (
          <>
            <b className="text-foreground">{show(value(hovered))}</b> · {formatMonth(hovered.month)} · debit{" "}
            {formatRp(hovered.debit)} · {formatInt(hovered.journals)} jurnal, {formatInt(flagged.get(hovered.month) ?? 0)}{" "}
            berisiko
          </>
        ) : (
          "Arahkan kursor untuk rincian; klik bulan untuk membuka jurnal berisikonya."
        )}
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="group" aria-label="Grafik per bulan posting">
        {[0, max / 2, max].map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={PAD.left - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">
              {show(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const v = value(d);
          const x = PAD.left + i * band + (band - barW) / 2;
          const top = y(v);
          const h = Math.max(0, PAD.top + plotH - top);
          const r = Math.min(4, h);
          // rounded data-end (top), square at the baseline
          const path = `M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} Q${x + barW},${top} ${x + barW},${top + r} V${top + h} Z`;
          return (
            <g key={d.month}>
              <path d={path} fill="var(--series)" opacity={hover === null || hover === i ? 1 : 0.45} />
              {v === top1 && v > 0 && (
                <text x={x + barW / 2} y={top - 6} textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--foreground)">
                  {show(v)}
                </text>
              )}
              <text x={x + barW / 2} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--muted)">
                {formatMonth(d.month)}
              </text>
              <rect
                x={PAD.left + i * band}
                y={PAD.top}
                width={band}
                height={plotH + PAD.bottom}
                fill="transparent"
                className="cursor-pointer"
                role="button"
                tabIndex={0}
                aria-label={`${formatMonth(d.month)}: debit ${formatRp(d.debit)}, ${d.journals} jurnal, ${flagged.get(d.month) ?? 0} berisiko`}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                onClick={() => onSelect(d.month)}
                onKeyDown={(e) => {
                  if (e.key !== "Enter" && e.key !== " ") return;
                  e.preventDefault();
                  onSelect(d.month);
                }}
              />
            </g>
          );
        })}
      </svg>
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
                on ? "bg-selected" : "hover:bg-hover"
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
