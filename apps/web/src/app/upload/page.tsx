"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import type { Engagement, TemplateSummary, Upload } from "@/lib/types";

export default function UploadPage() {
  return (
    <Suspense fallback={<p className="text-sm">Memuat…</p>}>
      <UploadForm />
    </Suspense>
  );
}

function UploadForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [engagements, setEngagements] = useState<Engagement[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [engagementId, setEngagementId] = useState(params.get("engagement") ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api<TemplateSummary[]>("/templates"), api<Engagement[]>("/engagements")])
      .then(([t, e]) => {
        setTemplates(t);
        setEngagements(e);
        const wanted = params.get("template");
        // the list is ordered by version: the last match is the latest
        const pick = t.filter((x) => x.code === wanted).at(-1) ?? t[0];
        if (pick) setTemplateId(pick.id);
      })
      .catch((e) => setError(`Gagal memuat template. ${errorText(e)}`));
  }, [params]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !templateId) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("template_id", templateId);
    if (engagementId) form.append("engagement_id", engagementId);
    try {
      const upload = await api<Upload>("/uploads", { method: "POST", body: form });
      router.push(`/uploads/${upload.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <div className="max-w-xl space-y-4">
      {engagementId && (
        <Link href={`/engagements/${engagementId}`} className="text-sm underline">
          ← Kembali ke penugasan
        </Link>
      )}
      <h1 className="text-2xl font-semibold">Unggah data</h1>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="card space-y-4">
        <label className="block space-y-1">
          <span className="text-sm font-medium">Penugasan</span>
          <select className="input block w-full" value={engagementId} onChange={(e) => setEngagementId(e.target.value)}>
            <option value="">— tanpa penugasan —</option>
            {engagements.map((x) => (
              <option key={x.id} value={x.id}>
                {x.client_name} ({x.period_start} – {x.period_end})
              </option>
            ))}
          </select>
        </label>
        <label className="block space-y-1">
          <span className="text-sm font-medium">Jenis data (template)</span>
          <select className="input block w-full" value={templateId} onChange={(e) => setTemplateId(e.target.value)} required>
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.code} v{t.version})
              </option>
            ))}
          </select>
          <span className="muted block text-xs">{templates.find((t) => t.id === templateId)?.description}</span>
        </label>
        <label className="block space-y-1">
          <span className="text-sm font-medium">File (.xlsx, .csv, atau .pdf)</span>
          <input
            className="block w-full text-sm"
            type="file"
            accept=".csv,.xlsx,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            required
          />
        </label>
        <button className="btn" type="submit" disabled={busy || !file || !templateId}>
          {busy ? "Mengunggah…" : "Unggah"}
        </button>
      </form>
    </div>
  );
}
