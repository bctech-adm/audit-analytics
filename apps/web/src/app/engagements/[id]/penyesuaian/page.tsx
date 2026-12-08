"use client";

// Audit adjustments (AJE / RJE / PAJE) and the adjusted TB, computed by the API from the
// ingested TB + entries. Entries are insert-only versions; deleting one is a new version.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { TickMarks, useHashTarget } from "@/components/tickmarks";
import { ErrorBox, Hash, StatusLine } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { ADJ_TYPES, type DraftLine, emptyLine, lineError, lineTotals, toDraft, toLines } from "@/lib/adjustments";
import { formatRp } from "@/lib/je";
import type { AdjustedTb, AdjustmentData, AdjustmentType, Workpaper, WpEntry } from "@/lib/types";

type Form = { ref: string | null; type: AdjustmentType; reason: string; finding_ref: string; lines: DraftLine[] };
const blank = (): Form => ({ ref: null, type: "AJE", reason: "", finding_ref: "", lines: [emptyLine(), emptyLine()] });

export default function AdjustmentsPage() {
  const { id } = useParams<{ id: string }>();
  const [wp, setWp] = useState<Workpaper | null>(null);
  const [tb, setTb] = useState<AdjustedTb | null>(null);
  const [form, setForm] = useState<Form>(blank);
  const [onlyAdjusted, setOnlyAdjusted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    Promise.all([api<Workpaper>(`/engagements/${id}/workpaper`), api<AdjustedTb>(`/engagements/${id}/adjusted-tb`)])
      .then(([w, t]) => {
        setWp(w);
        setTb(t);
      })
      .catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(load, [load]);
  useHashTarget(!!wp && !!tb);

  async function save(data: AdjustmentData, ref: string | null) {
    setBusy(true);
    setError(null);
    try {
      await postJson(`/engagements/${id}/workpaper`, { kind: "adjustment", ref, data });
      setForm(blank());
      load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  if (!wp || !tb) return <div>{error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>}</div>;

  const entries = wp.entries.adjustment;
  const names = Object.fromEntries(tb.rows.map((r) => [r.account, r.name]));
  const lines = toLines(form.lines);
  const totals = lineTotals(lines);
  const formError = lineError(lines);
  const setLine = (i: number, patch: Partial<DraftLine>) =>
    setForm({ ...form, lines: form.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) });
  const rows = onlyAdjusted ? tb.rows.filter((r) => r.aje || r.rje || r.paje) : tb.rows;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Jurnal penyesuaian &amp; TB disesuaikan</h1>
        <p className="muted text-sm">
          TB disesuaikan dihitung dari neraca saldo yang diunggah ditambah AJE dan RJE; data TB asli tidak pernah diubah.
          PAJE dicatat untuk ringkasan salah saji, tetapi tidak dibukukan. Setiap perubahan tersimpan sebagai versi baru
          dan tercatat di audit log.
        </p>
      </div>
      <ErrorBox message={error} />
      {!tb.tb_upload_id && (
        <p className="card text-sm">Belum ada neraca saldo (TB) di penugasan ini. Unggah TB terlebih dahulu.</p>
      )}
      {tb.entries_on_other_tb.length > 0 && (
        <StatusLine status="warning">
          Dibuat terhadap unggahan TB yang lebih lama, periksa ulang: {tb.entries_on_other_tb.join(", ")}
        </StatusLine>
      )}

      <section className="card flex flex-col gap-3">
        <h2 className="h2 mb-0">Daftar penyesuaian</h2>
        {entries.length === 0 ? (
          <p className="muted text-sm">Belum ada penyesuaian.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Ref</th>
                <th>Alasan</th>
                <th>Akun</th>
                <th className="text-right">Debit</th>
                <th className="text-right">Kredit</th>
                <th>Temuan</th>
                <th>Oleh</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {entries.map((e: WpEntry<AdjustmentData>) =>
                e.data.lines.map((l, i) => (
                  <tr key={`${e.ref}-${i}`} id={i === 0 ? `adjustment:${e.ref}` : undefined}>
                    {i === 0 && (
                      <>
                        <td rowSpan={e.data.lines.length}>
                          <div className="mono">{e.ref}</div>
                          <TickMarks eid={id} wp={wp} target={`adjustment:${e.ref}`} />
                        </td>
                        <td rowSpan={e.data.lines.length}>{e.data.reason}</td>
                      </>
                    )}
                    <td>
                      <span className="mono">{l.account}</span> {names[l.account] ?? ""}
                    </td>
                    <td className="text-right">{l.debit ? formatRp(l.debit) : ""}</td>
                    <td className="text-right">{l.credit ? formatRp(l.credit) : ""}</td>
                    {i === 0 && (
                      <>
                        <td rowSpan={e.data.lines.length}>{e.data.finding_ref || "-"}</td>
                        <td rowSpan={e.data.lines.length} className="text-xs">{e.author}</td>
                        <td rowSpan={e.data.lines.length} className="whitespace-nowrap">
                          <button
                            className="btn-outline text-xs"
                            onClick={() =>
                              setForm({ ref: e.ref, type: e.data.type, reason: e.data.reason,
                                        finding_ref: e.data.finding_ref ?? "", lines: toDraft(e.data) })
                            }
                          >
                            Ubah
                          </button>{" "}
                          <button
                            className="btn-outline text-xs"
                            disabled={busy}
                            onClick={() => confirm(`Hapus ${e.ref}?`) && save({ ...e.data, deleted: true }, e.ref)}
                          >
                            Hapus
                          </button>
                        </td>
                      </>
                    )}
                  </tr>
                )),
              )}
            </tbody>
          </table>
        )}
      </section>

      {tb.tb_upload_id && (
        <section className="card flex flex-col gap-3">
          <h2 className="h2 mb-0">{form.ref ? `Ubah ${form.ref}` : "Penyesuaian baru"}</h2>
          <div className="flex flex-wrap gap-3">
            <select
              className="input"
              aria-label="Tipe"
              value={form.type}
              disabled={!!form.ref}
              onChange={(e) => setForm({ ...form, type: e.target.value as AdjustmentType })}
            >
              {ADJ_TYPES.map((t) => (
                <option key={t.key} value={t.key}>{t.label}</option>
              ))}
            </select>
            <input
              className="input min-w-80 flex-1"
              placeholder="Alasan / penjelasan"
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
            />
            <select
              className="input"
              aria-label="Temuan JE-6"
              value={form.finding_ref}
              onChange={(e) => setForm({ ...form, finding_ref: e.target.value })}
            >
              <option value="">Tanpa temuan</option>
              {wp.entries.finding.map((f) => (
                <option key={f.ref} value={f.ref}>Temuan {f.ref}: {f.data.description.slice(0, 40)}</option>
              ))}
            </select>
          </div>
          <datalist id="tb-accounts">
            {tb.rows.map((r) => (
              <option key={r.account} value={r.account}>{r.name}</option>
            ))}
          </datalist>
          <table className="tbl">
            <thead>
              <tr>
                <th>Akun</th>
                <th>Nama</th>
                <th className="text-right">Debit</th>
                <th className="text-right">Kredit</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {form.lines.map((l, i) => (
                <tr key={i}>
                  <td>
                    <input className="input w-32" list="tb-accounts" value={l.account} aria-label={`Akun baris ${i + 1}`}
                      onChange={(e) => setLine(i, { account: e.target.value })} />
                  </td>
                  <td className="text-sm">{names[l.account.trim()] ?? (l.account.trim() ? "tidak ada di TB" : "")}</td>
                  <td>
                    <input className="input w-40 text-right" value={l.debit} aria-label={`Debit baris ${i + 1}`}
                      onChange={(e) => setLine(i, { debit: e.target.value })} />
                  </td>
                  <td>
                    <input className="input w-40 text-right" value={l.credit} aria-label={`Kredit baris ${i + 1}`}
                      onChange={(e) => setLine(i, { credit: e.target.value })} />
                  </td>
                  <td>
                    {form.lines.length > 2 && (
                      <button className="btn-outline text-xs"
                        onClick={() => setForm({ ...form, lines: form.lines.filter((_, j) => j !== i) })}>
                        ✕
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              <tr>
                <td colSpan={2} className="font-medium">Jumlah</td>
                <td className="text-right font-medium">{formatRp(totals.debit)}</td>
                <td className="text-right font-medium">{formatRp(totals.credit)}</td>
                <td />
              </tr>
            </tbody>
          </table>
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn-outline" onClick={() => setForm({ ...form, lines: [...form.lines, emptyLine()] })}>
              Tambah baris
            </button>
            <button
              className="btn"
              disabled={busy || !!formError || !form.reason.trim()}
              onClick={() =>
                save({ type: form.type, reason: form.reason.trim(), finding_ref: form.finding_ref, lines }, form.ref)
              }
            >
              {form.ref ? "Simpan versi baru" : "Simpan penyesuaian"}
            </button>
            {form.ref && (
              <button className="btn-outline" onClick={() => setForm(blank())}>Batal</button>
            )}
            <StatusLine status={formError ? "warning" : "good"}>{formError ?? "Seimbang"}</StatusLine>
          </div>
        </section>
      )}

      {tb.tb_upload_id && (
        <section className="card flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="h2 mb-0">TB disesuaikan</h2>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={onlyAdjusted} onChange={(e) => setOnlyAdjusted(e.target.checked)} />
              Hanya akun yang disesuaikan
            </label>
          </div>
          <Hash label="SHA-256 dataset TB" value={tb.tb_dataset_sha256} />
          <table className="tbl">
            <thead>
              <tr>
                <th>No akun</th>
                <th>Nama akun</th>
                <th className="text-right">Saldo per TB</th>
                <th className="text-right">AJE</th>
                <th className="text-right">RJE</th>
                <th className="text-right">Disesuaikan</th>
                <th className="text-right">PAJE (tidak dikoreksi)</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.account}>
                  <td className="mono">{r.account}</td>
                  <td>{r.name ?? "-"}</td>
                  <td className="text-right">{formatRp(r.unadjusted)}</td>
                  <td className="text-right">{r.aje ? formatRp(r.aje) : ""}</td>
                  <td className="text-right">{r.rje ? formatRp(r.rje) : ""}</td>
                  <td className="text-right font-medium">{formatRp(r.adjusted)}</td>
                  <td className="text-right">{r.paje ? formatRp(r.paje) : ""}</td>
                </tr>
              ))}
              <tr className="font-medium">
                <td colSpan={2}>Jumlah (debit +, kredit −)</td>
                <td className="text-right">{formatRp(tb.totals.unadjusted)}</td>
                <td className="text-right">{formatRp(tb.totals.aje)}</td>
                <td className="text-right">{formatRp(tb.totals.rje)}</td>
                <td className="text-right">{formatRp(tb.totals.adjusted)}</td>
                <td className="text-right">{formatRp(tb.totals.paje)}</td>
              </tr>
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
