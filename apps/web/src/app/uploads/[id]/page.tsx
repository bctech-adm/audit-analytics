"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { LayoutPanel } from "@/components/layout-panel";
import { Badge, ErrorBox, Hash } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { canConfirmMapping, canRunAudit, formatCell, formatDate } from "@/lib/format";
import { activeOption, applyRule, buildRules, initialRows, isPoorOption, type MappingRow } from "@/lib/mapping";
import { useMe } from "@/lib/me";
import { defaultTests, irrelevantReason } from "@/lib/relevance";
import type {
  AuditEnqueued,
  JournalOption,
  LayoutChange,
  MappingResult,
  Overview,
  RunSummary,
  Template,
  TestInfo,
  Upload,
  ValidationSummary,
} from "@/lib/types";

interface UploadData {
  upload: Upload;
  template: Template;
  tests: TestInfo[];
  runs: RunSummary[];
  hasTb: boolean;
  hasReceipts: boolean;
  hasPayments: boolean;
}

async function fetchUploadData(id: string): Promise<UploadData> {
  const upload = await api<Upload>(`/uploads/${id}`);
  const [template, tests, runs, overview] = await Promise.all([
    api<Template>(`/templates/${upload.template_id}`),
    api<TestInfo[]>("/tests"),
    api<RunSummary[]>(`/runs?upload_id=${encodeURIComponent(id)}`),
    upload.engagement_id ? api<Overview>(`/engagements/${upload.engagement_id}/overview`) : null,
  ]);
  const has = (code: string) => !!overview?.uploads.some((u) => u.template_code === code && u.dataset_sha256);
  return { upload, template, tests, runs, hasTb: has("trial-balance"), hasReceipts: has("cash-receipts"), hasPayments: has("cash-disbursements") };
}

