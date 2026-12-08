"use client";

import { useState } from "react";
import { GlLines } from "@/components/gl-lines";
import { ErrorBox } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { formatInt } from "@/lib/je";
import type { Finding, RowsResponse } from "@/lib/types";

/** "Lihat n baris" toggle that loads the GL lines behind a finding. */
export function LinesToggle({ uploadId, refs }: { uploadId: string; refs: number[] }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<RowsResponse["rows"] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function toggle() {
    setOpen(!open);
    if (open || rows) return;
    try {
      const r = await api<RowsResponse>(`/uploads/${uploadId}/rows?row_index=${refs.join(",")}&limit=1000`);
      setRows(r.rows);
    } catch (e) {
      setErr(errorText(e));
    }
  }

  if (!refs.length) return null;
  return (
    <div>
      <button className="text-xs underline" aria-expanded={open} onClick={toggle}>
        {open ? "Tutup baris" : `Lihat ${formatInt(refs.length)} baris GL`}
      </button>
      {open && (
        <div className="mt-1 overflow-x-auto">
          {err && <ErrorBox message={err} />}
          {!rows && !err && <p className="text-sm">Memuat baris GL…</p>}
          {rows && <GlLines rows={rows} />}
        </div>
      )}
    </div>
  );
}

interface Use {
  value: string;
  lines: number;
  refs?: number[];
}

/** Account numbers used with several names and names with several numbers (gl_running_balance). */
export function AccountConflicts({ findings, uploadId }: { findings: Finding[]; uploadId: string }) {
  const conflicts = findings.filter((f) => f.test_code === "gl_running_balance" && f.data.kind === "account_conflict");
  if (!conflicts.length) return null;
  return (
    <section className="card space-y-3">
      <h2 className="h2 mb-0">Anomali akun: nomor dan nama tidak satu-satu ({formatInt(conflicts.length)})</h2>
      <p className="muted text-xs">
        Satu nomor akun dipakai untuk beberapa nama, atau satu nama memakai beberapa nomor. Bisa salah kode akun
        saat posting; minta penjelasan klien. Pemakaian utama dengan lebih dari 500 baris tidak dirinci.
      </p>
      <ul className="space-y-3 text-sm">
        {conflicts.map((f) => (
          <li key={f.id} className="space-y-1">
            <b>
              {f.data.by === "account" ? "Nomor akun" : "Nama akun"} {String(f.data.key)}
            </b>
            <ul className="ml-6 list-disc space-y-1">
              {(f.data.uses as Use[]).map((u) => (
                <li key={u.value}>
                  {f.data.by === "account" ? "Nama" : "Nomor"} <b>{u.value}</b>: {formatInt(u.lines)} baris
                  {u.refs?.length ? (
                    <LinesToggle uploadId={uploadId} refs={u.refs} />
                  ) : (
                    <span className="muted"> (pemakaian utama, tidak dirinci)</span>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
