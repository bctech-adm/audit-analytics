"use client";

// Flagged journals: one filter row, and charts + table that all follow it.
import { Fragment, useMemo, useState } from "react";
import { CriteriaBars } from "@/components/charts";
import { GlLines } from "@/components/gl-lines";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import {
  applyFilter,
  HEAT_STEPS,
  heatLabel,
  heatmap,
  heatStep,
  NO_FILTER,
  sortJournals,
  topAccounts,
  type Journal,
  type JournalFilter,
  type SortKey,
} from "@/lib/dashboard";
import { formatDay, formatInt, formatMonth, formatRp } from "@/lib/je";
import type { CriterionResult, RowsResponse } from "@/lib/types";

const PAGE = 50;
const TOP = 8;

export function RiskExplorer({
  journals,
  criteria,
  months,
  prio,
  names,
  filter,
  onFilter,
  glUploadId,
}: {
  journals: Journal[];
  criteria: CriterionResult[];
  months: string[];
  prio: number;
  names: Map<string, string>;
  filter: JournalFilter;
  onFilter: (f: JournalFilter) => void;
  glUploadId: string;
}) {
  const set = (p: Partial<JournalFilter>) => onFilter({ ...filter, ...p });
  const toggle = <K extends "month" | "criterion" | "account">(key: K, value: string | null) =>
    set({ [key]: filter[key] === value ? null : value });
  const shown = useMemo(() => applyFilter(journals, filter), [journals, filter]);
  // each chart ignores its own dimension, so the alternatives stay visible and clickable
  const forHeat = useMemo(() => applyFilter(journals, { ...filter, month: null, criterion: null }), [journals, filter]);
  const forBars = useMemo(() => applyFilter(journals, { ...filter, criterion: null }), [journals, filter]);
  const forAccounts = useMemo(() => applyFilter(journals, { ...filter, account: null }), [journals, filter]);
  const filtered = JSON.stringify(filter) !== JSON.stringify(NO_FILTER);
  const bars = criteria.map((c) => {
    const hits = forBars.filter((j) => j.criteria.includes(c.code));
    return { ...c, journal_count: hits.length, line_value: hits.reduce((s, j) => s + j.debit_total, 0) };
  });
  const used = criteria.filter((c) => c.used);

  return (
    <div className="space-y-5">
      <div className="sticky top-[6.2rem] z-10 -mt-5 bg-background pt-5 pb-1">
      <div className="card flex flex-wrap items-center gap-2 py-3 text-sm">
        <select
          className="input"
          aria-label="Bulan posting"
          value={filter.month ?? ""}
          onChange={(e) => set({ month: e.target.value || null })}
        >
          <option value="">Semua bulan</option>
          {months.map((m) => (
            <option key={m} value={m}>
              {formatMonth(m)}
            </option>
          ))}
        </select>
        <select
          className="input max-w-56"
          aria-label="Kriteria"
          value={filter.criterion ?? ""}
          onChange={(e) => set({ criterion: e.target.value || null })}
        >
          <option value="">Semua kriteria</option>
          {used.map((c) => (
            <option key={c.code} value={c.code}>
              {c.code} {c.label}
            </option>
          ))}
        </select>
        <button
          className={`chip ${filter.minCriteria > 1 ? "chip-on" : ""}`}
          aria-pressed={filter.minCriteria > 1}
          onClick={() => set({ minCriteria: filter.minCriteria > 1 ? 1 : prio })}
        >
          Prioritas ≥{prio} kriteria
        </button>
        {filter.account && (
          <button className="chip chip-on" onClick={() => set({ account: null })}>
            Akun {filter.account} ✕
          </button>
        )}
        <input
          className="input min-w-48 flex-1"
          type="search"
          aria-label="Cari jurnal"
          placeholder="Cari no jurnal, keterangan, akun, user…"
          value={filter.text}
          onChange={(e) => set({ text: e.target.value })}
        />
        {filtered && (
          <button className="btn-outline" onClick={() => onFilter(NO_FILTER)}>
            Atur ulang
          </button>
        )}
        <span className="muted whitespace-nowrap text-xs" role="status">
          <b className="text-foreground">{formatInt(shown.length)}</b> dari {formatInt(journals.length)} jurnal berisiko
        </span>
      </div>
      </div>

      <section className="card">
        <h2 className="h2 mb-1">Peta risiko per bulan</h2>
        <p className="muted mb-3 text-xs">Jumlah jurnal per kriteria dan bulan posting. Klik sel untuk menyaring.</p>
        <Heatmap
          journals={forHeat}
          criteria={used}
          months={months}
          filter={filter}
          onPick={(criterion, month) =>
            filter.criterion === criterion && filter.month === month
              ? set({ criterion: null, month: null })
              : set({ criterion, month })
          }
        />
      </section>

      <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
        <section className="card">
          <h2 className="h2 mb-1">Kriteria K1–K11 (JE-3)</h2>
          <p className="muted mb-3 text-xs">Jumlah jurnal · total debit jurnal yang terkena. Klik untuk menyaring.</p>
          <CriteriaBars criteria={bars} selected={filter.criterion} onSelect={(c) => set({ criterion: c })} />
        </section>
        <section className="card">
          <h2 className="h2 mb-1">Akun paling sering terkena</h2>
          <p className="muted mb-3 text-xs">Jumlah jurnal berisiko yang menyentuh akun. Klik untuk menyaring.</p>
          <AccountBars
            rows={topAccounts(forAccounts, TOP)}
            names={names}
            selected={filter.account}
            onSelect={(a) => toggle("account", a)}
          />
        </section>
      </div>

      <section className="card">
        <h2 className="h2">Daftar jurnal</h2>
        <JournalTable journals={shown} criterion={filter.criterion} glUploadId={glUploadId} />
      </section>
    </div>
  );
}

