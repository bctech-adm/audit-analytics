"use client";

// Summary of audit differences (B5, SA 450): current PAJE + JE-6 "Salah saji" findings not yet
// corrected, accumulated above the clearly-trivial threshold (OM × %) and compared with PM/OM.
// Computed by the API.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, Hash, StatTile, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatRp } from "@/lib/je";
import type { Sad, SadLevel } from "@/lib/types";

const LEVEL: Record<
  SadLevel,
  { label: string; status: "good" | "warning" | "critical" | "none" }
> = {
  below_pm: { label: "Di bawah PM", status: "good" },
  above_pm: { label: "Melebihi PM, di bawah OM", status: "warning" },
  above_om: { label: "Melebihi OM", status: "critical" },
  no_materiality: { label: "Materialitas belum diisi", status: "none" },
};

export default function SadPage() {
  const { id } = useParams<{ id: string }>();
  const [sad, setSad] = useState<Sad | null>(null);
  const [pct, setPct] = useState("5");
  const [applied, setApplied] = useState("5");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Sad>(`/engagements/${id}/sad?trivial_pct=${applied}`)
      .then((r) => {
        setSad(r);
        setError(null);
      })
      .catch((e) => setError(errorText(e)));
  }, [id, applied]);

  if (!sad)
    return (
      <div>
        {error ? (
          <ErrorBox message={error} />
        ) : (
          <p className="text-sm">Memuat…</p>
        )}
      </div>
    );
  const p = sad.params;
  const t = sad.totals;
  const level = LEVEL[sad.level];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link
          href={`/engagements/${id}`}
          className="muted text-sm hover:underline"
        >
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">
          Ringkasan salah saji yang tidak dikoreksi (SAD)
        </h1>
        <p className="muted text-sm">
          Item = PAJE + temuan JE-6 kategori &quot;Salah saji&quot; yang belum
          dirujuk jurnal penyesuaian. Item di bawah batas jelas tidak material
          tidak diakumulasi.
        </p>
      </div>
      <ErrorBox message={error} />
      {sad.level === "no_materiality" && (
        <StatusLine status="warning">
          OM / PM belum diisi di penugasan: kesimpulan dan batas jelas tidak
          material belum bisa dihitung.
        </StatusLine>
      )}
      {sad.unmapped_net !== 0 && (
        <StatusLine status="warning">
          Sebagian akun PAJE belum punya baris LK terkonfirmasi.{" "}
          <Link href={`/engagements/${id}/akun`} className="underline">
            Konfirmasi di pemetaan akun
          </Link>
        </StatusLine>
      )}

      <form
        className="card flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setApplied(pct);
        }}
      >
        <label className="text-sm">
          Batas jelas tidak material (% OM)
          <input
            className="input block w-24"
            type="number"
            min="0"
            max="100"
            step="0.5"
            value={pct}
            onChange={(e) => setPct(e.target.value)}
          />
        </label>
        <button className="btn" type="submit">
          Terapkan
        </button>
        <span className="muted text-sm">
          OM: {formatRp(p.om)} · PM: {formatRp(p.pm)} · batas:{" "}
          {formatRp(p.trivial_threshold)}
        </span>
        <a
          className="btn-outline ml-auto"
          href={`/api/engagements/${id}/sad.xlsx?trivial_pct=${applied}`}
        >
          Unduh KKP SAD (Excel)
        </a>
      </form>

      <div className="grid gap-3 md:grid-cols-4">
        <StatTile
          label="Kesimpulan"
          value={level.label}
          status={level.status}
        />
        <StatTile
          label="Akumulasi salah saji"
          value={formatRp(t.accumulated)}
          sub={`${t.items - t.trivial} item di atas batas`}
        />
        <StatTile
          label="Dampak ke laba (PAJE)"
          value={formatRp(t.profit)}
          sub="negatif = laba turun bila dikoreksi"
        />
        <StatTile
          label="Item jelas tidak material"
          value={t.trivial}
          sub="dicatat, tidak diakumulasi"
        />
      </div>

      <section className="card">
        <h2 className="mb-2 font-semibold">Item</h2>
        {sad.items.length === 0 ? (
          <p className="muted text-sm">
            Belum ada PAJE atau temuan salah saji yang belum dikoreksi.
          </p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Sumber</th>
                <th>Ref</th>
                <th>Uraian</th>
                <th className="text-right">Jumlah</th>
                <th className="text-right">Dampak laba</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {sad.items.map((i) => (
                <tr key={`${i.source}-${i.ref}`}>
                  <td>{i.source}</td>
                  <td className="mono">{i.ref}</td>
                  <td>{i.description}</td>
                  <td className="text-right">{formatRp(i.amount)}</td>
                  <td className="text-right">
                    {i.profit === null ? (
                      <span className="muted">-</span>
                    ) : (
                      formatRp(i.profit)
                    )}
                  </td>
                  <td>
                    {i.trivial ? (
                      <StatusLine status="none">Jelas tidak material</StatusLine>
                    ) : (
                      <StatusLine status="warning">Diakumulasi</StatusLine>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {sad.lines.length > 0 && (
        <section className="card">
          <h2 className="mb-2 font-semibold">Dampak bersih per baris LK</h2>
          <table className="tbl">
            <thead>
              <tr>
                <th>Bagian</th>
                <th>Baris LK</th>
                <th className="text-right">Dampak (D+ / K-)</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {sad.lines.map((l) => (
                <tr key={l.code}>
                  <td className="muted text-sm">{l.section}</td>
                  <td>{l.name}</td>
                  <td className="text-right">{formatRp(l.net)}</td>
                  <td>
                    {l.flagged ? (
                      <StatusLine status="warning">≥ PM</StatusLine>
                    ) : (
                      <StatusLine status="good">&lt; PM</StatusLine>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {t.unallocated !== 0 && (
            <p className="muted mt-2 text-sm">
              Temuan JE-6 tanpa akun ({formatRp(t.unallocated)}) tidak
              dialokasikan ke baris LK.
            </p>
          )}
        </section>
      )}
      <Hash label="SHA-256 dataset TB" value={sad.tb_dataset_sha256} />
    </div>
  );
}
