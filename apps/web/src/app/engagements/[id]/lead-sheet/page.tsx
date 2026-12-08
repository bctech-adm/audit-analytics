"use client";

// Lead schedule per financial-statement line (chart sak-1): PY (TB opening), unadjusted,
// AJE, RJE, audited, PAJE. Computed by the API from the latest TB, current adjustments and the
// confirmed FS lines; each line opens to its accounts and the adjustment refs that touch them.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { TickMarks, useHashTarget } from "@/components/tickmarks";
import { ErrorBox, Hash, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatRp } from "@/lib/je";
import type { LeadSheetAmounts, LeadSheetRow, LeadSheets, Workpaper } from "@/lib/types";

const COLS: [keyof LeadSheetAmounts, string][] = [
  ["py", "PY (saldo awal)"],
  ["unadjusted", "Unadjusted"],
  ["aje", "AJE"],
  ["rje", "RJE"],
  ["audited", "Audited"],
  ["paje", "PAJE"],
];

function Amounts({ v, bold }: { v: LeadSheetAmounts; bold?: boolean }) {
  return COLS.map(([k]) => (
    <td key={k} className={`text-right ${bold || k === "audited" ? "font-medium" : ""}`}>
      {formatRp(v[k])}
    </td>
  ));
}

function Accounts({ rows, id }: { rows: LeadSheetRow[]; id: string }) {
  return rows.map((a) => (
    <tr key={a.account} className="text-sm">
      <td className="mono pl-6">{a.account}</td>
      <td>
        {a.name ?? "-"}
        {a.refs.length > 0 && (
          <Link href={`/engagements/${id}/penyesuaian`} className="muted ml-2 hover:underline">
            {a.refs.join(", ")}
          </Link>
        )}
      </td>
      <Amounts v={a} />
    </tr>
  ));
}

export default function LeadSheetPage() {
  const { id } = useParams<{ id: string }>();
  const [ls, setLs] = useState<LeadSheets | null>(null);
  const [wp, setWp] = useState<Workpaper | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<LeadSheets>(`/engagements/${id}/lead-sheets`)
      .then(setLs)
      .catch((e) => setError(errorText(e)));
    api<Workpaper>(`/engagements/${id}/workpaper`)
      .then(setWp)
      .catch((e) => setError(errorText(e)));
  }, [id]);
  useHashTarget(!!ls && !!wp);

  const toggle = (code: string) => {
    const next = new Set(open);
    if (!next.delete(code)) next.add(code);
    setOpen(next);
  };

  if (!ls) return <div>{error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>}</div>;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Lead schedule per baris laporan keuangan</h1>
        <p className="muted text-sm">
          Audited = Unadjusted + AJE + RJE; PAJE hanya dicatat. PY diambil dari saldo awal TB. Klik baris untuk melihat
          akun dan jurnal penyesuaiannya.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <a className="btn" href={`/api/engagements/${id}/lead-sheets.xlsx`}>
          Unduh KKP lead schedule (Excel)
        </a>
        <Hash label="SHA-256 dataset TB" value={ls.tb_dataset_sha256} />
      </div>
      {ls.entries_on_other_tb.length > 0 && (
        <StatusLine status="warning">
          Dibuat terhadap unggahan TB yang lebih lama, periksa ulang: {ls.entries_on_other_tb.join(", ")}
        </StatusLine>
      )}
      {ls.unmapped.length > 0 && (
        <StatusLine status="warning">
          {ls.unmapped.length} akun belum punya baris LK terkonfirmasi.{" "}
          <Link href={`/engagements/${id}/akun`} className="underline">
            Konfirmasi di pemetaan akun
          </Link>
        </StatusLine>
      )}

      <section className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>Bagian</th>
              <th>Baris LK</th>
              {COLS.map(([k, label]) => (
                <th key={k} className="text-right">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ls.lines.map((g) => (
              <LineRows
                key={g.code}
                g={g}
                id={id}
                open={open.has(g.code)}
                onToggle={() => toggle(g.code)}
                marks={wp && <TickMarks eid={id} wp={wp} target={`fs_line:${g.code}`} />}
              />
            ))}
            {ls.unmapped.length > 0 && (
              <LineRows
                g={{ code: "", name: "Belum dipetakan", section: "-", accounts: ls.unmapped, totals: null }}
                id={id}
                open={open.has("")}
                onToggle={() => toggle("")}
              />
            )}
            <tr className="font-medium">
              <td colSpan={2}>Jumlah (debit +, kredit −; 0 bila TB seimbang)</td>
              <Amounts v={ls.totals} bold />
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  );
}

type Group = { code: string; name: string; section: string; accounts: LeadSheetRow[]; totals: LeadSheetAmounts | null };

function LineRows({
  g,
  id,
  open,
  onToggle,
  marks,
}: {
  g: Group;
  id: string;
  open: boolean;
  onToggle: () => void;
  marks?: React.ReactNode;
}) {
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle} id={g.code ? `fs_line:${g.code}` : undefined}>
        <td className="muted text-sm">{g.section}</td>
        <td>
          {open ? "▾" : "▸"} {g.name} <span className="muted text-sm">({g.accounts.length} akun)</span>
          {marks && (
            <div className="mt-1" onClick={(e) => e.stopPropagation()}>
              {marks}
            </div>
          )}
        </td>
        {g.totals ? <Amounts v={g.totals} /> : <td colSpan={COLS.length} />}
      </tr>
      {open && <Accounts rows={g.accounts} id={id} />}
    </>
  );
}
