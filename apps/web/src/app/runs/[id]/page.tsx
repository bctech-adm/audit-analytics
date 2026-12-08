"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, ErrorBox, Hash } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { barPercent, columnsOf, countBySeverity, formatCell, formatDate } from "@/lib/format";
import type { AuditLogEntry, Finding, RowsResponse, Run } from "@/lib/types";

const POLL_MS = 2000;
const isFinal = (status: string) => status === "done" || status === "failed";

async function loadAuditLog(run: Run): Promise<AuditLogEntry[]> {
  const [byRun, byUpload] = await Promise.all([
    api<AuditLogEntry[]>(`/audit-log?run_id=${encodeURIComponent(run.id)}&limit=200`),
    api<AuditLogEntry[]>(`/audit-log?upload_id=${encodeURIComponent(run.upload_id)}&limit=200`),
  ]);
  const merged = new Map<string, AuditLogEntry>();
  for (const e of [...byUpload, ...byRun]) merged.set(String(e.id), e);
  return [...merged.values()].sort((a, b) => Number(a.id) - Number(b.id));
}

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const [run, setRun] = useState<Run | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [log, setLog] = useState<AuditLogEntry[]>([]);
  const [testFilter, setTestFilter] = useState("");
  const [selected, setSelected] = useState<Finding | null>(null);
  const [drillRows, setDrillRows] = useState<RowsResponse["rows"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Poll the run every 2s until it is done/failed, then load findings once.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function tick() {
      try {
        const r = await api<Run>(`/runs/${id}`);
        if (cancelled) return;
        setRun(r);
        setLog(await loadAuditLog(r));
        if (isFinal(r.status)) {
          const f = await api<Finding[]>(`/runs/${id}/findings`);
          if (!cancelled) setFindings(f);
          return;
        }
        setError(null);
      } catch (e) {
        if (!cancelled) setError(errorText(e));
      }
      if (!cancelled) timer = setTimeout(tick, POLL_MS);
    }
    void tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id]);

  async function drillDown(f: Finding) {
    setSelected(f);
    setDrillRows(null);
    if (!run || f.row_refs.length === 0) {
      setDrillRows([]);
      return;
    }
    try {
      const res = await api<RowsResponse>(
        `/uploads/${run.upload_id}/rows?row_index=${f.row_refs.join(",")}&limit=1000`,
      );
      setDrillRows(res.rows);
    } catch (e) {
      setError(errorText(e));
    }
  }

  if (!run) {
    return (
      <div>
        <ErrorBox message={error} />
        {!error && <p className="text-sm">Memuat…</p>}
      </div>
    );
  }

  const maxCount = Math.max(0, ...run.summary.map((s) => s.count));
  const visible = testFilter ? findings.filter((f) => f.test_code === testFilter) : findings;
  const drillCols = drillRows ? columnsOf(drillRows.map((r) => r.data)) : [];

  return (
    <div className="space-y-6">
      <div>
        <Link href={`/uploads/${run.upload_id}`} className="text-sm underline">
          ← Upload
        </Link>
        <h1 className="mt-2 text-2xl font-semibold">Audit run</h1>
        <p className="mono text-black/60 dark:text-white/60">{run.id}</p>
      </div>
      <ErrorBox message={error} />

      <section className="card space-y-1">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <Badge value={run.status} />
          {!isFinal(run.status) && <span className="text-xs">memperbarui tiap 2 detik…</span>}
          <span>Tes: {run.test_codes.join(", ")}</span>
          <span>Dibuat: {formatDate(run.created_at)}</span>
          <span>Mulai: {formatDate(run.started_at)}</span>
          <span>Selesai: {formatDate(run.finished_at)}</span>
        </div>
        <Hash label="dataset_sha256 (integritas)" value={run.dataset_sha256} />
        <div className="text-sm">
          <span className="text-black/60 dark:text-white/60">Role: </span>
          <span className="mono">{JSON.stringify(run.roles)}</span>
        </div>
        {run.error && <p className="text-sm text-red-700 dark:text-red-300">Galat: {run.error}</p>}
      </section>

      {run.summary.length > 0 && (
        <section className="card">
          <h2 className="h2">Ringkasan</h2>
          <div className="space-y-2">
            {run.summary.map((s) => (
              <div key={s.test_code} className="grid grid-cols-[10rem_1fr_auto] items-center gap-3 text-sm">
                <button
                  className="truncate text-left font-medium hover:underline"
                  onClick={() => setTestFilter(s.test_code)}
                  title="Saring temuan berdasarkan tes ini"
                >
                  {s.test_code}
                </button>
                <div className="h-4 rounded bg-black/5 dark:bg-white/10">
                  <div className="h-4 rounded bg-blue-600" style={{ width: `${barPercent(s.count, maxCount)}%` }} />
                </div>
                <span className="whitespace-nowrap">
                  {s.count}
                  {Object.keys(s.by_severity).length > 0 && (
                    <span className="ml-2 text-xs text-black/60 dark:text-white/60">
                      ({Object.entries(s.by_severity).map(([sev, n]) => `${sev}: ${n}`).join(", ")})
                    </span>
                  )}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {isFinal(run.status) && (
        <section className="card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="h2 mb-0">
              Findings ({visible.length})
              <span className="ml-3 text-sm font-normal">
                {Object.entries(countBySeverity(visible)).map(([sev, n]) => (
                  <span key={sev} className="mr-2">
                    <Badge value={sev} /> {n}
                  </span>
                ))}
              </span>
            </h2>
            <div className="flex items-center gap-3">
              <select className="input" value={testFilter} onChange={(e) => setTestFilter(e.target.value)}>
                <option value="">Semua tes</option>
                {run.test_codes.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              {run.status === "done" && (
                <a className="btn" href={`/api/runs/${run.id}/results.xlsx`}>
                  Ekspor Excel
                </a>
              )}
              <a className="btn-outline" href={`/api/runs/${run.id}/findings.csv`}>
                Export CSV
              </a>
            </div>
          </div>
          {visible.length === 0 ? (
            <p className="text-sm">Tidak ada temuan.</p>
          ) : (
            <div className="max-h-[28rem] overflow-auto">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Tes</th>
                    <th>Tingkat</th>
                    <th>Ringkasan</th>
                    <th>Baris</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((f) => (
                    <tr
                      key={f.id}
                      onClick={() => drillDown(f)}
                      className={`cursor-pointer hover:bg-black/5 dark:hover:bg-white/10 ${
                        selected?.id === f.id ? "bg-blue-50 dark:bg-blue-950" : ""
                      }`}
                    >
                      <td className="mono">{f.test_code}</td>
                      <td>
                        <Badge value={f.severity} />
                      </td>
                      <td>{f.summary}</td>
                      <td className="mono">{f.row_refs.join(", ") || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {selected && (
        <section className="card space-y-3">
          <h2 className="h2">Drill-down: {selected.summary}</h2>
          <pre className="mono overflow-x-auto rounded bg-black/5 p-2 whitespace-pre-wrap dark:bg-white/10">
            {JSON.stringify(selected.data, null, 2)}
          </pre>
          {drillRows === null ? (
            <p className="text-sm">Memuat baris…</p>
          ) : drillRows.length === 0 ? (
            <p className="text-sm">Temuan ini tidak merujuk baris data.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>row_index</th>
                    {drillCols.map((c) => (
                      <th key={c}>{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {drillRows.map((r) => (
                    <tr key={r.row_index}>
                      <td className="mono">{r.row_index}</td>
                      {drillCols.map((c) => (
                        <td key={c}>{formatCell(r.data[c])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <section className="card">
        <h2 className="h2">Jejak audit (audit log)</h2>
        {log.length === 0 ? (
          <p className="text-sm">Belum ada entri.</p>
        ) : (
          <div className="max-h-96 overflow-auto">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Waktu</th>
                  <th>Aksi</th>
                  <th>Pelaku</th>
                  <th>Parameter</th>
                  <th>Hasil</th>
                </tr>
              </thead>
              <tbody>
                {log.map((e) => (
                  <tr key={e.id}>
                    <td className="whitespace-nowrap">{formatDate(e.created_at)}</td>
                    <td className="mono">{e.action}</td>
                    <td>{e.actor ?? "-"}</td>
                    <td className="mono max-w-xs">{formatCell(e.params)}</td>
                    <td className="mono max-w-xs">{formatCell(e.result)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
