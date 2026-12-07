"use client";

// Account categories for the contra-account rules (K11): suggested by the system, confirmed by
// the auditor. Saving stores the map on the engagement and writes it to the audit log.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ErrorBox, StatusLine } from "@/components/ui";
import { api, errorText, putJson } from "@/lib/api";
import {
  type AccountMapResponse,
  type AccountRule,
  acceptHigh,
  coverage,
  disabledRules,
  initialDraft,
  needsReview,
  toAccountMap,
} from "@/lib/account-map";
import { formatInt, formatRp } from "@/lib/je";
import { useMe } from "@/lib/me";

const CONF: Record<string, string> = { tinggi: "text-green-700 dark:text-green-300", sedang: "text-amber-700 dark:text-amber-300", rendah: "text-red-700 dark:text-red-300" };

export default function AccountMapPage() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<AccountMapResponse | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [rules, setRules] = useState<AccountRule[]>([]);
  const [onlyReview, setOnlyReview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const me = useMe();

  function show(d: AccountMapResponse) {
    setData(d);
    setDraft(initialDraft(d.accounts));
    setRules(d.rules);
  }

  useEffect(() => {
    api<AccountMapResponse>(`/engagements/${id}/account-map`).then(show).catch((e) => setError(errorText(e)));
  }, [id]);

  const label = useMemo(() => Object.fromEntries((data?.categories ?? []).map((c) => [c.key, c.label])), [data]);
  const groups = useMemo(() => [...new Set((data?.categories ?? []).map((c) => c.group))], [data]);
  if (!data) return <div>{error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>}</div>;

  const rows = onlyReview ? data.accounts.filter(needsReview) : data.accounts;
  const cov = coverage(data.accounts, draft);
  const unconfirmed = data.accounts.filter((a) => !a.confirmed).length;
  const high = data.accounts.filter((a) => !draft[a.account] && a.suggestion.confidence === "tinggi" && a.suggestion.category).length;

  async function save() {
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      show(
        await putJson<AccountMapResponse>(`/engagements/${id}/account-map`, {
          account_map: toAccountMap(draft),
          disabled_rules: disabledRules(rules),
        }),
      );
      setMsg("Pemetaan tersimpan dan tercatat di audit log. Jalankan ulang uji jurnal agar dipakai.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const setRule = (i: number, patch: Partial<AccountRule>) => setRules((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));

  return (
    <div className="space-y-6">
      <div>
        <Link href={`/engagements/${id}`} className="text-sm underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="mt-2 text-2xl font-semibold">Pemetaan akun untuk lawan akun (K11)</h1>
        <p className="muted text-sm">
          Kategori setiap akun menentukan aturan kombinasi tidak lazim (mis. Pendapatan lawan Beban). Usulan berasal dari
          penugasan sebelumnya atau dari nama dan nomor akun; periksa dan simpan. Akun tanpa kategori tidak dinilai aturan.
        </p>
      </div>
      <ErrorBox message={error} />

      <section className="card space-y-3">
        <div className="flex flex-col gap-1">
          <StatusLine status={cov.mapped === cov.total ? "good" : "warning"}>
            {formatInt(cov.mapped)} dari {formatInt(cov.total)} akun punya kategori · {formatInt(unconfirmed)} belum dikonfirmasi
          </StatusLine>
          {data.previous_engagement && (
            <StatusLine status="none">
              Usulan memakai pemetaan penugasan {data.previous_engagement.client_name} periode {data.previous_engagement.period_end}.
            </StatusLine>
          )}
          {!data.gl_upload_id && <StatusLine status="warning">Belum ada data GL di penugasan ini.</StatusLine>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <button className={`chip ${!onlyReview ? "chip-on" : ""}`} onClick={() => setOnlyReview(false)}>
            Semua akun
          </button>
          <button className={`chip ${onlyReview ? "chip-on" : ""}`} onClick={() => setOnlyReview(true)}>
            Perlu diperiksa ({formatInt(data.accounts.filter(needsReview).length)})
          </button>
          <button className="btn-outline ml-auto" disabled={!high} onClick={() => setDraft((d) => acceptHigh(data.accounts, d))}>
            Terima {formatInt(high)} usulan keyakinan tinggi
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>No akun</th>
                <th>Nama akun</th>
                <th className="text-right">Jurnal</th>
                <th className="text-right">Debit / kredit</th>
                <th>Kategori</th>
                <th>Usulan</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.account}>
                  <td className="font-mono text-xs">{a.account}</td>
                  <td className="text-xs">{a.name ?? <i className="muted">tidak ada di GL ini</i>}</td>
                  <td className="text-right tabular-nums">{formatInt(a.journals)}</td>
                  <td className="whitespace-nowrap text-right text-xs tabular-nums">
                    {formatRp(a.debit)} / {formatRp(a.credit)}
                  </td>
                  <td>
                    <select
                      className="input"
                      aria-label={`Kategori akun ${a.account}`}
                      value={draft[a.account] ?? ""}
                      onChange={(e) => setDraft((d) => ({ ...d, [a.account]: e.target.value }))}
                    >
                      <option value="">— belum dipetakan —</option>
                      {groups.map((g) => (
                        <optgroup key={g} label={g}>
                          {data.categories
                            .filter((c) => c.group === g)
                            .map((c) => (
                              <option key={c.key} value={c.key}>
                                {c.label}
                              </option>
                            ))}
                        </optgroup>
                      ))}
                    </select>
                  </td>
                  <td className="text-xs">
                    {a.confirmed ? (
                      <span className="muted">dikonfirmasi</span>
                    ) : a.suggestion.category ? (
                      <>
                        {draft[a.account] !== a.suggestion.category && (
                          <button
                            className="underline"
                            onClick={() => setDraft((d) => ({ ...d, [a.account]: a.suggestion.category ?? "" }))}
                          >
                            Pakai: {label[a.suggestion.category] ?? a.suggestion.category}
                          </button>
                        )}{" "}
                        <b className={CONF[a.suggestion.confidence ?? ""] ?? ""}>{a.suggestion.confidence}</b> · {a.suggestion.source}
                        <span className="muted block">{a.suggestion.reason}</span>
                      </>
                    ) : (
                      <span className="muted">{a.suggestion.reason}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card space-y-3">
        <div>
          <h2 className="h2 mb-1">Aturan kombinasi tidak lazim (standar)</h2>
          <p className="muted text-xs">
            Dinonaktifkan hanya bila wajar untuk bisnis klien ini; alasan wajib diisi dan masuk ke KKP (JE-3).
          </p>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>Aktif</th>
              <th>Debit</th>
              <th>Kredit</th>
              <th>Mengapa tidak lazim</th>
              <th>Alasan dinonaktifkan</th>
            </tr>
          </thead>
          <tbody>
            {rules.map((r, i) => (
              <tr key={`${r.debit}|${r.credit}`}>
                <td>
                  <input type="checkbox" aria-label={`Aktifkan Dr ${r.debit} Cr ${r.credit}`} checked={r.enabled} onChange={(e) => setRule(i, { enabled: e.target.checked })} />
                </td>
                <td className="text-xs">{label[r.debit] ?? r.debit}</td>
                <td className="text-xs">{label[r.credit] ?? r.credit}</td>
                <td className="text-xs">{r.reason}</td>
                <td>
                  {!r.enabled && (
                    <input
                      className="input w-full"
                      aria-label={`Alasan menonaktifkan Dr ${r.debit} Cr ${r.credit}`}
                      value={r.disabled_reason ?? ""}
                      onChange={(e) => setRule(i, { disabled_reason: e.target.value })}
                    />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card flex flex-wrap items-center gap-3">
        {me && <span className="text-sm">Dikonfirmasi oleh {me.name}</span>}
        <button className="btn" onClick={save} disabled={busy}>
          {busy ? "Menyimpan…" : "Simpan pemetaan"}
        </button>
        {msg && <span className="text-sm">{msg}</span>}
      </section>
    </div>
  );
}
