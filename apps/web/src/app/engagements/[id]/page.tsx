"use client";

// Engagement dashboard: journal-entry testing results (KKP Uji Jurnal JE-0/2/3/4 equivalents).
import Link from "next/link";
import { useParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { CriteriaBars, MonthlyColumns } from "@/components/charts";
import { GlBalance } from "@/components/gl-balance";
import { ContraAccounts } from "@/components/contra-accounts";
import { GlLines } from "@/components/gl-lines";
import { Badge, ErrorBox, Hash, StatTile, StatusLine } from "@/components/ui";
import { api, errorText, patchJson, postJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import {
  ACCOUNT_CATEGORIES,
  filterJournals,
  formatDay,
  formatInt,
  formatCategories,
  formatPairs,
  formatRp,
  formatRpShort,
  latestDataset,
  latestGlRun,
  parseCategories,
  parseList,
  parsePairs,
} from "@/lib/je";
import type {
  AuditEnqueued,
  ContraPair,
  Engagement,
  EngagementUpload,
  Finding,
  JournalHit,
  Overview,
  RollforwardRow,
  RowsResponse,
  Workpaper,
} from "@/lib/types";

const PAGE = 50;

async function fetchOverview(id: string): Promise<[Overview, Finding[], Workpaper]> {
  const [o, wp] = await Promise.all([
    api<Overview>(`/engagements/${id}/overview`),
    api<Workpaper>(`/engagements/${id}/workpaper`),
  ]);
  const f = o.latest_run ? await api<Finding[]>(`/runs/${o.latest_run.id}/findings`) : [];
  return [o, f, wp];
}

export default function EngagementPage() {
  const { id } = useParams<{ id: string }>();
  const [ov, setOv] = useState<Overview | null>(null);
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const [wp, setWp] = useState<Workpaper | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      fetchOverview(id).then(([o, f, w]) => {
        setOv(o);
        setFindings(f);
        setWp(w);
      }),
    [id],
  );

  useEffect(() => {
    fetchOverview(id)
      .then(([o, f, w]) => {
        setOv(o);
        setFindings(f);
        setWp(w);
      })
      .catch((e) => setError(errorText(e)));
  }, [id]);

  const current = ov ? latestGlRun(ov.runs, ov.uploads) : null;
  const pending = current?.status === "queued" || current?.status === "running";
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(() => load().catch((e) => setError(errorText(e))), 2000);
    return () => clearInterval(t);
  }, [pending, load]);

  if (!ov) {
    return (
      <div>
        <ErrorBox message={error} />
        {!error && <p className="text-sm">Memuat…</p>}
      </div>
    );
  }

  const eng = ov.engagement;
  const gl = latestDataset(ov.uploads, "general-ledger");
  const tb = latestDataset(ov.uploads, "trial-balance");
  const run = ov.latest_run;

  async function runTests() {
    if (!gl) return;
    setBusy(true);
    setError(null);
    try {
      await postJson<AuditEnqueued>(`/uploads/${gl.id}/audit`, {});
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <Link href="/" className="text-sm underline">
          ← Semua penugasan
        </Link>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">{eng.client_name}</h1>
            <p className="muted text-sm">
              Periode {formatDay(eng.period_start)} – {formatDay(eng.period_end)} · Tanggal neraca{" "}
              {formatDay(eng.balance_date)} · Materialitas {formatRp(eng.overall_materiality)} · Materialitas pelaksanaan{" "}
              {formatRp(eng.performance_materiality)}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {run && (
              <Link className="btn" href={`/engagements/${eng.id}/kertas-kerja`}>
                Kertas kerja (JE-4/5/6)
              </Link>
            )}
            {run && run.test_codes.includes("je_risk_screening") && (
              <a className="btn-outline" href={`/api/runs/${run.id}/kkp.xlsx`}>
                Unduh KKP Uji Jurnal (.xlsx)
              </a>
            )}
            <button className="btn-outline" onClick={runTests} disabled={busy || pending || !gl}>
              {pending ? "Uji jurnal berjalan…" : busy ? "Memulai…" : run ? "Jalankan ulang uji jurnal" : "Jalankan uji jurnal"}
            </button>
          </div>
        </div>
      </div>
      <ErrorBox message={error} />

      <DataSources engagementId={eng.id} uploads={ov.uploads} gl={gl} tb={tb} />

      {current && current.id !== run?.id && (
        <div className="card flex flex-wrap items-center gap-3 text-sm">
          <Badge value={current.status} />
          <span>
            Run terbaru {current.id.slice(0, 8)} ({current.test_codes.join(", ")})
            {pending && " — memperbarui tiap 2 detik…"}
          </span>
          {current.error && <span className="text-red-700 dark:text-red-300">Galat: {current.error}</span>}
          <Link className="underline" href={`/runs/${current.id}`}>
            detail
          </Link>
        </div>
      )}

      {!run ? (
        <section className="card text-sm">
          {gl
            ? "Data GL siap. Klik “Jalankan uji jurnal” untuk menghitung integritas data, rollforward, penyaringan K1–K11, dan lawan akun."
            : "Unggah data GL (dan TB untuk rollforward) untuk memulai uji jurnal."}
        </section>
      ) : (
        <Results ov={ov} findings={findings ?? []} glUploadId={run.upload_id} />
      )}

      {run && wp && <WorkpaperProgress engagementId={eng.id} wp={wp} prio={ov.summaries.je_risk_screening?.data.priority_journals ?? 0} />}

      <ScreeningParams engagement={eng} onSaved={load} />

      <section className="card">
        <h2 className="h2">Riwayat run</h2>
        {ov.runs.length === 0 ? (
          <p className="text-sm">Belum ada run.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Run</th>
                <th>Status</th>
                <th>Tes</th>
                <th>Dataset GL (SHA-256)</th>
                <th>Dataset TB</th>
                <th>Dibuat</th>
              </tr>
            </thead>
            <tbody>
              {ov.runs.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link className="mono underline" href={`/runs/${r.id}`}>
                      {r.id.slice(0, 8)}
                    </Link>
                  </td>
                  <td>
                    <Badge value={r.status} />
                  </td>
                  <td className="text-xs">{r.test_codes.join(", ")}</td>
                  <td className="mono">{r.dataset_sha256?.slice(0, 16) ?? "-"}</td>
                  <td className="mono">{r.datasets?.tb?.dataset_sha256.slice(0, 16) ?? "-"}</td>
                  <td>{formatDate(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

function DataSources({
  engagementId,
  uploads,
  gl,
  tb,
}: {
  engagementId: string;
  uploads: EngagementUpload[];
  gl: EngagementUpload | null;
  tb: EngagementUpload | null;
}) {
  const slot = (title: string, code: string, ds: EngagementUpload | null, hint: string) => (
    <div className="card space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">{title}</h3>
        <Link className="btn-outline" href={`/upload?engagement=${engagementId}&template=${code}`}>
          {ds ? "Ganti" : "Unggah"}
        </Link>
      </div>
      {ds ? (
        <>
          <p className="text-sm">
            <Link className="underline" href={`/uploads/${ds.id}`}>
              {ds.filename}
            </Link>{" "}
            · {formatInt(ds.row_count)} baris · <Badge value={ds.status} />
          </p>
          <Hash label="SHA-256 dataset" value={ds.dataset_sha256} />
        </>
      ) : (
        <p className="muted text-sm">{hint}</p>
      )}
    </div>
  );
  const pendingUploads = uploads.filter((u) => !u.dataset_sha256);
  const others = uploads.filter(
    (u) => u.dataset_sha256 && !["general-ledger", "trial-balance"].includes(u.template_code),
  );
  return (
    <section className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2">
        {slot("Buku besar / data jurnal (GL)", "general-ledger", gl, "Wajib: seluruh baris jurnal periode audit.")}
        {slot("Neraca saldo (TB)", "trial-balance", tb, "Untuk rollforward: saldo awal + mutasi GL = saldo akhir TB.")}
      </div>
      {pendingUploads.length > 0 && (
        <div className="card text-sm">
          <b>Menunggu konfirmasi pemetaan:</b>{" "}
          {pendingUploads.map((u, i) => (
            <Fragment key={u.id}>
              {i > 0 && ", "}
              <Link className="underline" href={`/uploads/${u.id}`}>
                {u.filename}
              </Link>{" "}
              ({u.template_name})
            </Fragment>
          ))}
        </div>
      )}
      {others.length > 0 && (
        <div className="card text-sm">
          <b>Data lain:</b>{" "}
          {others.map((u, i) => (
            <Fragment key={u.id}>
              {i > 0 && ", "}
              <Link className="underline" href={`/uploads/${u.id}`}>
                {u.filename}
              </Link>{" "}
              ({u.template_name})
            </Fragment>
          ))}
        </div>
      )}
    </section>
  );
}

function Results({ ov, findings, glUploadId }: { ov: Overview; findings: Finding[]; glUploadId: string }) {
  const bal = ov.summaries.je_balance;
  const scr = ov.summaries.je_risk_screening;
  const rf = ov.summaries.tb_rollforward;
  const glb = ov.summaries.gl_running_balance;
  const contra = ov.summaries.contra_accounts;
  const [criterion, setCriterion] = useState<string | null>(null);

  const journals = useMemo(
    () =>
      findings
        .filter((f) => f.test_code === "je_risk_screening" && f.data.kind === "journal")
        .map((f) => ({ ...(f.data as unknown as JournalHit), row_refs: f.row_refs })),
    [findings],
  );
  const rollforward = useMemo(
    () =>
      findings
        .filter((f) => f.test_code === "tb_rollforward" && f.data.kind === "rollforward")
        .map((f) => f.data as unknown as RollforwardRow),
    [findings],
  );
  const contraPairs = useMemo(
    () =>
      findings
        .filter((f) => f.test_code === "contra_accounts" && f.data.kind === "contra_pair")
        .map((f) => f.data as unknown as ContraPair),
    [findings],
  );
  const unbalanced = findings.filter((f) => f.test_code === "je_balance" && f.data.kind === "unbalanced_journal");

  const balOk = bal && bal.severity !== "error";
  const rfOk = rf && rf.severity !== "error";

  return (
    <>
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatTile
          label="Jurnal dalam populasi"
          value={formatInt(bal?.data.journal_count)}
          sub={`${formatInt(bal?.data.row_count)} baris · ${formatDay(bal?.data.first_posting)} – ${formatDay(bal?.data.last_posting)}`}
        />
        <StatTile
          label="Total debit = kredit?"
          value={formatRpShort(bal?.data.total_debit)}
          sub={`Dr ${formatRp(bal?.data.total_debit)} · Cr ${formatRp(bal?.data.total_credit)}`}
        />
        <StatTile
          label="Selisih Dr – Cr"
          value={formatRpShort(bal?.data.difference)}
          sub={`${formatInt(bal?.data.unbalanced_count)} jurnal tidak seimbang`}
          status={bal ? (balOk ? "good" : "critical") : "none"}
        />
        <StatTile
          label="Selisih rollforward"
          value={rf ? formatInt(rf.data.exception_count) : "—"}
          sub={rf ? `dari ${formatInt(rf.data.account_count)} akun` : "TB belum diunggah"}
          status={rf ? (rfOk ? "good" : "critical") : "none"}
        />
        <StatTile
          label="Terkena ≥1 kriteria"
          value={formatInt(scr?.data.flagged_journals)}
          sub={scr ? `${((100 * scr.data.flagged_journals) / Math.max(1, scr.data.journal_count)).toFixed(1)}% dari jurnal` : undefined}
        />
        <StatTile
          label={`Prioritas (≥${scr?.data.priority_min_criteria ?? 2} kriteria)`}
          value={formatInt(scr?.data.priority_journals)}
          sub="diuji 100% di JE-4"
          status={scr ? (scr.data.priority_journals > 0 ? "warning" : "good") : "none"}
        />
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-3">
          <h2 className="h2">Integritas & kelengkapan populasi (JE-2)</h2>
          <StatusLine status={bal ? (balOk ? "good" : "critical") : "none"}>
            <b>Integritas data:</b> {bal?.summary ?? "belum diuji"}
          </StatusLine>
          {!!bal?.data.derived_journal_count && (
            <StatusLine status="warning">
              <b>No Jurnal bentukan sistem:</b> {formatInt(bal.data.derived_journal_count)} dari{" "}
              {formatInt(bal.data.journal_count)} nomor jurnal (AUTO-…) tidak berasal dari klien. Keseimbangan per jurnal
              bergantung pada aturan pengelompokan yang dikonfirmasi.
            </StatusLine>
          )}
          <StatusLine status={rf ? (rfOk ? "good" : "critical") : "none"}>
            <b>Rollforward:</b> {rf?.summary ?? "tidak dapat diuji — TB belum tersedia, kelengkapan populasi GL belum terbukti. Unggah TB lalu jalankan ulang."}
          </StatusLine>
          {glb && (
            <StatusLine
              status={
                glb.data.untestable
                  ? "none"
                  : glb.severity === "error"
                    ? "critical"
                    : glb.severity === "warning"
                      ? "warning"
                      : "good"
              }
            >
              <b>Saldo berjalan GL (bukan pengganti TB):</b> {glb.summary}
            </StatusLine>
          )}
          {unbalanced.length > 0 && (
            <ul className="ml-6 list-disc text-sm">
              {unbalanced.slice(0, 10).map((f) => (
                <li key={f.id}>{f.summary}</li>
              ))}
            </ul>
          )}
        </div>
        <div className="card">
          <h2 className="h2">Total debit per bulan posting</h2>
          <MonthlyColumns data={bal?.data.monthly ?? []} />
        </div>
      </section>

      {scr && (
        <section className="card space-y-4">
          <div>
            <h2 className="h2 mb-1">Penyaringan risiko K1–K11 (JE-3)</h2>
            <p className="muted text-xs">
              Klik kriteria untuk menyaring daftar jurnal. Angka = jumlah jurnal · nilai baris terkena.
            </p>
          </div>
          <CriteriaBars criteria={scr.data.criteria} selected={criterion} onSelect={setCriterion} />
          <JournalTable
            journals={journals}
            criterion={criterion}
            setCriterion={setCriterion}
            prio={scr.data.priority_min_criteria}
            glUploadId={glUploadId}
          />
        </section>
      )}

      {contra && <ContraAccounts summary={contra} pairs={contraPairs} glUploadId={glUploadId} />}

      <GlBalance findings={findings} />

      {rf && <RollforwardTable rows={rollforward} total={rf.data} />}
    </>
  );
}

function JournalTable({
  journals,
  criterion,
  setCriterion,
  prio,
  glUploadId,
}: {
  journals: (JournalHit & { row_refs: number[] })[];
  criterion: string | null;
  setCriterion: (c: string | null) => void;
  prio: number;
  glUploadId: string;
}) {
  const [onlyPrio, setOnlyPrio] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const [open, setOpen] = useState<string | null>(null);
  const [lines, setLines] = useState<RowsResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const shown = filterJournals(journals, criterion, onlyPrio ? prio : 1);

  async function toggle(j: JournalHit & { row_refs: number[] }) {
    if (open === j.journal_no) {
      setOpen(null);
      return;
    }
    setOpen(j.journal_no);
    setLines(null);
    setErr(null);
    try {
      setLines(await api<RowsResponse>(`/uploads/${glUploadId}/rows?row_index=${j.row_refs.join(",")}`));
    } catch (e) {
      setErr(errorText(e));
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <button className={`chip ${!onlyPrio ? "chip-on" : ""}`} onClick={() => setOnlyPrio(false)}>
          Semua terkena ≥1
        </button>
        <button className={`chip ${onlyPrio ? "chip-on" : ""}`} onClick={() => setOnlyPrio(true)}>
          Prioritas ≥{prio}
        </button>
        {criterion && (
          <button className="chip chip-on" onClick={() => setCriterion(null)}>
            {criterion} ✕
          </button>
        )}
        <span className="muted ml-auto text-xs">{formatInt(shown.length)} jurnal</span>
      </div>
      <div className="overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>No jurnal</th>
              <th>Tgl posting</th>
              <th>Akun debit</th>
              <th>Akun kredit</th>
              <th className="text-right">Nilai</th>
              <th>Kriteria</th>
              <th>Pembuat / penyetuju</th>
              <th>Keterangan</th>
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, limit).map((j) => (
              <Fragment key={j.journal_no}>
                <tr
                  onClick={() => toggle(j)}
                  className={`cursor-pointer hover:bg-black/5 dark:hover:bg-white/10 ${open === j.journal_no ? "bg-blue-50 dark:bg-blue-950" : ""}`}
                >
                  <td className="font-mono text-xs font-semibold">{j.journal_no}</td>
                  <td className="whitespace-nowrap">{formatDay(j.posting_date)}</td>
                  <td className="text-xs">{j.debit_accounts.join(", ")}</td>
                  <td className="text-xs">{j.credit_accounts.join(", ")}</td>
                  <td className="whitespace-nowrap text-right tabular-nums">{formatRp(j.debit_total)}</td>
                  <td>
                    <span className="flex flex-wrap gap-1">
                      {j.criteria.map((c) => (
                        <span
                          key={c}
                          className={`rounded px-1 font-mono text-[11px] ${c === criterion ? "bg-foreground text-background" : "bg-black/5 dark:bg-white/10"}`}
                        >
                          {c}
                        </span>
                      ))}
                    </span>
                  </td>
                  <td className="text-xs">
                    {j.created_by ?? "-"} / {j.approved_by ?? "-"}
                    {j.created_by && j.created_by === j.approved_by && <span className="ml-1 text-red-700 dark:text-red-300">(sama)</span>}
                  </td>
                  <td className="text-xs">{j.description || <i className="muted">kosong</i>}</td>
                </tr>
                {open === j.journal_no && (
                  <tr>
                    <td colSpan={8} className="bg-black/[0.02] dark:bg-white/[0.04]">
                      {err && <ErrorBox message={err} />}
                      {!lines && !err && <p className="text-sm">Memuat baris GL…</p>}
                      {lines && <GlLines rows={lines.rows} />}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length > limit && (
        <button className="btn-outline" onClick={() => setLimit((l) => l + PAGE)}>
          Tampilkan {Math.min(PAGE, shown.length - limit)} lagi
        </button>
      )}
    </div>
  );
}

function RollforwardTable({ rows, total }: { rows: RollforwardRow[]; total: Overview["summaries"]["tb_rollforward"] extends infer T ? T extends { data: infer D } ? D : never : never }) {
  const [onlyDiff, setOnlyDiff] = useState(false);
  const isDiff = (r: RollforwardRow) => Math.abs(r.difference) >= 1 || !r.in_tb;
  const shown = onlyDiff ? rows.filter(isDiff) : rows;
  const money = (v: number | null) => <td className="whitespace-nowrap text-right tabular-nums">{formatRp(v)}</td>;
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2 mb-0">Rollforward saldo per akun (TB awal + mutasi GL = TB akhir)</h2>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)} />
          Hanya akun berselisih
        </label>
      </div>
      <div className="overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>No akun</th>
              <th>Nama akun</th>
              <th className="text-right">Saldo awal</th>
              <th className="text-right">Mutasi debit</th>
              <th className="text-right">Mutasi kredit</th>
              <th className="text-right">Saldo akhir hitungan</th>
              <th className="text-right">Saldo akhir TB</th>
              <th className="text-right">Selisih</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.account} className={isDiff(r) ? "bg-red-50 dark:bg-red-950/40" : ""}>
                <td className="font-mono text-xs">{r.account}</td>
                <td>
                  {r.account_name}
                  {!r.in_tb && <span className="ml-1 text-xs text-red-700 dark:text-red-300">(tidak ada di TB)</span>}
                </td>
                {money(r.opening)}
                {money(r.debit)}
                {money(r.credit)}
                {money(r.computed_closing)}
                {money(r.tb_closing)}
                <td className={`whitespace-nowrap text-right tabular-nums ${isDiff(r) ? "font-semibold text-red-700 dark:text-red-300" : ""}`}>
                  {isDiff(r) ? `✕ ${formatRp(r.difference)}` : "✓ 0"}
                </td>
              </tr>
            ))}
            <tr className="font-semibold">
              <td colSpan={2}>TOTAL</td>
              {money(total.opening)}
              {money(total.debit)}
              {money(total.credit)}
              {money(total.computed_closing)}
              {money(total.tb_closing)}
              {money(total.difference)}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ScreeningParams({ engagement, onSaved }: { engagement: Engagement; onSaved: () => Promise<unknown> }) {
  const p = engagement.effective_screening_params;
  const init = useCallback(
    () => ({
      revenue: (p?.revenue_prefixes ?? []).join(", "),
      estimate: (p?.estimate_prefixes ?? []).join(", "),
      window_start: p?.window_start ?? "",
      window_end: p?.window_end ?? "",
      users: (p?.unusual_users ?? []).join(", "),
      round: String(p?.round_multiple ?? ""),
      pairs: formatPairs(p?.account_pairs),
      contra_max: String(p?.contra_max_journals ?? ""),
      contra_share: String(Number((100 * (p?.contra_max_share ?? 0.05)).toFixed(2))),
      categories: formatCategories(p?.account_categories),
      prio: String(p?.priority_min_criteria ?? 2),
      om: engagement.overall_materiality === null ? "" : String(Number(engagement.overall_materiality)),
      pm: engagement.performance_materiality === null ? "" : String(Number(engagement.performance_materiality)),
    }),
    [p, engagement],
  );
  const [f, setF] = useState(init);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const set = (k: keyof ReturnType<typeof init>) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF((x) => ({ ...x, [k]: e.target.value }));
  const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(/[^\d]/g, "")));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const share = Number(f.contra_share.replace(",", ".")) / 100;
      if (!(share > 0 && share <= 1)) throw new Error("Batas porsi lawan akun harus lebih dari 0 dan paling banyak 100%.");
      await patchJson(`/engagements/${engagement.id}`, {
        overall_materiality: num(f.om),
        performance_materiality: num(f.pm),
        screening_params: {
          revenue_prefixes: parseList(f.revenue),
          estimate_prefixes: parseList(f.estimate),
          window_start: f.window_start || null,
          window_end: f.window_end || null,
          unusual_users: parseList(f.users),
          round_multiple: num(f.round),
          account_pairs: parsePairs(f.pairs),
          contra_max_journals: num(f.contra_max),
          contra_max_share: share,
          account_categories: parseCategories(f.categories),
          priority_min_criteria: Number(f.prio) || 2,
        },
      });
      await onSaved();
      setMsg("Tersimpan dan tercatat di audit log. Jalankan ulang uji jurnal agar parameter baru dipakai.");
    } catch (e2) {
      setErr(errorText(e2));
    } finally {
      setBusy(false);
    }
  }

  const field = (label: string, k: keyof ReturnType<typeof init>, hint: string, type = "text") => (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}</span>
      <input className="input block w-full" type={type} value={f[k]} onChange={set(k)} />
      <span className="muted block text-xs">{hint}</span>
    </label>
  );

  return (
    <section className="card">
      <button
        className="flex w-full items-center justify-between"
        onClick={() => {
          if (!open) setF(init()); // start from the saved values every time the editor opens
          setOpen(!open);
        }}
      >
        <h2 className="h2 mb-0">Parameter penyaringan & materialitas</h2>
        <span className="text-sm">{open ? "Tutup ▲" : "Ubah ▼"}</span>
      </button>
      {open && (
        <form onSubmit={save} className="mt-4 grid gap-4 md:grid-cols-2">
          {err && (
            <div className="md:col-span-2">
              <ErrorBox message={err} />
            </div>
          )}
          {field("Materialitas keseluruhan (Rp)", "om", "Dipakai di memo JE-0.")}
          {field("Materialitas pelaksanaan (Rp)", "pm", "K9: baris ≥ nilai ini.")}
          {field("Awalan akun pendapatan", "revenue", "K1, pisahkan dengan koma (mis. 4).")}
          {field("Awalan akun estimasi", "estimate", "K7: CKPN, provisi, cadangan (mis. 1209, 2301).")}
          {field("Awal window akhir periode", "window_start", "K2: tanggal posting mulai.", "date")}
          {field("Akhir window (setelah tutup buku)", "window_end", "K2: tanggal period lock.", "date")}
          {field("User tidak biasa", "users", "K3: direksi, IT, user tidak dikenal (mis. dir01, itadmin).")}
          {field("Kelipatan angka bulat (Rp)", "round", "K5: nilai baris habis dibagi angka ini.")}
          <label className="block space-y-1 md:col-span-2">
            <span className="text-sm font-medium">Kombinasi akun tidak lazim (K10)</span>
            <textarea className="input block min-h-20 w-full font-mono" value={f.pairs} onChange={set("pairs")} placeholder="12 > 6 Dr Piutang – Cr Beban" />
            <span className="muted block text-xs">
              Satu aturan per baris: awalan akun debit &gt; awalan akun kredit, lalu keterangan. Ditetapkan auditor (deterministik).
            </span>
          </label>
          {field("Lawan akun jarang: maks. jurnal", "contra_max", "K11: pasangan akun muncul di ≤ jumlah jurnal ini. Kosong = tidak dipakai.")}
          {field("Lawan akun jarang: maks. porsi (%)", "contra_share", "K11: dan ≤ persen ini dari jurnal masing-masing akun.")}
          <label className="block space-y-1 md:col-span-2">
            <span className="text-sm font-medium">Kategori akun untuk aturan baku lawan akun (K11)</span>
            <textarea
              className="input block min-h-32 w-full font-mono"
              value={f.categories}
              onChange={set("categories")}
              placeholder={"kas: 1101, 1102\npiutang: 1201\npendapatan: 4\nbeban: 5, 6"}
            />
            <span className="muted block text-xs">
              Satu kategori per baris, diikuti awalan akun: {ACCOUNT_CATEGORIES.join(", ")}. Awalan terpanjang menang. Kosong =
              aturan baku tidak dipakai.
            </span>
          </label>
          {field("Ambang prioritas (jumlah kriteria)", "prio", "Jurnal dengan ≥ jumlah kriteria ini diuji 100%.", "number")}
          <div className="flex items-center gap-3 md:col-span-2">
            <button className="btn" type="submit" disabled={busy}>
              {busy ? "Menyimpan…" : "Simpan parameter"}
            </button>
            {msg && <span className="text-sm">{msg}</span>}
          </div>
        </form>
      )}
    </section>
  );
}

function WorkpaperProgress({ engagementId, wp, prio }: { engagementId: string; wp: Workpaper; prio: number }) {
  const s = wp.summary;
  const signed = wp.entries.signoff;
  const stale = signed.filter((x) => x.stale).length;
  return (
    <section className="card space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2 mb-0">Progres kertas kerja</h2>
        <Link className="underline text-sm" href={`/engagements/${engagementId}/kertas-kerja`}>
          Buka kertas kerja →
        </Link>
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <StatusLine status={s.je_tested >= prio && s.je_incomplete === 0 && prio > 0 ? "good" : "warning"}>
          JE-4: {formatInt(s.je_tested)} dari {formatInt(prio)} jurnal prioritas diuji ({s.je_incomplete} belum selesai)
        </StatusLine>
        <StatusLine status={s.je_exceptions + s.topside_exceptions ? "critical" : "good"}>
          {s.je_exceptions + s.topside_exceptions} pengecualian
        </StatusLine>
        <StatusLine status={s.fraud_indications ? "critical" : s.findings_open ? "warning" : "good"}>
          JE-6: {s.findings} temuan ({s.findings_open} terbuka) · salah saji {formatRp(s.misstatement_total)}
        </StatusLine>
        <StatusLine status={signed.length === 0 ? "none" : stale ? "warning" : "good"}>
          {signed.length} paraf{stale ? ` (${stale} kedaluwarsa)` : ""}
        </StatusLine>
      </div>
    </section>
  );
}
