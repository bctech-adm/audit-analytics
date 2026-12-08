"use client";

// Partner portfolio (C6): every engagement the user can see, with stage, paper progress, sign-off
// level of the KKP Uji Jurnal, open review notes and days to the report date. Read-only; the
// figures are the C4 working-paper index of each engagement, aggregated.
import Link from "next/link";
import { useEffect, useState } from "react";
import { ErrorBox, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { STAGE_LABELS } from "@/lib/format";
import { formatDay } from "@/lib/je";
import { countByStage, daysText, isUrgent, signoffText } from "@/lib/portfolio";
import type { PortfolioRow } from "@/lib/types";

export default function PortfolioPage() {
  const [rows, setRows] = useState<PortfolioRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<PortfolioRow[]>("/portfolio")
      .then(setRows)
      .catch((e) => setError(`Gagal memuat portofolio. ${errorText(e)}`));
  }, []);

  if (!rows) return error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>;

  const notes = rows.reduce((n, r) => n + r.open_notes, 0);
  const urgent = rows.filter(isUrgent).length;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold">Portofolio penugasan</h1>
        <p className="muted text-sm">
          Ringkasan semua penugasan yang bisa Anda akses. Angka kertas kerja dan catatan reviu
          diambil dari indeks kertas kerja tiap penugasan; paraf = KKP Uji Jurnal.
        </p>
      </div>

      <div className="flex flex-wrap gap-4">
        <StatusLine status="none">{rows.length} penugasan</StatusLine>
        <StatusLine status={notes ? "warning" : "good"}>{notes} catatan reviu terbuka</StatusLine>
        <StatusLine status={urgent ? "warning" : "good"}>
          {urgent} jatuh tempo ≤ 14 hari / lewat
        </StatusLine>
      </div>

      <section className="card">
        <h2 className="h2">Per tahap</h2>
        <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-3 lg:grid-cols-6">
          {countByStage(rows).map(([stage, label, n]) => (
            <div key={stage}>
              <dt className="muted text-xs">{label}</dt>
              <dd className="text-xl font-semibold">{n}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="card overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>Klien</th>
              <th>Periode</th>
              <th>Tahap</th>
              <th className="text-right">KKP selesai</th>
              <th>Paraf</th>
              <th className="text-right">Catatan terbuka</th>
              <th>Tanggal laporan</th>
              <th>Sisa</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.engagement_id}>
                <td>
                  <Link className="underline" href={`/engagements/${r.engagement_id}`}>
                    {r.client_name}
                  </Link>
                  {r.locked_at && <span className="muted ml-2 text-xs">(terkunci)</span>}
                </td>
                <td className="whitespace-nowrap">{formatDay(r.period_end)}</td>
                <td className="whitespace-nowrap">{STAGE_LABELS[r.stage] ?? r.stage}</td>
                <td className="whitespace-nowrap text-right">
                  <Link className="underline" href={`/engagements/${r.engagement_id}/indeks`}>
                    {r.papers_done}/{r.papers_total}
                  </Link>
                  {r.papers_in_progress > 0 && (
                    <span className="muted text-xs"> (+{r.papers_in_progress} berjalan)</span>
                  )}
                </td>
                <td className="whitespace-nowrap text-xs">{signoffText(r)}</td>
                <td className={`text-right ${r.open_notes ? "font-semibold text-amber-600" : ""}`}>
                  {r.open_notes || "—"}
                </td>
                <td className="whitespace-nowrap">
                  {r.report_date ? formatDay(r.report_date) : "—"}
                </td>
                <td className={`whitespace-nowrap ${isUrgent(r) ? "font-semibold text-amber-600" : ""}`}>
                  {daysText(r.days_to_report)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="muted text-sm">Belum ada penugasan.</p>}
      </section>
    </div>
  );
}
