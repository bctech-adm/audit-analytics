"use client";

// Materiality calculator (C2, SA 320): benchmark from the latest TB (confirmed FS lines),
// OM / PM / clearly-trivial % and the rationale. The API recomputes and stores it, then
// writes OM/PM on the engagement (logged). The preview here is only an estimate.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, Hash, StatTile, StatusLine } from "@/components/ui";
import { api, errorText, putJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { formatRp } from "@/lib/je";
import type { Benchmark, Materiality } from "@/lib/types";

interface Form {
  benchmark: Benchmark;
  pct: string;
  pm_pct: string;
  trivial_pct: string;
  rationale: string;
}

function range([lo, hi]: [number, number]): string {
  return `${lo}–${hi}%`;
}

export default function MaterialityPage() {
  const { id } = useParams<{ id: string }>();
  const [m, setM] = useState<Materiality | null>(null);
  const [f, setF] = useState<Form | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function load(r: Materiality) {
    setM(r);
    const d = r.current?.data;
    setF({
      benchmark: d?.benchmark ?? "profit_before_tax",
      pct: String(d?.pct ?? 5),
      pm_pct: String(d?.pm_pct ?? 75),
      trivial_pct: String(d?.trivial_pct ?? 5),
      rationale: d?.rationale ?? "",
    });
  }

  useEffect(() => {
    api<Materiality>(`/engagements/${id}/materiality`)
      .then(load)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  if (!m || !f)
    return error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>;

  const cur = m.current?.data;
  const basis = m.tb?.values[f.benchmark] ?? 0;
  const om = (basis * Number(f.pct)) / 100;
  const set = (k: keyof Form) => (e: { target: { value: string } }) =>
    setF({ ...f, [k]: e.target.value });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!f) return;
    setSaving(true);
    try {
      load(
        await putJson<Materiality>(`/engagements/${id}/materiality`, {
          benchmark: f.benchmark,
          pct: Number(f.pct),
          pm_pct: Number(f.pm_pct),
          trivial_pct: Number(f.trivial_pct),
          rationale: f.rationale,
        }),
      );
      setError(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Kalkulator materialitas (SA 320)</h1>
        <p className="muted text-sm">
          Benchmark dihitung dari saldo akhir TB terakhir (belum disesuaikan) per baris LK
          terkonfirmasi. Menyimpan menghitung ulang di server, mencatatnya di kertas kerja, dan
          mengisi OM/PM penugasan.
        </p>
      </div>
      <ErrorBox message={error} />
      {!m.tb && <StatusLine status="warning">Belum ada neraca saldo (TB) yang diunggah.</StatusLine>}
      {m.tb && !m.tb.fs_map_confirmed && (
        <StatusLine status="warning">
          Baris LK belum dikonfirmasi.{" "}
          <Link href={`/engagements/${id}/akun`} className="underline">
            Konfirmasi di pemetaan akun
          </Link>
        </StatusLine>
      )}
      {m.tb && m.tb.unmapped_accounts.length > 0 && (
        <StatusLine status="warning">
          {m.tb.unmapped_accounts.length} akun bersaldo belum punya baris LK dan tidak masuk
          benchmark: {m.tb.unmapped_accounts.join(", ")}
        </StatusLine>
      )}
      {m.in_sync === false && (
        <StatusLine status="warning">
          OM/PM penugasan sudah diubah manual setelah perhitungan ini disimpan.
        </StatusLine>
      )}

      {cur && (
        <div className="grid gap-3 md:grid-cols-4">
          <StatTile label="Materialitas (OM)" value={formatRp(cur.om)}
            sub={`${cur.pct}% × ${formatRp(cur.basis)}`} />
          <StatTile label="Materialitas pelaksanaan (PM)" value={formatRp(cur.pm)}
            sub={`${cur.pm_pct}% × OM`} />
          <StatTile label="Batas jelas tidak material" value={formatRp(cur.trivial)}
            sub={`${cur.trivial_pct}% × OM`} />
          <StatTile label="Disimpan" value={m.current?.author ?? "-"}
            sub={formatDate(m.current?.created_at)} />
        </div>
      )}

      <form className="card flex flex-col gap-4" onSubmit={save}>
        <table className="tbl">
          <thead>
            <tr>
              <th></th>
              <th>Benchmark</th>
              <th className="text-right">Nilai per TB</th>
              <th>Rentang umum OM</th>
            </tr>
          </thead>
          <tbody>
            {m.benchmarks.map((b) => (
              <tr key={b.code}>
                <td>
                  <input type="radio" name="benchmark" checked={f.benchmark === b.code}
                    onChange={() => setF({ ...f, benchmark: b.code })} />
                </td>
                <td>{b.name}</td>
                <td className="text-right">{formatRp(m.tb?.values[b.code])}</td>
                <td className="muted text-sm">{range(b.typical)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="flex flex-wrap gap-4">
          {(
            [
              ["pct", "OM (% benchmark)", "0.1"],
              ["pm_pct", `PM (% OM, umum ${range(m.pm_range)})`, "1"],
              ["trivial_pct", `Jelas tidak material (% OM, umum ${range(m.trivial_range)})`, "0.5"],
            ] as const
          ).map(([k, label, step]) => (
            <label key={k} className="text-sm">
              {label}
              <input className="input block w-28" type="number" min="0" max="100" step={step}
                value={f[k]} onChange={set(k)} required />
            </label>
          ))}
        </div>
        <label className="text-sm">
          Rasional pemilihan benchmark dan persentase
          <textarea className="input block w-full" rows={3} value={f.rationale}
            onChange={set("rationale")} required />
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn" type="submit" disabled={saving || !m.tb?.fs_map_confirmed}>
            {saving ? "Menyimpan…" : "Hitung & simpan"}
          </button>
          <span className="muted text-sm">
            Perkiraan: OM {formatRp(om)} · PM {formatRp((om * Number(f.pm_pct)) / 100)} · batas{" "}
            {formatRp((om * Number(f.trivial_pct)) / 100)}
          </span>
        </div>
        {cur && cur.outside_typical.length > 0 && (
          <StatusLine status="warning">
            Persentase tersimpan di luar rentang umum ({cur.outside_typical.join(", ")}):
            pastikan rasionalnya memadai.
          </StatusLine>
        )}
      </form>
      <Hash label="SHA-256 dataset TB" value={cur?.tb_dataset_sha256 ?? m.tb?.tb_dataset_sha256} />
    </div>
  );
}
