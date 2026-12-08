"use client";

// Working paper (KKP Uji Jurnal): JE-0 memo, JE-1 process understanding, JE-4 attribute tests, JE-5 top-side, JE-6 findings,
// sign-off, review notes. Every save is a new insert-only version on the server (history kept, audit-logged).
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { TickMarks, useHashTarget } from "@/components/tickmarks";
import { ErrorBox, StatTile, StatusLine } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { ROLE_LABEL, useMe, type Me } from "@/lib/me";
import { formatDay, formatInt, formatRp, formatRpShort } from "@/lib/je";
import { targetTab } from "@/lib/tickmarks";
import type {
  Attributes,
  Engagement,
  Finding,
  FindingData,
  Je1Data,
  JeTestData,
  JournalHit,
  MemoData,
  NoteTarget,
  Overview,
  ReviewNoteData,
  TopsideData,
  Workpaper,
  WpEntry,
  WpKind,
} from "@/lib/types";
import { JE1_EVIDENCE } from "@/lib/types";
import {
  ATTRS,
  CATEGORIES,
  CHANNELS,
  NOTE_STATUS,
  SIGNOFF_ROLES,
  TICKS,
  TOPSIDE_TYPES,
  attributeResult,
  canCloseNote,
  parseAmount,
  resultStatus,
  roleCanSign,
} from "@/lib/workpaper";

type Tab = NoteTarget;
const TABS: { key: Tab; label: string }[] = [
  { key: "je4", label: "JE-4 Uji jurnal terpilih" },
  { key: "je5", label: "JE-5 Top-side & konsolidasi" },
  { key: "je6", label: "JE-6 Temuan" },
  { key: "je1", label: "JE-1 Pemahaman proses" },
  { key: "je0", label: "JE-0 Memo & kesimpulan" },
  { key: "paraf", label: "Paraf & review" },
];

interface Data {
  eng: Engagement;
  wp: Workpaper;
  journals: JournalHit[];
  prio: number;
}

async function fetchData(id: string): Promise<Data> {
  const [ov, wp] = await Promise.all([
    api<Overview>(`/engagements/${id}/overview`),
    api<Workpaper>(`/engagements/${id}/workpaper`),
  ]);
  const findings = ov.latest_run
    ? await api<Finding[]>(`/runs/${ov.latest_run.id}/findings?test_code=je_risk_screening`)
    : [];
  return {
    eng: ov.engagement,
    wp,
    journals: findings.filter((f) => f.data.kind === "journal").map((f) => f.data as unknown as JournalHit),
    prio: ov.summaries.je_risk_screening?.data.priority_min_criteria ?? 2,
  };
}

type SaveFn = (kind: WpKind, ref: string | null, data: object) => Promise<WpEntry | null>;
type MarksFn = (target: string) => React.ReactNode;