export default function UploadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();

  const [upload, setUpload] = useState<Upload | null>(null);
  const [template, setTemplate] = useState<Template | null>(null);
  const [tests, setTests] = useState<TestInfo[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [hasTb, setHasTb] = useState(false);
  const [hasReceipts, setHasReceipts] = useState(false);
  const [hasPayments, setHasPayments] = useState(false);
  // poor journal option the user explicitly accepted; another choice must be accepted again
  const [accepted, setAccepted] = useState<string | null>(null);
  const [rows, setRows] = useState<MappingRow[]>([]);
  const me = useMe();
  const [validation, setValidation] = useState<ValidationSummary | null>(null);
  const [selectedTests, setSelectedTests] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // initForms: (re)initialise mapping rows and test selection from server data.
  const apply = useCallback((d: UploadData, initForms: boolean) => {
    setUpload(d.upload);
    setTemplate(d.template);
    setTests(d.tests);
    setRuns(d.runs);
    setHasTb(d.hasTb);
    setHasReceipts(d.hasReceipts);
    setHasPayments(d.hasPayments);
    setValidation(d.upload.validation);
    if (initForms) {
      setRows(initialRows(d.template.fields, d.upload));
      setSelectedTests(
        defaultTests(
          d.template.code,
          d.template.default_tests,
          !!d.upload.engagement_id,
          d.hasTb,
          d.hasReceipts,
          d.hasPayments,
        ),
      );
    }
  }, []);

  useEffect(() => {
    fetchUploadData(id)
      .then((d) => apply(d, true))
      .catch((e) => setError(errorText(e)));
  }, [id, apply]);

  function updateRow(i: number, patch: Partial<MappingRow>) {
    setRows((prev) => prev.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  }

  async function changeLayout(change: LayoutChange) {
    setError(null);
    setBusy(true);
    try {
      await postJson<Upload>(`/uploads/${id}/layout`, change);
      apply(await fetchUploadData(id), true);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function confirmMapping() {
    setError(null);
    let rules;
    try {
      rules = buildRules(rows);
    } catch (e) {
      setError(errorText(e));
      return;
    }
    setBusy(true);
    try {
      const res = await postJson<MappingResult>(`/uploads/${id}/mapping`, {
        rules,
        accept_poor_journal: poorOption && accepted === journalOption?.method,
      });
      apply(await fetchUploadData(id), false);
      setValidation(res.validation);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function runAudit() {
    setError(null);
    setBusy(true);
    try {
      const res = await postJson<AuditEnqueued>(`/uploads/${id}/audit`, { test_codes: selectedTests });
      router.push(`/runs/${res.run_id}`);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  if (!upload || !template) {
    return (
      <div>
        <ErrorBox message={error} />
        {!error && <p className="text-sm">Memuat…</p>}
      </div>
    );
  }

  const editable = canConfirmMapping(upload.status);
  const fieldLabel = (key: string) => template.fields.find((f) => f.key === key)?.label ?? key;
  const sampleCols = upload.headers;
  const journalOption = activeOption(rows, upload.journal_options);
  const poorOption = isPoorOption(journalOption, upload.journal_options);

  return (
    <div className="space-y-6">
      <div>
        <Link href={upload.engagement_id ? `/engagements/${upload.engagement_id}` : "/"} className="text-sm underline">
          {upload.engagement_id ? "← Kembali ke penugasan" : "← Beranda"}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold">{upload.filename}</h1>
      </div>
      <ErrorBox message={error} />

      <section className="card space-y-1">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <Badge value={upload.status} />
          <span>
            Template: <b>{template.name}</b> ({template.code} v{template.version})
          </span>
          <span>Sumber: {upload.source_kind}</span>
          <span>Ukuran: {upload.file_size} byte</span>
          <span>Baris: {upload.row_count ?? "-"}</span>
          <span>Dibuat: {formatDate(upload.created_at)}</span>
        </div>
        <Hash label="file_sha256" value={upload.file_sha256} />
        <Hash label="dataset_sha256" value={upload.dataset_sha256} />
        {upload.error && <p className="text-sm text-red-700 dark:text-red-300">Galat: {upload.error}</p>}
      </section>

      <LayoutPanel upload={upload} editable={editable} busy={busy} onChange={changeLayout} />

      <section className="card">
        <h2 className="h2">Kolom sumber &amp; contoh data</h2>
        <div className="overflow-x-auto">
          <table className="tbl">
            <thead>
              <tr>
                {sampleCols.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {upload.sample_rows.slice(0, 5).map((r, i) => (
                <tr key={i}>
                  {sampleCols.map((h) => (
                    <td key={h}>{formatCell(r[h])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs text-black/60 dark:text-white/60">
          Menampilkan maksimal 5 dari {upload.sample_rows.length} baris contoh.
        </p>
      </section>

      <section className="card space-y-3">
        <h2 className="h2">Pemetaan kolom</h2>
        <p className="text-sm text-black/60 dark:text-white/60">
          {upload.mapping
            ? `Pemetaan dikonfirmasi (profil ${upload.mapping.id}) oleh ${upload.mapping.confirmed_by}.`
            : upload.profile
              ? `Diisi dari profil tersimpan ${upload.profile.id} (dikonfirmasi oleh ${upload.profile.confirmed_by}).`
              : "Diisi dari saran detektor. Periksa setiap baris sebelum konfirmasi."}
        </p>
        <div className="overflow-x-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>Field template</th>
                <th>Kolom sumber</th>
                <th>Transformasi (JSON)</th>
                <th>Keyakinan</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${r.target_field}-${i}`}>
                  <td>
                    <div className="font-medium">{fieldLabel(r.target_field)}</div>
                    <div className="mono text-black/60 dark:text-white/60">{r.target_field}</div>
                  </td>
                  <td>
                    {r.derived ? (
                      <span className="text-xs italic">turunan (tanpa satu kolom sumber)</span>
                    ) : (
                      <select
                        className="input"
                        value={r.source_column ?? ""}
                        disabled={!editable}
                        onChange={(e) => updateRow(i, { source_column: e.target.value || null })}
                      >
                        <option value="">— tidak dipetakan —</option>
                        {upload.headers.map((h) => (
                          <option key={h} value={h}>
                            {h}
                          </option>
                        ))}
                      </select>
                    )}
                  </td>
                  <td>
                    <input
                      className="input w-full min-w-64 font-mono text-xs"
                      value={r.transformText}
                      disabled={!editable}
                      placeholder={r.derived ? "empty = drop this rule" : '{"kind": "rename"}'}
                      onChange={(e) => updateRow(i, { transformText: e.target.value })}
                    />
                  </td>
                  <td>{r.confidence === null ? "-" : `${Math.round(r.confidence * 100)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {editable && upload.journal_options.length > 0 && (
          <JournalOptions
            options={upload.journal_options}
            active={journalOption}
            poor={poorOption}
            accepted={accepted === journalOption?.method}
            onAccept={(yes) => setAccepted(yes && journalOption ? journalOption.method : null)}
            onUse={(o) => setRows((prev) => applyRule(prev, o.rule))}
          />
        )}
        {editable && (
          <div className="flex flex-wrap items-end gap-3">
            {me && <span className="text-sm">Dikonfirmasi oleh {me.name}</span>}
            <button
              className="btn"
              onClick={confirmMapping}
              disabled={busy || (poorOption && accepted !== journalOption?.method)}
            >
              {busy ? "Memproses…" : "Konfirmasi pemetaan & validasi"}
            </button>
          </div>
        )}
      </section>

      {validation && <ValidationPanel validation={validation} />}

      {upload.engagement_id && upload.dataset_sha256 && (
        <div className="card flex flex-wrap items-center justify-between gap-3 border-green-600/40 bg-green-50 text-sm dark:bg-green-950/40">
          <span>Data sudah tersimpan dan terkunci (SHA-256). Lanjutkan analisis di dashboard penugasan.</span>
          <Link className="btn" href={`/engagements/${upload.engagement_id}`}>
            Buka dashboard penugasan
          </Link>
        </div>
      )}

      {canRunAudit(upload.status, upload.dataset_sha256) && (
        <section className="card space-y-3">
          <h2 className="h2">Jalankan audit</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {tests.map((t) => {
              const missing = t.required_roles.filter((role) => !(role in template.roles));
              const reason = missing.length
                ? `template tidak punya role: ${missing.join(", ")}`
                : irrelevantReason(t.code, template.code, upload, hasTb, hasReceipts, hasPayments);
              return (
                <label key={t.code} className={`flex items-start gap-2 text-sm ${reason ? "opacity-50" : ""}`}>
                  <input
                    type="checkbox"
                    className="mt-1"
                    disabled={reason !== null}
                    checked={selectedTests.includes(t.code)}
                    onChange={(e) =>
                      setSelectedTests((prev) =>
                        e.target.checked ? [...prev, t.code] : prev.filter((c) => c !== t.code),
                      )
                    }
                  />
                  <span>
                    <span className="font-medium">{t.code}</span>
                    <span className="block text-xs text-black/60 dark:text-white/60">
                      {reason ?? `role: ${t.required_roles.join(", ") || "-"}`}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          <button className="btn" onClick={runAudit} disabled={busy || selectedTests.length === 0}>
            {busy ? "Memulai…" : "Jalankan audit"}
          </button>
        </section>
      )}

      <section className="card">
        <h2 className="h2">Riwayat run</h2>
        {runs.length === 0 ? (
          <p className="text-sm">Belum ada run.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Run</th>
                <th>Status</th>
                <th>Tes</th>
                <th>Temuan</th>
                <th>Dibuat</th>
                <th>Selesai</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link className="mono underline" href={`/runs/${r.id}`}>
                      {r.id.slice(0, 8)}
                    </Link>
                  </td>
                  <td>
                    <Badge value={r.status} />
                  </td>
                  <td>{r.test_codes.join(", ")}</td>
                  <td>{r.finding_count}</td>
                  <td>{formatDate(r.created_at)}</td>
                  <td>{formatDate(r.finished_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

function JournalOptions({
  options,
  active,
  poor,
  accepted,
  onAccept,
  onUse,
}: {
  options: JournalOption[];
  active: JournalOption | null;
  poor: boolean;
  accepted: boolean;
  onAccept: (yes: boolean) => void;
  onUse: (o: JournalOption) => void;
}) {
  const label = (o: JournalOption) => {
    const t = o.rule.transform as { date: string; columns?: string[] };
    const same = `Satu jurnal = ${[t.date, ...(t.columns ?? [])].join(" + ")} sama`;
    if (o.method === "group") return same;
    return o.method === "group_match"
      ? `${same}, lalu selisih debit/kredit pada tanggal yang sama yang saling menutup digabung (${o.merged} jurnal gabungan bertanda AUTO-M…, perlu ditelaah)`
      : `Baris berurutan pada ${t.date} yang sama sampai debit = kredit`;
  };
  return (
    <div className="space-y-2 rounded-md border border-amber-500/50 bg-amber-50 p-3 text-sm dark:bg-amber-950/30">
      <p>
        <b>File ini tidak memiliki No Jurnal yang lengkap.</b> Pilih cara membentuk nomor jurnal (ditandai{" "}
        <span className="font-mono">AUTO-…</span>), atau minta nomor jurnal ke klien. Baris yang sudah bernomor tidak
        diubah.
      </p>
      <ul className="space-y-1">
        {options.map((o, i) => (
          <li key={o.method} className="flex items-start gap-2">
            <button
              className={`${o === active ? "btn" : "btn-outline"} shrink-0`}
              aria-pressed={o === active}
              onClick={() => onUse(o)}
            >
              {o === active ? "✓ Dipakai" : "Pakai"}
            </button>
            <span>
              {i === 0 && <b className="text-green-700 dark:text-green-400">Disarankan. </b>}
              {label(o)}: {o.journals} jurnal, {o.unbalanced} tidak seimbang ({o.unbalanced_lines} baris)
            </span>
          </li>
        ))}
      </ul>
      {poor && active && (
        <div
          role="alert"
          className="space-y-2 rounded-md border border-red-600/50 bg-red-50 p-3 text-red-800 dark:bg-red-950/50 dark:text-red-200"
        >
          <p>
            <b>
              Opsi yang dipakai membuat {active.unbalanced} jurnal tidak seimbang; opsi yang disarankan hanya{" "}
              {options[0].unbalanced}.
            </b>{" "}
            Pengelompokan ini kemungkinan tidak cocok untuk file ini, sehingga hasil uji per jurnal tidak dapat
            diandalkan. Data yang sudah disimpan tidak bisa diubah.
          </p>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={accepted} onChange={(e) => onAccept(e.target.checked)} />
            Saya memahami dan tetap memakai opsi ini
          </label>
        </div>
      )}
    </div>
  );
}

function ValidationPanel({ validation }: { validation: ValidationSummary }) {
  return (
    <section className="card space-y-3">
      <h2 className="h2">Validasi (percobaan {validation.attempt})</h2>
      <div className="flex gap-4 text-sm">
        <span>
          <Badge value="error" /> {validation.errors}
        </span>
        <span>
          <Badge value="warning" /> {validation.warnings}
        </span>
        <span>
          <Badge value="info" /> {validation.infos}
        </span>
      </div>
      {validation.errors > 0 && (
        <p className="text-sm">Data tidak disimpan. Perbaiki pemetaan di atas lalu konfirmasi lagi, atau unggah ulang file.</p>
      )}
      {validation.issues.length > 0 && (
        <div className="max-h-96 overflow-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>Baris</th>
                <th>Field</th>
                <th>Tingkat</th>
                <th>Pesan</th>
              </tr>
            </thead>
            <tbody>
              {validation.issues.map((iss, i) => (
                <tr key={i}>
                  <td>{iss.row_index ?? "-"}</td>
                  <td className="mono">{iss.field ?? "-"}</td>
                  <td>
                    <Badge value={iss.severity} />
                  </td>
                  <td>{iss.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
