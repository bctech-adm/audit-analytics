"use client";

// Working-paper index (C4): every KKP ref of the engagement with status, item count, evidence,
// open review notes, preparer and reviewer. Read-only; each ref links to the page that holds it.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import type { WpIndex } from "@/lib/types";
import { refHref, signText, STATUS_LABEL, STATUS_TONE } from "@/lib/wp-index";

export default function WorkingPaperIndexPage() {
  const { id } = useParams<{ id: string }>();
  const [idx, setIdx] = useState<WpIndex | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<WpIndex>(`/engagements/${id}/index`)
      .then(setIdx)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  if (!idx) return error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>;

  const done = idx.rows.filter((r) => r.status === "done").length;
  const notes = idx.rows.reduce((n, r) => n + r.open_notes, 0);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Indeks kertas kerja</h1>
        <p className="muted text-sm">
          Semua ref KKP penugasan ini. JE-0 sampai JE-6 diparaf bersama sebagai KKP Uji Jurnal;
          KKP lain belum punya paraf, jadi penyusunnya diambil dari pengubah terakhir.
        </p>
      </div>

      <div className="flex flex-wrap gap-4">
        <StatusLine status={done === idx.rows.length ? "good" : "warning"}>
          {done}/{idx.rows.length} ref selesai
        </StatusLine>
        <StatusLine status={notes ? "warning" : "good"}>{notes} catatan reviu terbuka</StatusLine>
      </div>

      <section className="card overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>Ref</th>
              <th>Kertas kerja</th>
              <th>Status</th>
              <th className="text-right">Item</th>
              <th>Keterangan</th>
              <th className="text-right">Bukti</th>
              <th className="text-right">Catatan terbuka</th>
              <th>Disusun</th>
              <th>Direviu</th>
            </tr>
          </thead>
          <tbody>
            {idx.rows.map((r) => (
              <tr key={r.ref}>
                <td className="whitespace-nowrap font-mono text-xs">
                  <Link className="underline" href={refHref(id, r.ref)}>{r.ref}</Link>
                </td>
                <td>{r.title}</td>
                <td className="whitespace-nowrap">
                  <StatusLine status={STATUS_TONE[r.status]}>{STATUS_LABEL[r.status]}</StatusLine>
                </td>
                <td className="text-right">{r.items ?? "—"}</td>
                <td className="muted text-xs">{r.detail}</td>
                <td className="text-right">{r.evidence || "—"}</td>
                <td className={`text-right ${r.open_notes ? "font-semibold text-amber-600" : ""}`}>
                  {r.open_notes || "—"}
                </td>
                <td className="whitespace-nowrap text-xs">{signText(r.prepared)}</td>
                <td className="whitespace-nowrap text-xs">{signText(r.reviewed)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
