"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import type { TemplateSummary, Upload } from "@/lib/types";

export default function UploadPage() {
  const router = useRouter();
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<TemplateSummary[]>("/templates")
      .then((t) => {
        setTemplates(t);
        if (t.length) setTemplateId(t[0].id);
      })
      .catch((e) => setError(`Could not load templates. ${errorText(e)}`));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !templateId) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("template_id", templateId);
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
      <h1 className="text-2xl font-semibold">New upload</h1>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="card space-y-4">
        <label className="block space-y-1">
          <span className="text-sm font-medium">Template</span>
          <select
            className="input block w-full"
            value={templateId}
            onChange={(e) => setTemplateId(e.target.value)}
            required
          >
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.code} v{t.version})
              </option>
            ))}
          </select>
        </label>
        <label className="block space-y-1">
          <span className="text-sm font-medium">File (.csv or .xlsx)</span>
          <input
            className="block w-full text-sm"
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            required
          />
        </label>
        <button className="btn" type="submit" disabled={busy || !file || !templateId}>
          {busy ? "Uploading…" : "Upload"}
        </button>
      </form>
    </div>
  );
}