function Heatmap({
  journals,
  criteria,
  months,
  filter,
  onPick,
}: {
  journals: Journal[];
  criteria: CriterionResult[];
  months: string[];
  filter: JournalFilter;
  onPick: (criterion: string, month: string) => void;
}) {
  const [hover, setHover] = useState<[number, number] | null>(null);
  const codes = criteria.map((c) => c.code);
  const cells = heatmap(journals, codes, months);
  const max = Math.max(0, ...cells.flat().map((c) => c.count));
  if (!codes.length || !months.length) return <p className="muted text-sm">Tidak ada data.</p>;
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] table-fixed border-separate border-spacing-0.5 text-xs">
          <thead>
            <tr>
              <th className="w-40 sm:w-56" />
              {months.map((m) => (
                <th key={m} scope="col" className="muted pb-1 text-center font-normal">
                  {formatMonth(m)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {criteria.map((c, r) => (
              <tr key={c.code}>
                <th scope="row" className="truncate pr-2 text-left font-normal" title={c.label}>
                  <b className="font-mono">{c.code}</b> <span className="muted">{c.label}</span>
                </th>
                {cells[r].map((cell, m) => {
                  const on = filter.criterion === c.code && filter.month === months[m];
                  return (
                    <td key={months[m]} className="p-0">
                      <button
                        className={`heat heat-${heatStep(cell.count, max)} ${on ? "heat-on" : ""}`}
                        disabled={cell.count === 0}
                        aria-pressed={on}
                        aria-label={`${c.code} ${formatMonth(months[m])}: ${heatLabel(cell)}`}
                        onMouseEnter={() => setHover([r, m])}
                        onMouseLeave={() => setHover(null)}
                        onFocus={() => setHover([r, m])}
                        onBlur={() => setHover(null)}
                        onClick={() => onPick(c.code, months[m])}
                      >
                        {cell.count ? formatInt(cell.count) : "·"}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="muted flex flex-wrap items-center justify-between gap-2 text-xs">
        <span aria-hidden className="min-h-4">
          {hover ? (
            <>
              <b className="text-foreground">{heatLabel(cells[hover[0]][hover[1]])}</b> — {criteria[hover[0]].code}{" "}
              {criteria[hover[0]].label}, {formatMonth(months[hover[1]])}
            </>
          ) : (
            "Arahkan kursor ke sel untuk melihat nilainya."
          )}
        </span>
        <span className="flex items-center gap-1">
          sedikit
          {Array.from({ length: HEAT_STEPS }, (_, i) => (
            <span key={i} className={`h-3 w-5 rounded-sm heat-${i + 1}`} />
          ))}
          banyak ({formatInt(max)})
        </span>
      </div>
    </div>
  );
}

function AccountBars({
  rows,
  names,
  selected,
  onSelect,
}: {
  rows: { account: string; count: number }[];
  names: Map<string, string>;
  selected: string | null;
  onSelect: (account: string) => void;
}) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  if (!rows.length) return <p className="muted text-sm">Tidak ada jurnal.</p>;
  return (
    <ul className="space-y-1">
      {rows.map((r) => (
        <li key={r.account}>
          <button
            className={`w-full rounded-lg px-2 py-1.5 text-left hover:bg-hover ${selected === r.account ? "bg-selected" : ""}`}
            aria-pressed={selected === r.account}
            onClick={() => onSelect(r.account)}
          >
            <span className="flex items-baseline justify-between gap-2 text-xs">
              <span className="truncate">
                <b className="font-mono">{r.account}</b> {names.get(r.account)}
              </span>
              <b className="tabular-nums">{formatInt(r.count)}</b>
            </span>
            <span
              className="mt-1 block h-1.5 rounded-r-[4px]"
              style={{ width: `${Math.max(1, (100 * r.count) / max)}%`, background: "var(--series)" }}
            />
          </button>
        </li>
      ))}
    </ul>
  );
}

const COLUMNS: { key: SortKey | null; label: string; right?: boolean }[] = [
  { key: "journal_no", label: "No jurnal" },
  { key: "posting_date", label: "Tgl posting" },
  { key: null, label: "Akun debit" },
  { key: null, label: "Akun kredit" },
  { key: "debit_total", label: "Nilai", right: true },
  { key: "criteria_count", label: "Kriteria" },
  { key: null, label: "Pembuat / penyetuju" },
  { key: null, label: "Keterangan" },
];

function JournalTable({
  journals,
  criterion,
  glUploadId,
}: {
  journals: Journal[];
  criterion: string | null;
  glUploadId: string;
}) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "criteria_count", desc: true });
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<string | null>(null);
  const [lines, setLines] = useState<RowsResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const shown = useMemo(() => sortJournals(journals, sort.key, sort.desc), [journals, sort]);

  async function toggle(j: Journal) {
    if (open === j.journal_no) return setOpen(null);
    setOpen(j.journal_no);
    setLines(null);
    setErr(null);
    try {
      setLines(await api<RowsResponse>(`/uploads/${glUploadId}/rows?row_index=${j.row_refs.join(",")}`));
    } catch (e) {
      setErr(errorText(e));
    }
  }

  if (!shown.length) return <p className="muted text-sm">Tidak ada jurnal yang cocok dengan saringan.</p>;
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th
                  key={c.label}
                  className={c.right ? "text-right" : ""}
                  aria-sort={c.key === sort.key ? (sort.desc ? "descending" : "ascending") : undefined}
                >
                  {c.key ? (
                    <button
                      className="whitespace-nowrap hover:text-foreground"
                      onClick={() => setSort((s) => ({ key: c.key!, desc: s.key === c.key ? !s.desc : true }))}
                    >
                      {c.label} {c.key === sort.key ? (sort.desc ? "↓" : "↑") : ""}
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, limit).map((j) => (
              <Fragment key={j.journal_no}>
                <tr
                  onClick={() => toggle(j)}
                  className={`cursor-pointer hover:bg-hover ${open === j.journal_no ? "bg-selected" : ""}`}
                >
                  <td>
                    <button className="text-left font-mono text-xs font-semibold" aria-expanded={open === j.journal_no}>
                      {j.journal_no}
                    </button>
                  </td>
                  <td className="whitespace-nowrap">{formatDay(j.posting_date)}</td>
                  <td className="text-xs">{j.debit_accounts.join(", ")}</td>
                  <td className="text-xs">{j.credit_accounts.join(", ")}</td>
                  <td className="whitespace-nowrap text-right tabular-nums">{formatRp(j.debit_total)}</td>
                  <td>
                    <span className="flex flex-wrap gap-1">
                      {j.criteria.map((c) => (
                        <span
                          key={c}
                          className={`rounded px-1.5 font-mono text-[11px] ${c === criterion ? "bg-brand text-white" : "bg-hover"}`}
                        >
                          {c}
                        </span>
                      ))}
                    </span>
                  </td>
                  <td className="text-xs">
                    {j.created_by ?? "-"} / {j.approved_by ?? "-"}
                    {j.created_by && j.created_by === j.approved_by && (
                      <span className="ml-1 text-red-700 dark:text-red-300">(sama)</span>
                    )}
                  </td>
                  <td className="text-xs">{j.description || <i className="muted">kosong</i>}</td>
                </tr>
                {open === j.journal_no && (
                  <tr>
                    <td colSpan={8} className="bg-hover">
                      {err && <ErrorBox message={err} />}
                      {!lines && !err && <p className="text-sm">Memuat baris GL…</p>}
                      {lines && <GlLines rows={lines.rows} />}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length > limit && (
        <button className="btn-outline" onClick={() => setLimit((l) => l + PAGE)}>
          Tampilkan {Math.min(PAGE, shown.length - limit)} lagi
        </button>
      )}
    </div>
  );
}
