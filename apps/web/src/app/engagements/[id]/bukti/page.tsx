"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";

type Kind = "je_test" | "topside" | "finding" | "fs_line";
type Evidence = {
  id: string;
  target_kind: Kind;
  target_ref: string;
  filename: string;
  file_sha256: string;
  file_size: number;
  description: string;
  uploaded_by: string;
  created_at: string;
};
type Target = { ref: string; label: string };
type EvidenceList = { items: Evidence[]; targets: Record<Kind, Target[]> };

const KIND_LABEL: Record<Kind, string> = {
  je_test: "JE-4 Uji jurnal",
  topside: "JE-5 Topside",
  finding: "JE-6 Temuan",
  fs_line: "Baris LK (lead schedule)",
};
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.xlsx,.xls,.csv";

export default function EvidencePage() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<EvidenceList | null>(null);
  const [kind, setKind] = useState<Kind>("finding");
  const [ref, setRef] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<EvidenceList>(`/engagements/${id}/evidence`).then(setData).catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(load, [load]);

  const targets = data?.targets[kind] ?? [];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !ref) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    const form = new FormData();
    form.append("file", file);
    form.append("target_kind", kind);
    form.append("target_ref", ref);
    form.append("description", description);
    try {
      const ev = await api<Evidence & { deduplicated: boolean }>(`/engagements/${id}/evidence`, {
        method: "POST",
        body: form,
      });
      setNotice(ev.deduplicated ? "File yang sama sudah terlampir pada ref ini." : `Terlampir: ${ev.filename}`);
      setFile(null);
      setDescription("");
      (e.target as HTMLFormElement).reset();
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Bukti audit</h1>
        <p className="muted text-sm">
          Lampirkan PDF, gambar, atau Excel sebagai bukti pada jurnal JE-4/JE-5, temuan JE-6, atau baris LK. File disimpan
          write-once dengan SHA-256, tidak diolah sebagai dataset, dan diverifikasi ulang setiap kali dibuka. Daftar bukti
          ikut tercantum di KKP (sheet &quot;Bukti&quot;).
        </p>
      </div>
      <ErrorBox message={error} />
      <form className="card flex flex-col gap-3" onSubmit={submit}>
        <h2 className="h2 mb-0">Lampirkan bukti</h2>
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col gap-1 text-sm">
            Kertas kerja
            <select
              className="input"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value as Kind);
                setRef("");
              }}
            >
              {(Object.keys(KIND_LABEL) as Kind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Ref
            <select className="input min-w-64" value={ref} onChange={(e) => setRef(e.target.value)}>
              <option value="">{targets.length ? "— pilih —" : "— belum ada entri —"}</option>
              {targets.map((t) => (
                <option key={t.ref} value={t.ref}>
                  {t.label ? `${t.ref} — ${t.label}` : t.ref}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-1 flex-col gap-1 text-sm">
            Keterangan
            <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>
        <input type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <div className="flex items-center gap-3">
          <button className="btn" disabled={busy || !file || !ref}>
            {busy ? "Mengunggah…" : "Lampirkan"}
          </button>
          {notice && <span className="muted text-sm">{notice}</span>}
        </div>
      </form>
      <section className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>Kertas</th>
              <th>Ref</th>
              <th>File</th>
              <th>Keterangan</th>
              <th>SHA-256</th>
              <th>Diunggah</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.length === 0 && (
              <tr>
                <td colSpan={6} className="muted">
                  Belum ada bukti terlampir.
                </td>
              </tr>
            )}
            {data?.items.map((ev) => (
              <tr key={ev.id}>
                <td>{KIND_LABEL[ev.target_kind]}</td>
                <td>{ev.target_ref}</td>
                <td>
                  <a
                    className="hover:underline"
                    href={`/api/engagements/${id}/evidence/${ev.id}/file`}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {ev.filename}
                  </a>{" "}
                  <span className="muted text-xs">({Math.ceil(ev.file_size / 1024)} KB)</span>
                </td>
                <td>{ev.description}</td>
                <td className="font-mono text-xs" title={ev.file_sha256}>
                  {ev.file_sha256.slice(0, 16)}…
                </td>
                <td>
                  {ev.uploaded_by}
                  <div className="muted text-xs">{formatDate(ev.created_at)}</div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
