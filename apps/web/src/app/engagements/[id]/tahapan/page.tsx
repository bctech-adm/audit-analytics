"use client";

// Engagement stages & stage checklists (C1). Each item state is a logged working-paper entry;
// moving to "Pelaporan" with open required items is refused unless an override reason is given.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox, StatusLine } from "@/components/ui";
import { ApiError, api, errorText, putJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Checklist, ChecklistItem, ChecklistStatus, Stage } from "@/lib/types";

const STATUS_LABELS: Record<ChecklistStatus, string> = {
  open: "Belum",
  done: "Selesai",
  na: "N/A",
};

function ItemRow({ item, onSave }: {
  item: ChecklistItem;
  onSave: (status: ChecklistStatus, note: string) => Promise<void>;
}) {
  const [status, setStatus] = useState(item.status);
  const [note, setNote] = useState(item.note);
  const [saving, setSaving] = useState(false);
  const dirty = status !== item.status || note !== item.note;

  async function save() {
    setSaving(true);
    try {
      await onSave(status, note);
    } finally {
      setSaving(false);
    }
  }

  return (
    <tr>
      <td className="whitespace-nowrap font-mono text-xs">{item.code}</td>
      <td>
        {item.text}
        {item.required && <span className="text-red-600"> *</span>}
        <div className="muted text-xs">{item.sa}</div>
      </td>
      <td>
        <select className="input" value={status}
          onChange={(e) => setStatus(e.target.value as ChecklistStatus)}>
          {Object.entries(STATUS_LABELS).map(([k, v]) => (
            <option key={k} value={k}>{v}</option>
          ))}
        </select>
      </td>
      <td>
        <input className="input w-full" value={note} placeholder={status === "na" ? "Alasan N/A (wajib)" : ""}
          onChange={(e) => setNote(e.target.value)} />
      </td>
      <td className="muted whitespace-nowrap text-xs">
        {item.entry ? `${item.entry.author} · ${formatDate(item.entry.created_at)}` : "-"}
      </td>
      <td>
        <button className="btn" type="button" disabled={!dirty || saving} onClick={save}>
          {saving ? "…" : "Simpan"}
        </button>
      </td>
    </tr>
  );
}

export default function StagesPage() {
  const { id } = useParams<{ id: string }>();
  const [c, setC] = useState<Checklist | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState<Stage | "">("");
  const [reason, setReason] = useState("");
  const [needsReason, setNeedsReason] = useState(false);

  useEffect(() => {
    api<Checklist>(`/engagements/${id}/checklist`)
      .then(setC)
      .catch((e) => setError(errorText(e)));
  }, [id]);

  if (!c) return error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>;

  async function saveItem(code: string, status: ChecklistStatus, note: string) {
    try {
      setC(await putJson<Checklist>(`/engagements/${id}/checklist/${code}`, { status, note }));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function move(e: React.FormEvent) {
    e.preventDefault();
    if (!target) return;
    try {
      setC(await putJson<Checklist>(`/engagements/${id}/stage`, {
        stage: target,
        override_reason: reason,
      }));
      setTarget("");
      setReason("");
      setNeedsReason(false);
      setError(null);
    } catch (err) {
      setNeedsReason(err instanceof ApiError && err.status === 409);
      setError(errorText(err));
    }
  }

  const label = Object.fromEntries(c.stages.map((s) => [s.code, s.label]));
  const current = c.stages.findIndex((s) => s.code === c.stage);
  const choices = c.stages.filter((s) => s.code !== c.stage && s.code !== "archived");

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Tahapan &amp; checklist perikatan</h1>
        <p className="muted text-sm">
          Checklist tetap berbasis SA (versi {c.version}). Setiap perubahan tercatat di kertas
          kerja dan jejak audit. Butir bertanda * wajib selesai (atau N/A dengan alasan) sebelum
          masuk tahap {label[c.gated_stage]}.
        </p>
      </div>

      <ol className="flex flex-wrap gap-2 text-sm">
        {c.stages.map((s, i) => (
          <li key={s.code}
            className={`rounded px-3 py-1 ${i === current ? "bg-blue-600 text-white" : i < current ? "bg-blue-100" : "bg-gray-100"}`}>
            {i + 1}. {s.label}
          </li>
        ))}
      </ol>

      <ErrorBox message={error} />
      {c.open_required.length > 0 ? (
        <StatusLine status="warning">
          {c.open_required.length} butir wajib sebelum {label[c.gated_stage]} belum selesai:{" "}
          {c.open_required.join(", ")}
        </StatusLine>
      ) : (
        <StatusLine status="good">Semua butir wajib sebelum {label[c.gated_stage]} selesai.</StatusLine>
      )}

      <form className="card flex flex-wrap items-end gap-3" onSubmit={move}>
        <label className="text-sm">
          Pindah ke tahap
          <select className="input block" value={target} required
            onChange={(e) => { setTarget(e.target.value as Stage); setNeedsReason(false); }}>
            <option value="">— pilih —</option>
            {choices.map((s) => (
              <option key={s.code} value={s.code}>{s.label}</option>
            ))}
          </select>
        </label>
        {needsReason && (
          <label className="flex-1 text-sm">
            Alasan override (tercatat di jejak audit)
            <input className="input block w-full" value={reason} required
              onChange={(e) => setReason(e.target.value)} />
          </label>
        )}
        <button className="btn" type="submit" disabled={c.stage === "archived"}>
          {needsReason ? "Tetap pindah" : "Pindah tahap"}
        </button>
      </form>

      {c.stages.filter((s) => s.code !== "archived").map((s) => (
        <section key={s.code} className="card">
          <h2 className="h2">{s.label}</h2>
          <table className="tbl">
            <thead>
              <tr>
                <th>Kode</th>
                <th>Butir</th>
                <th>Status</th>
                <th>Catatan</th>
                <th>Terakhir</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {c.items.filter((i) => i.stage === s.code).map((i) => (
                <ItemRow key={`${i.code}-${i.entry?.id ?? 0}`} item={i}
                  onSave={(st, n) => saveItem(i.code, st, n)} />
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}