export default function WorkpaperPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const [d, setD] = useState<Data | null>(null);
  const [tab, setTab] = useState<Tab>("je4");
  const [error, setError] = useState<string | null>(null);
  const [prefill, setPrefill] = useState<Partial<FindingData> | null>(null);

  useEffect(() => {
    fetchData(id)
      .then(setD)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  // "#finding:2" (cross-ref link) opens the KKP tab of that item and scrolls to its row
  const openTarget = useCallback((t: string) => {
    const tab = targetTab(t);
    if (tab) setTab(tab);
  }, []);
  useHashTarget(!!d, openTarget);

  const save: SaveFn = useCallback(
    async (kind, ref, data) => {
      setError(null);
      try {
        const e = await postJson<WpEntry>(`/engagements/${id}/workpaper`, { kind, ref, data });
        setD(await fetchData(id));
        return e;
      } catch (err) {
        setError(errorText(err));
        return null;
      }
    },
    [id],
  );

  if (!d) {
    return (
      <div>
        <ErrorBox message={error} />
        {!error && <p className="text-sm">Memuat…</p>}
      </div>
    );
  }
  const s = d.wp.summary;
  const memo = d.wp.entries.memo[0]?.data ?? {};
  const notes = d.wp.entries.review_note;
  const openNotes = notes.filter((n) => n.data.status !== "closed");
  const marks: MarksFn = (t) => <TickMarks eid={id} wp={d.wp} target={t} />;

  return (
    <div className="space-y-5">
      <div>
        <Link href={`/engagements/${id}`} className="text-sm underline">
          ← Dashboard {d.eng.client_name}
        </Link>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold">Kertas kerja uji jurnal</h1>
            <p className="muted text-sm">
              Setiap simpan menjadi versi baru (riwayat tidak bisa diubah) dan tercatat di audit log.
            </p>
          </div>
          {me && <span className="muted text-sm">Dicatat atas nama {me.name}</span>}
        </div>
      </div>
      <ErrorBox message={error} />

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <StatTile
          label="Jurnal diuji (JE-4)"
          value={formatInt(s.je_tested)}
          sub={`${formatRpShort(s.je_tested_value)} · ${s.je_incomplete} belum selesai`}
        />
        <StatTile
          label="Pengecualian"
          value={formatInt(s.je_exceptions + s.topside_exceptions)}
          sub={`JE-4 ${s.je_exceptions} · JE-5 ${s.topside_exceptions}`}
          status={s.je_exceptions + s.topside_exceptions ? "critical" : "good"}
        />
        <StatTile label="Temuan (JE-6)" value={formatInt(s.findings)} sub={`${s.findings_open} masih terbuka`} />
        <StatTile label="Total salah saji" value={formatRpShort(s.misstatement_total)} sub={formatRp(s.misstatement_total)} />
        <StatTile
          label="Indikasi kecurangan"
          value={formatInt(s.fraud_indications)}
          sub="komunikasikan ke TCWG (SA 240)"
          status={s.fraud_indications ? "critical" : "good"}
        />
      </section>

      {openNotes.length > 0 && (
        <section className="card space-y-2">
          <h2 className="h2 mb-0">Catatan reviu terbuka ({openNotes.length})</h2>
          <p className="muted text-sm">Persetujuan partner/EQR ditolak selama masih ada catatan yang belum ditutup.</p>
          <ul className="space-y-1 text-sm">
            {openNotes.map((n) => (
              <li key={n.ref}>
                <button className="underline" onClick={() => setTab(n.data.target_ref)}>
                  RN-{n.ref} · {TABS.find((t) => t.key === n.data.target_ref)?.label}
                </button>{" "}
                <span className="muted">
                  {NOTE_STATUS[n.data.status]} · {n.thread?.[0]?.data.text ?? n.data.text}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <nav className="flex flex-wrap gap-1 border-b border-black/10 dark:border-white/15">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.key ? "border-foreground font-semibold" : "border-transparent muted hover:text-foreground"}`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {tab === "je4" && (
        <Je4
          journals={d.journals}
          tests={d.wp.entries.je_test}
          prio={d.prio}
          save={save}
          marks={marks}
          onFinding={(p) => {
            setPrefill(p);
            setTab("je6");
          }}
        />
      )}
      {tab === "je5" && <Je5 memo={memo} entries={d.wp.entries.topside} save={save} marks={marks} />}
      {tab === "je6" && (
        <Je6
          entries={d.wp.entries.finding}
          tests={d.wp.entries.je_test}
          prefill={prefill}
          clearPrefill={() => setPrefill(null)}
          save={save}
          marks={marks}
        />
      )}
      {tab === "je1" && <Je1 aspects={d.wp.je1_aspects} entries={d.wp.entries.je1} save={save} />}
      {tab === "je0" && <Je0 memo={memo} save={save} />}
      {tab === "paraf" && <Signoff wp={d.wp} save={save} me={me} />}
      <Notes key={tab} target={tab} notes={notes.filter((n) => n.data.target_ref === tab)} save={save} me={me} />
    </div>
  );
}

function TickSelect({ value, onChange }: { value: string | null | undefined; onChange: (v: string | null) => void }) {
  return (
    <select
      className={`input w-12 appearance-none px-1 text-center ${value === "✗" ? "border-red-500 text-red-700 dark:text-red-300" : ""}`}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value || null)}
    >
      <option value="" />
      {TICKS.map((t) => (
        <option key={t} value={t}>
          {t}
        </option>
      ))}
    </select>
  );
}

function Result({ attrs }: { attrs: Attributes | undefined }) {
  const r = attributeResult(attrs);
  return <StatusLine status={resultStatus(r)}>{r}</StatusLine>;
}

function Je4({
  journals,
  tests,
  prio,
  save,
  marks,
  onFinding,
}: {
  journals: JournalHit[];
  tests: WpEntry<JeTestData>[];
  prio: number;
  save: SaveFn;
  marks: MarksFn;
  onFinding: (p: Partial<FindingData>) => void;
}) {
  const [all, setAll] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, JeTestData>>({});
  const saved = Object.fromEntries(tests.map((t) => [t.ref, t]));
  const shown = journals.filter((j) => all || j.criteria_count >= prio || saved[j.journal_no]);

  if (journals.length === 0) {
    return <p className="card text-sm">Belum ada hasil penyaringan. Jalankan uji jurnal dari dashboard.</p>;
  }
  const edit = (no: string, patch: Partial<JeTestData>) =>
    setDrafts((ds) => {
      const base = ds[no] ?? saved[no]?.data ?? { attributes: {} };
      return { ...ds, [no]: { ...base, ...patch } };
    });

  async function commit(no: string) {
    const { snapshot: _snap, ...data } = drafts[no];
    void _snap; // server re-derives the snapshot from the run
    if (await save("je_test", no, data)) {
      setDrafts((ds) => {
        const rest = { ...ds };
        delete rest[no];
        return rest;
      });
    }
  }

  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="muted text-sm">
          Pemilihan berbasis risiko: jurnal dengan ≥{prio} kriteria diuji 100%. Isi atribut A–E dengan ✓ / ✗ / N/A.
        </p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Tampilkan semua jurnal terkena ≥1 kriteria
        </label>
      </div>
      <div className="overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>Jurnal</th>
              {ATTRS.map((a) => (
                <th key={a.key} title={a.label} className="text-center">
                  {a.key}
                </th>
              ))}
              <th>Reversal?</th>
              <th>Dokumen diperiksa / keterangan</th>
              <th>Ref. KK</th>
              <th>Temuan</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((j) => {
              const s = saved[j.journal_no];
              const cur = drafts[j.journal_no] ?? s?.data ?? { attributes: {} };
              const dirty = j.journal_no in drafts;
              const res = attributeResult(cur.attributes);
              return (
                <tr
                  key={j.journal_no}
                  id={`je_test:${j.journal_no}`}
                  className={dirty ? "bg-amber-50 dark:bg-amber-950/30" : ""}
                >
                  <td className="min-w-48">
                    <div className="font-mono text-xs font-semibold">{j.journal_no}</div>
                    <div className="muted text-xs">
                      {formatDay(j.posting_date)} · {formatRp(j.debit_total)}
                    </div>
                    <div className="muted text-xs">
                      Dr {j.debit_accounts.join(", ")} / Cr {j.credit_accounts.join(", ")} · {j.criteria.join(", ")}
                    </div>
                    {s && <div className="muted text-[11px]">disimpan {s.author}, {formatDate(s.created_at)}</div>}
                    {s && <div className="mt-1">{marks(`je_test:${j.journal_no}`)}</div>}
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      <Result attrs={cur.attributes} />
                      <button className="btn px-2 py-0.5 text-xs" disabled={!dirty} onClick={() => commit(j.journal_no)}>
                        Simpan
                      </button>
                      {res === "Pengecualian" && !cur.finding_ref && (
                        <button
                          className="btn-outline px-2 py-0.5 text-xs"
                          onClick={() =>
                            onFinding({
                              journal_ref: j.journal_no,
                              source: "JE-4",
                              description: `Pengecualian atribut ${ATTRS.filter((a) => cur.attributes[a.key] === "✗")
                                .map((a) => a.key)
                                .join(", ")} pada jurnal ${j.journal_no}: `,
                            })
                          }
                        >
                          Buat temuan
                        </button>
                      )}
                    </div>
                  </td>
                  {ATTRS.map((a) => (
                    <td key={a.key} className="text-center">
                      <TickSelect
                        value={cur.attributes[a.key]}
                        onChange={(v) => edit(j.journal_no, { attributes: { ...cur.attributes, [a.key]: v } })}
                      />
                    </td>
                  ))}
                  <td>
                    <select
                      className="input"
                      value={cur.reversal ?? ""}
                      onChange={(e) => edit(j.journal_no, { reversal: (e.target.value || null) as JeTestData["reversal"] })}
                    >
                      <option value="" />
                      <option>Ya</option>
                      <option>Tidak</option>
                    </select>
                  </td>
                  <td>
                    <textarea
                      className="input min-h-14 w-60"
                      value={cur.documents ?? ""}
                      onChange={(e) => edit(j.journal_no, { documents: e.target.value })}
                    />
                  </td>
                  <td>
                    <input className="input w-20" value={cur.wp_ref ?? ""} onChange={(e) => edit(j.journal_no, { wp_ref: e.target.value })} />
                  </td>
                  <td>
                    <input className="input w-12" value={cur.finding_ref ?? ""} onChange={(e) => edit(j.journal_no, { finding_ref: e.target.value })} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const EMPTY_TOPSIDE: TopsideData = { type: "Top-side", attributes: {} };

function Je5({
  memo,
  entries,
  save,
  marks,
}: {
  memo: MemoData;
  entries: WpEntry<TopsideData>[];
  save: SaveFn;
  marks: MarksFn;
}) {
  const [recon, setRecon] = useState({
    tb: memo.profit_per_tb?.toString() ?? "",
    adj: memo.topside_net?.toString() ?? "",
    fs: memo.profit_per_fs?.toString() ?? "",
  });
  const [ref, setRef] = useState("");
  const [form, setForm] = useState<TopsideData>(EMPTY_TOPSIDE);
  const editing = entries.some((e) => e.ref === ref);
  const diff = (parseAmount(recon.tb) ?? 0) + (parseAmount(recon.adj) ?? 0) - (parseAmount(recon.fs) ?? 0);
  const set = (patch: Partial<TopsideData>) => setForm((f) => ({ ...f, ...patch }));

  async function saveRecon() {
    await save("memo", "je0", {
      ...memo,
      profit_per_tb: parseAmount(recon.tb),
      topside_net: parseAmount(recon.adj),
      profit_per_fs: parseAmount(recon.fs),
    });
  }
  async function saveTopside() {
    if (await save("topside", ref.trim(), form)) {
      setRef("");
      setForm(EMPTY_TOPSIDE);
    }
  }

  return (
    <div className="space-y-4">
      <section className="card space-y-3">
        <h2 className="h2">Rekonsiliasi TB sistem → laporan keuangan</h2>
        <div className="grid gap-3 md:grid-cols-4">
          {(
            [
              ["tb", "Laba sebelum pajak per TB sistem"],
              ["adj", "Penyesuaian top-side / konsolidasi (net)"],
              ["fs", "Laba sebelum pajak per laporan keuangan"],
            ] as const
          ).map(([k, label]) => (
            <label key={k} className="block space-y-1">
              <span className="text-xs font-medium">{label} (Rp)</span>
              <input className="input block w-full" value={recon[k]} onChange={(e) => setRecon((r) => ({ ...r, [k]: e.target.value }))} />
            </label>
          ))}
          <div className="space-y-1">
            <span className="text-xs font-medium">Selisih (harus nol)</span>
            <StatusLine status={diff === 0 ? "good" : "critical"}>{formatRp(diff)}</StatusLine>
          </div>
        </div>
        <button className="btn" onClick={saveRecon}>
          Simpan rekonsiliasi
        </button>
      </section>

      <section className="card space-y-3">
        <h2 className="h2">Jurnal di luar GL sistem</h2>
        {entries.length > 0 && (
          <div className="overflow-x-auto">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Ref</th>
                  <th>Jenis</th>
                  <th>Uraian</th>
                  <th>Dr / Cr</th>
                  <th className="text-right">Nilai</th>
                  <th>Atribut</th>
                  <th>Hasil</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.ref} id={`topside:${e.ref}`}>
                    <td className="text-xs">
                      <div className="font-mono font-semibold">{e.ref}</div>
                      {marks(`topside:${e.ref}`)}
                    </td>
                    <td className="text-xs">{e.data.type}</td>
                    <td className="text-xs">{e.data.description}</td>
                    <td className="text-xs">
                      {e.data.debit_account} / {e.data.credit_account}
                    </td>
                    <td className="text-right tabular-nums">{formatRp(e.data.amount)}</td>
                    <td className="font-mono text-xs">{ATTRS.map((a) => e.data.attributes[a.key] ?? "·").join(" ")}</td>
                    <td className="whitespace-nowrap">
                      <Result attrs={e.data.attributes} />
                    </td>
                    <td className="whitespace-nowrap">
                      <button className="btn-outline text-xs" onClick={() => (setRef(e.ref), setForm(e.data))}>
                        Ubah
                      </button>{" "}
                      <button className="btn-outline text-xs" onClick={() => save("topside", e.ref, { ...e.data, deleted: true })}>
                        Hapus
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="grid gap-3 rounded-md border border-dashed border-black/20 p-3 md:grid-cols-4 dark:border-white/25">
          <h3 className="font-semibold md:col-span-4">{editing ? `Ubah ${ref}` : "Tambah jurnal top-side / konsolidasi"}</h3>
          <label className="block space-y-1">
            <span className="text-xs font-medium">No jurnal / ref</span>
            <input className="input block w-full" value={ref} onChange={(e) => setRef(e.target.value)} placeholder="TS-01" />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Jenis</span>
            <select className="input block w-full" value={form.type} onChange={(e) => set({ type: e.target.value })}>
              {TOPSIDE_TYPES.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label className="block space-y-1 md:col-span-2">
            <span className="text-xs font-medium">Uraian</span>
            <input className="input block w-full" value={form.description ?? ""} onChange={(e) => set({ description: e.target.value })} />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Akun debit</span>
            <input className="input block w-full" value={form.debit_account ?? ""} onChange={(e) => set({ debit_account: e.target.value })} />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Akun kredit</span>
            <input className="input block w-full" value={form.credit_account ?? ""} onChange={(e) => set({ credit_account: e.target.value })} />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Nilai (Rp)</span>
            <input
              className="input block w-full"
              value={form.amount?.toString() ?? ""}
              onChange={(e) => set({ amount: parseAmount(e.target.value) })}
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Dibuat / disetujui oleh</span>
            <span className="flex gap-1">
              <input className="input w-1/2" value={form.made_by ?? ""} onChange={(e) => set({ made_by: e.target.value })} />
              <input className="input w-1/2" value={form.approved_by ?? ""} onChange={(e) => set({ approved_by: e.target.value })} />
            </span>
          </label>
          <div className="flex flex-wrap items-end gap-3 md:col-span-4">
            {ATTRS.map((a) => (
              <label key={a.key} className="space-y-1 text-xs">
                <span className="block font-medium">{a.label}</span>
                <TickSelect value={form.attributes[a.key]} onChange={(v) => set({ attributes: { ...form.attributes, [a.key]: v } })} />
              </label>
            ))}
            <Result attrs={form.attributes} />
          </div>
          <label className="block space-y-1 md:col-span-3">
            <span className="text-xs font-medium">Keterangan</span>
            <input className="input block w-full" value={form.notes ?? ""} onChange={(e) => set({ notes: e.target.value })} />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Ref. temuan (JE-6)</span>
            <input className="input block w-full" value={form.finding_ref ?? ""} onChange={(e) => set({ finding_ref: e.target.value })} />
          </label>
          <div className="flex gap-2 md:col-span-4">
            <button className="btn" disabled={!ref.trim()} onClick={saveTopside}>
              {editing ? "Simpan perubahan" : "Tambah"}
            </button>
            {(ref || editing) && (
              <button className="btn-outline" onClick={() => (setRef(""), setForm(EMPTY_TOPSIDE))}>
                Batal
              </button>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

const EMPTY_FINDING: FindingData = { source: "JE-4", description: "", category: "Salah saji", status: "Terbuka" };

function Je6({
  entries,
  tests,
  prefill,
  clearPrefill,
  save,
  marks,
}: {
  entries: WpEntry<FindingData>[];
  tests: WpEntry<JeTestData>[];
  prefill: Partial<FindingData> | null;
  clearPrefill: () => void;
  save: SaveFn;
  marks: MarksFn;
}) {
  const [ref, setRef] = useState<string | null>(null);
  const [form, setForm] = useState<FindingData>(() => ({ ...EMPTY_FINDING, ...prefill }));
  const set = (patch: Partial<FindingData>) => setForm((f) => ({ ...f, ...patch }));

  async function submit() {
    const e = await save("finding", ref, form);
    if (!e) return;
    // link the new finding back to the JE-4 row it came from
    const t = tests.find((x) => x.ref === form.journal_ref);
    if (!ref && form.source === "JE-4" && t && !t.data.finding_ref) {
      const { snapshot: _snap, ...data } = t.data;
      void _snap;
      await save("je_test", t.ref, { ...data, finding_ref: e.ref });
    }
    setRef(null);
    setForm(EMPTY_FINDING);
    clearPrefill();
  }

  return (
    <div className="space-y-4">
      <section className="card">
        <h2 className="h2">Ringkasan temuan & tindak lanjut</h2>
        {entries.length === 0 ? (
          <p className="text-sm">Belum ada temuan.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="tbl">
              <thead>
                <tr>
                  <th>No</th>
                  <th>Ref. jurnal</th>
                  <th>Uraian</th>
                  <th>Kategori</th>
                  <th className="text-right">Salah saji</th>
                  <th>Dikomunikasikan via</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.ref} id={`finding:${e.ref}`}>
                    <td>
                      <div className="font-semibold">#{e.ref}</div>
                      {marks(`finding:${e.ref}`)}
                    </td>
                    <td className="font-mono text-xs">
                      {e.data.journal_ref || "—"} <span className="muted">({e.data.source})</span>
                    </td>
                    <td className="max-w-md text-xs">{e.data.description}</td>
                    <td className="text-xs">
                      {e.data.category === "Indikasi kecurangan" ? (
                        <StatusLine status="critical">{e.data.category}</StatusLine>
                      ) : (
                        e.data.category
                      )}
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums">{formatRp(e.data.misstatement)}</td>
                    <td className="text-xs">{e.data.communicated_via ?? "-"}</td>
                    <td>
                      <StatusLine status={e.data.status === "Selesai" ? "good" : "warning"}>{e.data.status}</StatusLine>
                    </td>
                    <td className="whitespace-nowrap">
                      <button className="btn-outline text-xs" onClick={() => (setRef(e.ref), setForm(e.data))}>
                        Ubah
                      </button>{" "}
                      <button className="btn-outline text-xs" onClick={() => save("finding", e.ref, { ...e.data, deleted: true })}>
                        Hapus
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card grid gap-3 md:grid-cols-4">
        <h3 className="font-semibold md:col-span-4">{ref ? `Ubah temuan #${ref}` : "Catat temuan baru"}</h3>
        <label className="block space-y-1">
          <span className="text-xs font-medium">Ref. jurnal</span>
          <input className="input block w-full" value={form.journal_ref ?? ""} onChange={(e) => set({ journal_ref: e.target.value })} />
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium">Indeks sumber</span>
          <select className="input block w-full" value={form.source} onChange={(e) => set({ source: e.target.value as FindingData["source"] })}>
            <option>JE-4</option>
            <option>JE-5</option>
            <option>Lainnya</option>
          </select>
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium">Kategori</span>
          <select className="input block w-full" value={form.category} onChange={(e) => set({ category: e.target.value })}>
            {CATEGORIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium">Nilai salah saji (Rp)</span>
          <input
            className="input block w-full"
            value={form.misstatement?.toString() ?? ""}
            onChange={(e) => set({ misstatement: parseAmount(e.target.value) })}
          />
        </label>
        <label className="block space-y-1 md:col-span-4">
          <span className="text-xs font-medium">Uraian temuan</span>
          <textarea className="input block min-h-16 w-full" value={form.description} onChange={(e) => set({ description: e.target.value })} />
        </label>
        <label className="block space-y-1 md:col-span-2">
          <span className="text-xs font-medium">Asersi terdampak</span>
          <input className="input block w-full" value={form.assertions ?? ""} onChange={(e) => set({ assertions: e.target.value })} />
        </label>
        <label className="block space-y-1 md:col-span-2">
          <span className="text-xs font-medium">Dikomunikasikan via</span>
          <select
            className="input block w-full"
            value={form.communicated_via ?? ""}
            onChange={(e) => set({ communicated_via: e.target.value || null })}
          >
            <option value="" />
            {CHANNELS.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="block space-y-1 md:col-span-2">
          <span className="text-xs font-medium">Tindak lanjut</span>
          <textarea className="input block min-h-14 w-full" value={form.follow_up ?? ""} onChange={(e) => set({ follow_up: e.target.value })} />
        </label>
        <label className="block space-y-1 md:col-span-2">
          <span className="text-xs font-medium">Tanggapan manajemen</span>
          <textarea
            className="input block min-h-14 w-full"
            value={form.management_response ?? ""}
            onChange={(e) => set({ management_response: e.target.value })}
          />
        </label>
        <label className="block space-y-1">
          <span className="text-xs font-medium">Status</span>
          <select className="input block w-full" value={form.status} onChange={(e) => set({ status: e.target.value as FindingData["status"] })}>
            <option>Terbuka</option>
            <option>Selesai</option>
          </select>
        </label>
        <div className="flex items-end gap-2 md:col-span-3">
          <button className="btn" disabled={!form.description.trim()} onClick={submit}>
            {ref ? "Simpan perubahan" : "Catat temuan"}
          </button>
          {(ref || prefill) && (
            <button className="btn-outline" onClick={() => (setRef(null), setForm(EMPTY_FINDING), clearPrefill())}>
              Batal
            </button>
          )}
        </div>
      </section>
    </div>
  );
}

const SOURCE_FIELDS: { key: "system" | "extraction" | "analytics_tool" | "approach"; label: string; hint: string }[] = [
  { key: "system", label: "Sistem / aplikasi", hint: "SAP Business One" },
  { key: "extraction", label: "Tanggal ekstraksi & diekstrak oleh", hint: "20/01/2027 — Supervisor IT (disaksikan auditor)" },
  { key: "analytics_tool", label: "Alat analitik", hint: "audit-analytics; Excel untuk dokumentasi" },
  { key: "approach", label: "Pendekatan", hint: "1) Kelengkapan populasi (JE-2); 2) penyaringan K1–K11 (JE-3); 3) uji atribut (JE-4/5)" },
];

function Je1({ aspects, entries, save }: { aspects: Record<string, string>; entries: WpEntry<Je1Data>[]; save: SaveFn }) {
  const done = entries.filter((e) => e.data.description.trim() && e.data.weakness).length;
  return (
    <section className="card space-y-3">
      <p className="muted text-sm">
        Dokumentasikan dari inquiry dan walkthrough; dasar penentuan karakteristik &quot;jurnal tidak biasa&quot; (JE-3).{" "}
        {done}/{Object.keys(aspects).length} aspek terdokumentasi.
      </p>
      {Object.entries(aspects).map(([ref, label]) => (
        <Je1Row key={ref} no={ref} label={label} entry={entries.find((e) => e.ref === ref)} save={save} />
      ))}
    </section>
  );
}

function Je1Row({ no, label, entry, save }: { no: string; label: string; entry?: WpEntry<Je1Data>; save: SaveFn }) {
  const blank: Je1Data = { description: "", evidence: null, interviewee: "", weakness: null, wp_ref: "" };
  const [f, setF] = useState<Je1Data>({ ...blank, ...entry?.data });
  const [ok, setOk] = useState(false);
  return (
    <div className="space-y-2 border-t border-black/10 pt-3 dark:border-white/15">
      <p className="text-sm font-medium">
        {no}. {label}
      </p>
      <textarea
        className="input block min-h-16 w-full"
        value={f.description}
        onChange={(e) => setF({ ...f, description: e.target.value })}
        placeholder="Uraian hasil pemahaman"
      />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select className="input" value={f.evidence ?? ""} onChange={(e) => setF({ ...f, evidence: (e.target.value || null) as Je1Data["evidence"] })}>
          <option value="">Sumber bukti…</option>
          {JE1_EVIDENCE.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <input className="input min-w-64 flex-1" value={f.interviewee} onChange={(e) => setF({ ...f, interviewee: e.target.value })} placeholder="Pihak diwawancarai (nama / jabatan / tgl)" />
        <select className="input" value={f.weakness ?? ""} onChange={(e) => setF({ ...f, weakness: (e.target.value || null) as Je1Data["weakness"] })}>
          <option value="">Ada kelemahan?</option>
          <option>Ya</option>
          <option>Tidak</option>
        </select>
        <input className="input w-28" value={f.wp_ref} onChange={(e) => setF({ ...f, wp_ref: e.target.value })} placeholder="Ref. KK" />
        <button className="btn" onClick={async () => setOk(!!(await save("je1", no, f)))}>
          Simpan
        </button>
        {ok && <span>Tersimpan.</span>}
      </div>
    </div>
  );
}

function Je0({ memo, save }: { memo: MemoData; save: SaveFn }) {
  const [f, setF] = useState({
    risk_ref: memo.risk_ref ?? "",
    scope: memo.scope ?? "",
    conclusion: memo.conclusion ?? "",
    system: memo.system ?? "",
    extraction: memo.extraction ?? "",
    analytics_tool: memo.analytics_tool ?? "",
    approach: memo.approach ?? "",
  });
  const [ok, setOk] = useState(false);
  return (
    <section className="card space-y-3">
      <label className="block space-y-1">
        <span className="text-sm font-medium">Indeks KK penilaian risiko terkait</span>
        <input className="input block w-full" value={f.risk_ref} onChange={(e) => setF({ ...f, risk_ref: e.target.value })} placeholder="B-3 Risk Assessment Summary" />
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Cakupan</span>
        <textarea className="input block min-h-16 w-full" value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })} />
      </label>
      <h3 className="text-sm font-semibold">Sumber data & pendekatan</h3>
      {SOURCE_FIELDS.map((x) => (
        <label key={x.key} className="block space-y-1">
          <span className="text-sm font-medium">{x.label}</span>
          <input className="input block w-full" value={f[x.key]} onChange={(e) => setF({ ...f, [x.key]: e.target.value })} placeholder={x.hint} />
        </label>
      ))}
      <label className="block space-y-1">
        <span className="text-sm font-medium">Kesimpulan auditor</span>
        <textarea className="input block min-h-28 w-full" value={f.conclusion} onChange={(e) => setF({ ...f, conclusion: e.target.value })} />
      </label>
      <div className="flex items-center gap-3">
        <button
          className="btn"
          onClick={async () => setOk(!!(await save("memo", "je0", { ...memo, ...f })))}
        >
          Simpan memo
        </button>
        {ok && <span className="text-sm">Tersimpan.</span>}
      </div>
    </section>
  );
}

function Signoff({ wp, save, me }: { wp: Workpaper; save: SaveFn; me: Me | null }) {
  const byRole = Object.fromEntries(wp.entries.signoff.map((e) => [e.ref, e]));
  return (
    <section className="card space-y-3">
      <p className="muted text-sm">
        Paraf mengikat kondisi kertas kerja saat ini (hash <span className="mono">{wp.state_hash.slice(0, 12)}</span>, termasuk run
        uji jurnal terakhir). Jika ada isian yang berubah setelahnya, paraf ditandai kedaluwarsa dan perlu diulang.
      </p>
      <p className="muted text-sm">
        Urutan: disusun → direviu → disetujui; tiap tingkat butuh paraf tingkat sebelumnya yang masih berlaku. Satu orang
        hanya satu kolom. Nama dan tanggal diisi otomatis dari akun yang login.
      </p>
      <table className="tbl">
        <thead>
          <tr>
            <th>Peran</th>
            <th>Tingkat</th>
            <th>Nama / paraf</th>
            <th>Tanggal</th>
            <th>Status</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {SIGNOFF_ROLES.map((r) => {
            const e = byRole[r.key];
            const allowed = roleCanSign(me?.role, r.minRole);
            return (
              <tr key={r.key}>
                <td className="font-medium">{r.label}</td>
                <td>{r.level}</td>
                <td>{e?.data.name ?? <span className="muted">-</span>}</td>
                <td>{e ? formatDay(e.data.date) : "-"}</td>
                <td>
                  {e ? (
                    e.stale ? (
                      <StatusLine status="warning">Kedaluwarsa — ada perubahan sesudah paraf</StatusLine>
                    ) : (
                      <StatusLine status="good">Berlaku</StatusLine>
                    )
                  ) : (
                    <StatusLine status="none">Belum diparaf</StatusLine>
                  )}
                </td>
                <td className="whitespace-nowrap">
                  <button
                    className="btn"
                    disabled={!allowed}
                    title={allowed ? undefined : `Butuh peran minimal ${ROLE_LABEL[r.minRole]}`}
                    onClick={() => save("signoff", r.key, {})}
                  >
                    {e && !e.stale && e.data.user_id === me?.id ? "Paraf ulang" : "Paraf"}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function Notes({
  target,
  notes,
  save,
  me,
}: {
  target: NoteTarget;
  notes: WpEntry<ReviewNoteData>[];
  save: SaveFn;
  me: Me | null;
}) {
  const [text, setText] = useState("");
  async function add() {
    if (await save("review_note", null, { target_ref: target, text: text.trim(), status: "open" })) setText("");
  }
  return (
    <section className="card space-y-3">
      <h2 className="h2 mb-0">Catatan reviu tab ini</h2>
      {notes.length === 0 && <p className="muted text-sm">Belum ada catatan.</p>}
      {notes.map((n) => (
        <Note key={n.ref} note={n} save={save} me={me} />
      ))}
      <div className="flex flex-wrap items-end gap-2">
        <textarea
          className="input min-h-16 flex-1"
          placeholder="Catatan baru untuk penyusun…"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button className="btn" disabled={!me || !text.trim()} onClick={add}>
          Tambah catatan
        </button>
      </div>
    </section>
  );
}

function Note({ note, save, me }: { note: WpEntry<ReviewNoteData>; save: SaveFn; me: Me | null }) {
  const [text, setText] = useState("");
  const st = note.data.status;
  const reviewer = canCloseNote(note.data.opened_by, me);
  async function post(status: ReviewNoteData["status"], fallback: string) {
    const data = { target_ref: note.data.target_ref, text: text.trim() || fallback, status };
    if (await save("review_note", note.ref, data)) setText("");
  }
  return (
    <div className="space-y-2 rounded border border-black/10 p-3 dark:border-white/15">
      <StatusLine status={st === "closed" ? "good" : st === "answered" ? "warning" : "critical"}>
        RN-{note.ref} · {NOTE_STATUS[st]}
      </StatusLine>
      <ol className="space-y-1 text-sm">
        {(note.thread ?? [note]).map((v) => (
          <li key={v.id}>
            <span className="font-medium">{v.author}</span>{" "}
            <span className="muted">
              {formatDate(v.created_at)} · {NOTE_STATUS[v.data.status]}
            </span>
            <div className="whitespace-pre-wrap">{v.data.text}</div>
          </li>
        ))}
      </ol>
      {me && (st !== "closed" || reviewer) && (
        <div className="flex flex-wrap items-end gap-2">
          <input className="input flex-1" placeholder="Tanggapan…" value={text} onChange={(e) => setText(e.target.value)} />
          {st !== "closed" && (
            <button className="btn" disabled={!text.trim()} onClick={() => post("answered", "")}>
              Jawab
            </button>
          )}
          {st === "answered" && reviewer && (
            <button className="btn" disabled={!text.trim()} onClick={() => post("open", "")}>
              Kembalikan
            </button>
          )}
          {st !== "closed" && reviewer && (
            <button className="btn" onClick={() => post("closed", "Ditutup")}>
              Tutup
            </button>
          )}
          {st === "closed" && reviewer && (
            <button className="btn" onClick={() => post("open", "Dibuka ulang")}>
              Buka ulang
            </button>
          )}
        </div>
      )}
    </div>
  );
}
