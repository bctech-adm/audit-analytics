"use client";

// Data is fetched client-side so "/" always renders 200 (docker healthcheck), even if the API is down.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, ErrorBox } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { formatDay, formatRp } from "@/lib/je";
import type { Engagement, TemplateSummary, UploadSummary } from "@/lib/types";

export default function Home() {
  const router = useRouter();
  const [engagements, setEngagements] = useState<Engagement[] | null>(null);
  const [templates, setTemplates] = useState<TemplateSummary[] | null>(null);
  const [uploads, setUploads] = useState<UploadSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [busy, setBusy] = useState(false);
  const year = new Date().getFullYear();
  const [form, setForm] = useState({
    client_name: "",
    period_start: `${year}-01-01`,
    period_end: `${year}-12-31`,
    overall_materiality: "",
    performance_materiality: "",
  });

  useEffect(() => {
    Promise.all([
      api<Engagement[]>("/engagements"),
      api<TemplateSummary[]>("/templates"),
      api<UploadSummary[]>("/uploads"),
    ])
      .then(([e, t, u]) => {
        setEngagements(e);
        setTemplates(t);
        setUploads(u);
        if (e.length === 0) setShowForm(true);
      })
      .catch((e) => setError(`Gagal memuat data dari API. ${errorText(e)}`));
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(/[^\d]/g, "")));
    try {
      const eng = await postJson<Engagement>("/engagements", {
        client_name: form.client_name.trim(),
        period_start: form.period_start,
        period_end: form.period_end,
        overall_materiality: num(form.overall_materiality),
        performance_materiality: num(form.performance_materiality),
      });
      router.push(`/engagements/${eng.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  const templateName = (id: string) => templates?.find((t) => t.id === id)?.name ?? id;
  const loading = !error && <p className="text-sm">Memuat…</p>;
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Penugasan audit</h1>
        <button className="btn" onClick={() => setShowForm((v) => !v)}>
          {showForm ? "Tutup" : "Penugasan baru"}
        </button>
      </div>
      <ErrorBox message={error} />

      {showForm && (
        <form onSubmit={create} className="card grid gap-4 sm:grid-cols-2">
          <label className="block space-y-1 sm:col-span-2">
            <span className="text-sm font-medium">Nama klien</span>
            <input className="input block w-full" required value={form.client_name} onChange={set("client_name")} placeholder="PT Contoh Tbk" />
          </label>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Awal periode</span>
            <input className="input block w-full" type="date" required value={form.period_start} onChange={set("period_start")} />
          </label>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Akhir periode (tanggal neraca)</span>
            <input className="input block w-full" type="date" required value={form.period_end} onChange={set("period_end")} />
          </label>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Materialitas keseluruhan (Rp)</span>
            <input className="input block w-full" inputMode="numeric" value={form.overall_materiality} onChange={set("overall_materiality")} placeholder="2000000000" />
          </label>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Materialitas pelaksanaan (Rp)</span>
            <input className="input block w-full" inputMode="numeric" value={form.performance_materiality} onChange={set("performance_materiality")} placeholder="1500000000" />
          </label>
          <div className="sm:col-span-2">
            <button className="btn" type="submit" disabled={busy || !form.client_name.trim()}>
              {busy ? "Menyimpan…" : "Buat penugasan"}
            </button>
          </div>
        </form>
      )}

      <section className="card">
        {engagements === null ? (
          loading
        ) : engagements.length === 0 ? (
          <p className="text-sm">Belum ada penugasan. Buat penugasan untuk mulai menguji GL, TB, dan data keuangan lain.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Klien</th>
                <th>Periode</th>
                <th>Materialitas</th>
                <th>Materialitas pelaksanaan</th>
                <th>Dibuat</th>
              </tr>
            </thead>
            <tbody>
              {engagements.map((e) => (
                <tr key={e.id}>
                  <td>
                    <Link className="font-medium underline" href={`/engagements/${e.id}`}>
                      {e.client_name}
                    </Link>
                  </td>
                  <td>
                    {formatDay(e.period_start)} – {formatDay(e.period_end)}
                  </td>
                  <td className="tabular-nums">{formatRp(e.overall_materiality)}</td>
                  <td className="tabular-nums">{formatRp(e.performance_materiality)}</td>
                  <td>{formatDate(e.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2 className="h2">Template data</h2>
        {templates === null ? (
          loading
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Nama</th>
                <th>Kode</th>
                <th>Kolom</th>
                <th>Keterangan</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {templates.map((t) => (
                <tr key={t.id}>
                  <td className="font-medium">{t.name}</td>
                  <td className="mono">
                    {t.code} v{t.version}
                  </td>
                  <td>{t.field_count}</td>
                  <td>{t.description}</td>
                  <td className="text-right whitespace-nowrap">
                    <a className="btn-outline" href={`/api/templates/${t.id}/excel`}>
                      Unduh Excel
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2 className="h2">Semua unggahan</h2>
        {uploads === null ? (
          loading
        ) : uploads.length === 0 ? (
          <p className="text-sm">Belum ada unggahan.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>File</th>
                <th>Template</th>
                <th>Penugasan</th>
                <th>Status</th>
                <th>Baris</th>
                <th>Dibuat</th>
              </tr>
            </thead>
            <tbody>
              {uploads.map((u) => (
                <tr key={u.id}>
                  <td>
                    <Link className="underline" href={`/uploads/${u.id}`}>
                      {u.filename}
                    </Link>
                  </td>
                  <td>{templateName(u.template_id)}</td>
                  <td>
                    {u.engagement_id ? (
                      <Link className="underline" href={`/engagements/${u.engagement_id}`}>
                        {engagements?.find((e) => e.id === u.engagement_id)?.client_name ?? "buka"}
                      </Link>
                    ) : (
                      <span className="muted">-</span>
                    )}
                  </td>
                  <td>
                    <Badge value={u.status} />
                  </td>
                  <td>{u.row_count ?? "-"}</td>
                  <td>{formatDate(u.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
