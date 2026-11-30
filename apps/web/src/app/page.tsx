"use client";

// Data is fetched client-side so "/" always renders 200 (docker healthcheck), even if the API is down.
import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { TemplateSummary, UploadSummary } from "@/lib/types";

export default function Dashboard() {
  const [templates, setTemplates] = useState<TemplateSummary[] | null>(null);
  const [uploads, setUploads] = useState<UploadSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api<TemplateSummary[]>("/templates"), api<UploadSummary[]>("/uploads")])
      .then(([t, u]) => {
        setTemplates(t);
        setUploads(u);
      })
      .catch((e) => setError(`Could not load data from the API. ${errorText(e)}`));
  }, []);

  const templateName = (id: string) => templates?.find((t) => t.id === id)?.name ?? id;
  const loading = !error && <p className="text-sm">Loading…</p>;

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <Link href="/upload" className="btn">
          New upload
        </Link>
      </div>
      <ErrorBox message={error} />

      <section className="card">
        <h2 className="h2">Templates</h2>
        {templates === null ? (
          loading
        ) : templates.length === 0 ? (
          <p className="text-sm">No templates yet.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Name</th>
                <th>Code</th>
                <th>Fields</th>
                <th>Description</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {templates.map((t) => (
                <tr key={t.id}>
                  <td className="font-medium">{t.name}</td>
                  <td className="mono">
                    {t.code} v{t.version}
                  </td>
                  <td>{t.field_count}</td>
                  <td>{t.description}</td>
                  <td className="text-right whitespace-nowrap">
                    <a className="btn-outline" href={`/api/templates/${t.id}/excel`}>
                      Download Excel
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2 className="h2">Uploads</h2>
        {uploads === null ? (
          loading
        ) : uploads.length === 0 ? (
          <p className="text-sm">No uploads yet.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>File</th>
                <th>Template</th>
                <th>Source</th>
                <th>Status</th>
                <th>Rows</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {uploads.map((u) => (
                <tr key={u.id}>
                  <td>
                    <Link className="underline" href={`/uploads/${u.id}`}>
                      {u.filename}
                    </Link>
                  </td>
                  <td>{templateName(u.template_id)}</td>
                  <td>{u.source_kind}</td>
                  <td>
                    <Badge value={u.status} />
                  </td>
                  <td>{u.row_count ?? "-"}</td>
                  <td>{formatDate(u.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
