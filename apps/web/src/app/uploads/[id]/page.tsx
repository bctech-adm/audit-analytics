"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, ErrorBox, Hash } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { canConfirmMapping, canRunAudit, formatCell, formatDate } from "@/lib/format";
import { buildRules, initialRows, type MappingRow } from "@/lib/mapping";
import type {
  AuditEnqueued,
  MappingResult,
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
}

async function fetchUploadData(id: string): Promise<UploadData> {
  const upload = await api<Upload>(`/uploads/${id}`);
  const [template, tests, runs] = await Promise.all([
    api<Template>(`/templates/${upload.template_id}`),
    api<TestInfo[]>("/tests"),
    api<RunSummary[]>(`/runs?upload_id=${encodeURIComponent(id)}`),
  ]);
  return { upload, template, tests, runs };
}

export default function UploadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();

  const [upload, setUpload] = useState<Upload | null>(null);
  const [template, setTemplate] = useState<Template | null>(null);
  const [tests, setTests] = useState<TestInfo[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [rows, setRows] = useState<MappingRow[]>([]);
  const [confirmedBy, setConfirmedBy] = useState("");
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
    setValidation(d.upload.validation);
    if (initForms) {
      setRows(initialRows(d.template.fields, d.upload));
      setSelectedTests(d.template.default_tests);
      if (d.upload.mapping?.confirmed_by) setConfirmedBy(d.upload.mapping.confirmed_by);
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
        confirmed_by: confirmedBy.trim(),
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
        {!error && <p className="text-sm">Loading…</p>}
      </div>
    );
  }

  const editable = canConfirmMapping(upload.status);
  const fieldLabel = (key: string) => template.fields.find((f) => f.key === key)?.label ?? key;
  const sampleCols = upload.headers;

  return (
    <div className="space-y-6">
      <div>
        <Link href="/" className="text-sm underline">
          ← Dashboard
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
          <span>Source: {upload.source_kind}</span>
          <span>Size: {upload.file_size} bytes</span>
          <span>Rows: {upload.row_count ?? "-"}</span>
          <span>Created: {formatDate(upload.created_at)}</span>
        </div>
        <Hash label="file_sha256" value={upload.file_sha256} />
        <Hash label="dataset_sha256" value={upload.dataset_sha256} />
        {upload.error && <p className="text-sm text-red-700 dark:text-red-300">Error: {upload.error}</p>}
      </section>

      <section className="card">
        <h2 className="h2">Source columns &amp; sample</h2>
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
          Showing up to 5 of {upload.sample_rows.length} sample rows.
        </p>
      </section>

      <section className="card space-y-3">
        <h2 className="h2">Mapping</h2>
        <p className="text-sm text-black/60 dark:text-white/60">
          {upload.mapping
            ? `Confirmed mapping (profile ${upload.mapping.id}) by ${upload.mapping.confirmed_by}.`
            : upload.profile
              ? `Prefilled from saved profile ${upload.profile.id} (confirmed by ${upload.profile.confirmed_by}).`
              : "Prefilled from detector suggestions. Review every row before confirming."}
        </p>
        <div className="overflow-x-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>Target field</th>
                <th>Source column</th>
                <th>Transform (JSON)</th>
                <th>Confidence</th>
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
                      <span className="text-xs italic">derived (no single source column)</span>
                    ) : (
                      <select
                        className="input"
                        value={r.source_column ?? ""}
                        disabled={!editable}
                        onChange={(e) => updateRow(i, { source_column: e.target.value || null })}
                      >
                        <option value="">— not mapped —</option>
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
        {editable && (
          <div className="flex flex-wrap items-end gap-3">
            <label className="space-y-1">
              <span className="block text-sm font-medium">Confirmed by</span>
              <input
                className="input w-72"
                type="text"
                placeholder="auditor@example.com"
                value={confirmedBy}
                onChange={(e) => setConfirmedBy(e.target.value)}
              />
            </label>
            <button className="btn" onClick={confirmMapping} disabled={busy || !confirmedBy.trim()}>
              {busy ? "Working…" : "Confirm mapping & validate"}
            </button>
          </div>
        )}
      </section>

      {validation && <ValidationPanel validation={validation} />}

      {canRunAudit(upload.status, upload.dataset_sha256) && (
        <section className="card space-y-3">
          <h2 className="h2">Run audit</h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {tests.map((t) => {
              const missing = t.required_roles.filter((role) => !(role in template.roles));
              return (
                <label key={t.code} className={`flex items-start gap-2 text-sm ${missing.length ? "opacity-50" : ""}`}>
                  <input
                    type="checkbox"
                    className="mt-1"
                    disabled={missing.length > 0}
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
                      {missing.length
                        ? `template lacks role: ${missing.join(", ")}`
                        : `roles: ${t.required_roles.join(", ") || "none"}`}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          <button className="btn" onClick={runAudit} disabled={busy || selectedTests.length === 0}>
            {busy ? "Starting…" : "Run audit"}
          </button>
        </section>
      )}

      <section className="card">
        <h2 className="h2">Runs</h2>
        {runs.length === 0 ? (
          <p className="text-sm">No runs yet.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Run</th>
                <th>Status</th>
                <th>Tests</th>
                <th>Findings</th>
                <th>Created</th>
                <th>Finished</th>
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

function ValidationPanel({ validation }: { validation: ValidationSummary }) {
  return (
    <section className="card space-y-3">
      <h2 className="h2">Validation (attempt {validation.attempt})</h2>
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
        <p className="text-sm">Data was not ingested. Fix the mapping above and confirm again, or re-upload the file.</p>
      )}
      {validation.issues.length > 0 && (
        <div className="max-h-96 overflow-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>Row</th>
                <th>Field</th>
                <th>Severity</th>
                <th>Message</th>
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
