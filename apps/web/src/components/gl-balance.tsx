"use client";

import { useState } from "react";
import { formatInt, formatRp } from "@/lib/je";
import type { Finding, GlBalanceRow } from "@/lib/types";

const STATUS: Record<GlBalanceRow["status"], string> = {
  ok: "✓ konsisten",
  reordered: "! urutan berubah, rantai lengkap",
  break: "✕ putus",
};

/** Running balance of the client's ledger per account + account number/name conflicts. */
export function GlBalance({ findings }: { findings: Finding[] }) {
  const [all, setAll] = useState(false);
  const own = findings.filter((f) => f.test_code === "gl_running_balance");
  const rows = own.filter((f) => f.data.kind === "gl_balance").map((f) => f.data as unknown as GlBalanceRow);
  const conflicts = own.filter((f) => f.data.kind === "account_conflict");
  const shown = all ? rows : rows.filter((r) => r.status !== "ok");
  if (rows.length === 0) return null;
  const money = (v: number | null) => <td className="whitespace-nowrap text-right tabular-nums">{formatRp(v)}</td>;
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="h2 mb-0">Saldo berjalan buku besar (JE-2B)</h2>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          Tampilkan semua {rows.length} akun
        </label>
      </div>
      <p className="muted text-xs">
        Saldo sebelumnya + debit − kredit = Saldo Akhir. Hanya membuktikan konsistensi di dalam file klien, bukan
        pengganti TB.
      </p>
      {shown.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="tbl">
            <thead>
              <tr>
                <th>No akun</th>
                <th>Nama akun</th>
                <th className="text-right">Saldo awal (tersirat)</th>
                <th className="text-right">Mutasi debit</th>
                <th className="text-right">Mutasi kredit</th>
                <th className="text-right">Saldo akhir</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.account_name} className={r.status === "break" ? "bg-red-50 dark:bg-red-950/40" : ""}>
                  <td className="font-mono text-xs">{r.accounts.join(", ")}</td>
                  <td>{r.account_name}</td>
                  {money(r.opening)}
                  {money(r.debit)}
                  {money(r.credit)}
                  {money(r.closing)}
                  <td>
                    {STATUS[r.status]}
                    {r.status === "break" && ` di ${formatInt(r.break_count)} baris`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm">Semua akun konsisten.</p>
      )}
      {conflicts.length > 0 && (
        <div className="text-sm">
          <b>Konflik nomor / nama akun</b>
          <ul className="ml-6 list-disc">
            {conflicts.map((f) => (
              <li key={f.id}>{f.summary}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
