"use client";

// Risk register (C3): risks per FS line x assertion, each linked to the audit tests, runs and KKP
// refs that answered it. Every save is a new logged working-paper version; risks without a
// response are flagged here and on the engagement dashboard.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, StatusLine } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { EMPTY_RISK, parseRefKey, refKey, resultText } from "@/lib/risks";
import type { RiskInput, RiskLevel, RiskRegister, RiskRow } from "@/lib/types";

const LEVEL_LABEL: Record<RiskLevel, string> = { low: "Rendah", medium: "Sedang", high: "Tinggi" };

function toInput(r: RiskRow): RiskInput {
  return {
    fs_line: r.fs_line,
    assertion: r.assertion,
    description: r.description,
    inherent: r.inherent,
    control: r.control,
    significant: r.significant,
    fraud: r.fraud,
    response_refs: r.response_refs,
  };
}

function RiskForm({ reg, editing, onSave, onCancel }: {
  reg: RiskRegister;
  editing: RiskRow | null;
  onSave: (ref: string | null, data: RiskInput) => Promise<boolean>;
  onCancel: () => void;
}) {
  const [f, setF] = useState<RiskInput>(editing ? toInput(editing) : EMPTY_RISK);
  const [pick, setPick] = useState("");
  const [saving, setSaving] = useState(false);
  const o = reg.options;
  const label = (key: string) => {
    const r = parseRefKey(key);
    if (r.kind === "kkp") return `${r.ref} ${o.kkp_refs.find((k) => k.code === r.ref)?.label ?? ""}`;
    if (r.kind === "run") return `Run ${r.ref.slice(0, 8)}`;
    return `Uji ${r.ref}`;
  };
  const chosen = new Set(f.response_refs.map(refKey));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (await onSave(editing?.ref ?? null, f)) setF(EMPTY_RISK);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="card grid gap-3 sm:grid-cols-2" onSubmit={submit}>
      <h2 className="h2 sm:col-span-2">{editing ? `Ubah risiko ${editing.ref}` : "Tambah risiko"}</h2>
      <label className="text-sm">
        Baris LK
        <select className="input block w-full" value={f.fs_line}
          onChange={(e) => setF({ ...f, fs_line: e.target.value, assertion: e.target.value ? f.assertion : "" })}>
          <option value="">Tingkat laporan keuangan</option>
          {o.fs_lines.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </label>
      <label className="text-sm">
        Asersi
        <select className="input block w-full" value={f.assertion} required={!!f.fs_line}
          disabled={!f.fs_line} onChange={(e) => setF({ ...f, assertion: e.target.value })}>
          <option value="">{f.fs_line ? "— pilih —" : "—"}</option>
          {o.assertions.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </label>
      <label className="text-sm sm:col-span-2">
        Uraian risiko
        <textarea className="input block w-full" rows={2} required value={f.description}
          onChange={(e) => setF({ ...f, description: e.target.value })} />
      </label>
      <label className="text-sm">
        Risiko inheren
        <select className="input block w-full" value={f.inherent}
          onChange={(e) => setF({ ...f, inherent: e.target.value as RiskLevel })}>
          {o.levels.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </label>
      <label className="text-sm">
        Risiko pengendalian
        <select className="input block w-full" value={f.control}
          onChange={(e) => setF({ ...f, control: e.target.value as RiskLevel })}>
          {o.levels.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </label>
      <div className="flex gap-6 text-sm sm:col-span-2">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={f.significant} disabled={f.fraud}
            onChange={(e) => setF({ ...f, significant: e.target.checked })} />
          Risiko signifikan
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={f.fraud}
            onChange={(e) => setF({ ...f, fraud: e.target.checked, significant: e.target.checked || f.significant })} />
          Risiko kecurangan (selalu signifikan, SA 240)
        </label>
      </div>
      <div className="space-y-2 text-sm sm:col-span-2">
        <div>Respons (prosedur yang menjawab risiko)</div>
        <div className="flex flex-wrap gap-2">
          {f.response_refs.map((r) => (
            <span key={refKey(r)} className="inline-flex items-center gap-1 rounded bg-blue-100 px-2 py-0.5 dark:bg-blue-900">
              {label(refKey(r))}
              <button type="button" aria-label="hapus" className="font-bold"
                onClick={() => setF({ ...f, response_refs: f.response_refs.filter((x) => refKey(x) !== refKey(r)) })}>
                ×
              </button>
            </span>
          ))}
          {f.response_refs.length === 0 && <span className="muted">Belum ada respons.</span>}
        </div>
        <div className="flex gap-2">
          <select className="input" value={pick} onChange={(e) => setPick(e.target.value)}>
            <option value="">— pilih respons —</option>
            <optgroup label="Uji audit (hasil = run selesai terakhir)">
              {o.tests.filter((t) => !chosen.has(`test:${t}`)).map((t) => (
                <option key={t} value={`test:${t}`}>{t}</option>
              ))}
            </optgroup>
            <optgroup label="Run perikatan ini">
              {o.runs.filter((r) => !chosen.has(`run:${r.id}`)).map((r) => (
                <option key={r.id} value={`run:${r.id}`}>
                  {r.id.slice(0, 8)} · {r.status} · {r.test_codes.join(", ")}
                </option>
              ))}
            </optgroup>
            <optgroup label="Ref KKP">
              {o.kkp_refs.filter((k) => !chosen.has(`kkp:${k.code}`)).map((k) => (
                <option key={k.code} value={`kkp:${k.code}`}>{k.code} {k.label}</option>
              ))}
            </optgroup>
          </select>
          <button className="btn" type="button" disabled={!pick}
            onClick={() => { setF({ ...f, response_refs: [...f.response_refs, parseRefKey(pick)] }); setPick(""); }}>
            Tambah
          </button>
        </div>
      </div>
      <div className="flex gap-2 sm:col-span-2">
        <button className="btn" type="submit" disabled={saving}>{saving ? "…" : "Simpan"}</button>
        {editing && <button className="btn" type="button" onClick={onCancel}>Batal</button>}
      </div>
    </form>
  );
}

export default function RiskRegisterPage() {
  const { id } = useParams<{ id: string }>();
  const [reg, setReg] = useState<RiskRegister | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<RiskRow | null>(null);

  useEffect(() => {
    api<RiskRegister>(`/engagements/${id}/risks`)
      .then(setReg)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  if (!reg) return error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>;

  async function save(ref: string | null, data: RiskInput & { deleted?: boolean }) {
    try {
      setReg(await postJson<RiskRegister>(`/engagements/${id}/risks`, { ...data, ref }));
      setEditing(null);
      setError(null);
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Register risiko → respons</h1>
        <p className="muted text-sm">
          Risiko salah saji material per baris LK dan asersi (SA 315), dengan prosedur yang
          menjawabnya (SA 330). Setiap perubahan tercatat sebagai versi kertas kerja dan di jejak
          audit.
        </p>
      </div>

      <ErrorBox message={error} />
      <div className="flex flex-wrap items-center gap-4">
        {reg.unanswered.length > 0 ? (
          <StatusLine status="warning">
            {reg.unanswered.length} risiko belum punya respons: {reg.unanswered.join(", ")}
          </StatusLine>
        ) : (
          <StatusLine status="good">
            {reg.total} risiko ({reg.significant} signifikan, {reg.fraud} kecurangan), semua punya respons.
          </StatusLine>
        )}
        <a className="btn" href={`/api/engagements/${id}/risks.xlsx`}>Unduh KKP register risiko</a>
      </div>

      <section className="card overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>Ref</th>
              <th>Baris LK / asersi</th>
              <th>Uraian</th>
              <th>Inheren</th>
              <th>Pengendalian</th>
              <th>Sifat</th>
              <th>Respons → hasil</th>
              <th>Terakhir</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {reg.rows.map((r) => (
              <tr key={r.ref} className={r.answered ? "" : "bg-amber-50 dark:bg-amber-950"}>
                <td className="whitespace-nowrap font-mono text-xs">{r.ref}</td>
                <td>
                  {r.fs_line_label}
                  {r.assertion_label && <div className="muted text-xs">{r.assertion_label}</div>}
                </td>
                <td>{r.description}</td>
                <td>{LEVEL_LABEL[r.inherent]}</td>
                <td>{LEVEL_LABEL[r.control]}</td>
                <td className="text-xs">
                  {r.significant && <div>Signifikan</div>}
                  {r.fraud && <div className="text-red-600">Kecurangan</div>}
                </td>
                <td className="text-xs">
                  {r.responses.length === 0 && <b className="text-red-600">Tanpa respons</b>}
                  {r.responses.map((x) => (
                    <div key={refKey(x)}>
                      <span className="font-mono">{x.kind === "run" ? `run ${x.ref.slice(0, 8)}` : x.ref}</span>
                      {" → "}
                      {x.kind === "run" || (x.kind === "test" && x.result) ? (
                        <Link className="underline" href={`/runs/${x.result?.run_id ?? x.ref}`}>
                          {resultText(x)}
                        </Link>
                      ) : (
                        resultText(x)
                      )}
                    </div>
                  ))}
                </td>
                <td className="muted whitespace-nowrap text-xs">
                  {r.author} · {formatDate(r.created_at)}
                </td>
                <td className="whitespace-nowrap">
                  <button className="btn" type="button" onClick={() => setEditing(r)}>Ubah</button>{" "}
                  <button className="btn" type="button"
                    onClick={() => confirm(`Hapus risiko ${r.ref}? (tercatat di jejak audit)`)
                      && save(r.ref, { ...toInput(r), deleted: true })}>
                    Hapus
                  </button>
                </td>
              </tr>
            ))}
            {reg.rows.length === 0 && (
              <tr><td colSpan={9} className="muted text-sm">Belum ada risiko.</td></tr>
            )}
          </tbody>
        </table>
      </section>

      <RiskForm key={editing?.entry_id ?? "new"} reg={reg} editing={editing}
        onSave={save} onCancel={() => setEditing(null)} />
    </div>
  );
}
