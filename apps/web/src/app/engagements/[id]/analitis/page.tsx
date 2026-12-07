"use client";

// Analytical review (B4): audited balance per FS line vs prior year, flagged above
// max(PM × k, |PY| × pct %), plus key ratios. Computed by the API; PY = prior-year TB upload,
// else TB opening for balance-sheet lines (P&L lines then have no PY).
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, Hash, StatTile, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatRp } from "@/lib/je";
import type { AnalyticalReview, FluctuationRow } from "@/lib/types";

const PY_LABEL = {
  tb_py: "TB tahun lalu",
  opening: "saldo awal TB",
  none: "tidak ada PY",
};

function ratio(v: number | null) {
  return v === null
    ? "-"
    : v.toLocaleString("id-ID", { maximumFractionDigits: 2 });
}

function Cells({ r }: { r: FluctuationRow }) {
  return (
    <>
      <td className="text-right">
        {r.py === null ? <span className="muted">-</span> : formatRp(r.py)}
      </td>
      <td className="text-right font-medium">{formatRp(r.current)}</td>
      <td className="text-right">{formatRp(r.change)}</td>
      <td className="text-right">
        {r.change_pct === null
          ? "-"
          : `${r.change_pct.toLocaleString("id-ID")}%`}
      </td>
      <td className="text-right muted">{formatRp(r.threshold)}</td>
      <td>
        {r.py === null ? (
          <StatusLine status="none">{PY_LABEL[r.py_source]}</StatusLine>
        ) : r.flagged ? (
          <StatusLine status="warning">Di atas ambang</StatusLine>
        ) : (
          <StatusLine status="good">Wajar</StatusLine>
        )}
      </td>
    </>
  );
}

export default function AnalyticalReviewPage() {
  const { id } = useParams<{ id: string }>();
  const [ar, setAr] = useState<AnalyticalReview | null>(null);
  const [k, setK] = useState("1");
  const [pct, setPct] = useState("10");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  const [applied, setApplied] = useState({ k: "1", pct: "10" });

  useEffect(() => {
    const q = new URLSearchParams(applied);
    api<AnalyticalReview>(`/engagements/${id}/analytical-review?${q}`)
      .then((r) => {
        setAr(r);
        setError(null);
      })
      .catch((e) => setError(errorText(e)));
  }, [id, applied]);

  const toggle = (code: string) => {
    const next = new Set(open);
    if (!next.delete(code)) next.add(code);
    setOpen(next);
  };

  if (!ar)
    return (
      <div>
        {error ? (
          <ErrorBox message={error} />
        ) : (
          <p className="text-sm">Memuat…</p>
        )}
      </div>
    );
  const p = ar.params;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link
          href={`/engagements/${id}`}
          className="muted text-sm hover:underline"
        >
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Analytical review</h1>
        <p className="muted text-sm">
          Saldo audited (TB + AJE + RJE) per baris LK dibandingkan tahun lalu.
          Ditandai bila |perubahan| &gt; max(PM × k, |PY| × %). Klik baris untuk
          melihat akunnya.
        </p>
      </div>
      <ErrorBox message={error} />
      {p.py_source === "opening" && (
        <StatusLine status="warning">
          Belum ada TB tahun lalu: akun neraca memakai saldo awal TB, akun laba
          rugi tidak dibandingkan.{" "}
          <Link
            className="underline"
            href={`/upload?engagement=${id}&template=trial-balance-py`}
          >
            Unggah TB tahun lalu
          </Link>
        </StatusLine>
      )}
      {p.pm === null && (
        <StatusLine status="warning">
          Materialitas pelaksanaan (PM) belum diisi: ambang hanya memakai
          persentase.
        </StatusLine>
      )}
      {ar.unmapped.length > 0 && (
        <StatusLine status="warning">
          {ar.unmapped.length} akun belum punya baris LK terkonfirmasi dan tidak
          dianalisis.{" "}
          <Link href={`/engagements/${id}/akun`} className="underline">
            Konfirmasi di pemetaan akun
          </Link>
        </StatusLine>
      )}

      <form
        className="card flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setApplied({ k, pct });
        }}
      >
        <label className="text-sm">
          k × PM
          <input
            className="input block w-24"
            type="number"
            min="0"
            step="0.1"
            value={k}
            onChange={(e) => setK(e.target.value)}
          />
        </label>
        <label className="text-sm">
          % dari PY
          <input
            className="input block w-24"
            type="number"
            min="0"
            step="1"
            value={pct}
            onChange={(e) => setPct(e.target.value)}
          />
        </label>
        <button className="btn" type="submit">
          Terapkan
        </button>
        <span className="muted text-sm">
          PM: {formatRp(p.pm)} · periode {p.days} hari
        </span>
        <a
          className="btn-outline ml-auto"
          href={`/api/engagements/${id}/analytical-review.xlsx?${new URLSearchParams(applied)}`}
        >
          Unduh KKP analytical review (Excel)
        </a>
      </form>

      <div className="grid gap-3 md:grid-cols-5">
        <StatTile
          label="Fluktuasi di atas ambang"
          value={ar.flagged_count}
          status={ar.flagged_count ? "warning" : "good"}
          sub={ar.flagged_count ? "minta penjelasan manajemen" : "tidak ada"}
        />
        {ar.ratios.map((r) => (
          <StatTile
            key={r.code}
            label={r.name}
            value={ratio(r.current)}
            sub={`PY: ${ratio(r.py)}`}
          />
        ))}
      </div>

      <section className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>Bagian</th>
              <th>Baris LK</th>
              <th className="text-right">PY</th>
              <th className="text-right">Audited</th>
              <th className="text-right">Perubahan</th>
              <th className="text-right">%</th>
              <th className="text-right">Ambang</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {ar.lines.map((g) => (
              <LineRows
                key={g.code}
                g={g}
                open={open.has(g.code)}
                onToggle={() => toggle(g.code)}
              />
            ))}
          </tbody>
        </table>
      </section>
      <div className="flex flex-wrap gap-4">
        <Hash label="SHA-256 dataset TB" value={ar.tb_dataset_sha256} />
        <Hash
          label="SHA-256 dataset TB tahun lalu"
          value={ar.py_dataset_sha256}
        />
      </div>
    </div>
  );
}

function LineRows({
  g,
  open,
  onToggle,
}: {
  g: AnalyticalReview["lines"][number];
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle}>
        <td className="muted text-sm">{g.section}</td>
        <td>
          {open ? "▾" : "▸"} {g.name}{" "}
          <span className="muted text-sm">({g.accounts.length} akun)</span>
        </td>
        <Cells r={g} />
      </tr>
      {open &&
        g.accounts.map((a) => (
          <tr key={a.account} className="text-sm">
            <td className="mono pl-6">{a.account}</td>
            <td>{a.name ?? "-"}</td>
            <Cells r={a} />
          </tr>
        ))}
    </>
  );
}
