"use client";

// Contra-account analysis: anomalous pairs, and every counterpart of one chosen account.
import Link from "next/link";
import { Fragment, useMemo, useState } from "react";
import { GlLines } from "@/components/gl-lines";
import { ErrorBox, StatusLine } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { accountsOf, contraOf, formatDay, formatInt, formatRp } from "@/lib/je";
import type { ContraPair, ContraSummary, RowsResponse, SummaryFinding } from "@/lib/types";

const PAGE = 50;

export function ContraAccounts({
  summary,
  pairs,
  glUploadId,
  engagementId,
}: {
  summary: SummaryFinding<ContraSummary>;
  pairs: ContraPair[];
  glUploadId: string;
  engagementId: string;
}) {
  const s = summary.data;
  const [tab, setTab] = useState<"anomaly" | "explore">("anomaly");
  const [account, setAccount] = useState("");
  const accounts = useMemo(() => accountsOf(pairs), [pairs]);
  const anomalies = useMemo(() => pairs.filter((p) => p.anomaly), [pairs]);
  const sides = useMemo(() => contraOf(pairs, account), [pairs, account]);
  const off = !s.rarity_used && !s.rules_used;
  const mapHref = `/engagements/${engagementId}/akun`;

  return (
    <section className="card space-y-4">
      <div>
        <h2 className="h2 mb-1">Lawan akun (JE-3B)</h2>
        <p className="muted text-xs">
          Pasangan akun debit–kredit dalam satu jurnal. Klik pasangan untuk melihat jurnalnya. “Tidak pasti” = jurnal dengan
          beberapa akun di kedua sisi; nilainya dialokasikan proporsional.
        </p>
      </div>
      <div className="space-y-1">
        <StatusLine status={s.untestable || off ? "none" : s.anomaly_count ? "warning" : "good"}>{summary.summary}</StatusLine>
        {s.rarity_used && s.unjudged_pair_count > 0 && !s.untestable && (
          <StatusLine status="warning">
            {formatInt(s.unjudged_pair_count)} pasangan tidak dapat dinilai kejarangannya (riwayat akun terlalu sedikit).
          </StatusLine>
        )}
        {!s.rules_used && (
          <StatusLine status="none">
            Aturan baku belum dipakai: <Link className="underline" href={mapHref}>petakan akun</Link> lalu jalankan ulang.
          </StatusLine>
        )}
        {s.rules_used && !s.rules_apply && (
          <StatusLine status="warning">
            Aturan baku tidak dapat diuji: <Link className="underline" href={mapHref}>pemetaan akun</Link> tidak mencakup pasangan aturan.
          </StatusLine>
        )}
        {s.rules_used && !!s.unmapped_account_count && (
          <StatusLine status="warning">
            {formatInt(s.unmapped_account_count)} dari {formatInt(s.account_count)} akun ({((s.unmapped_value_share ?? 0) * 100).toFixed(1)}% nilai)
            belum dipetakan dan tidak dinilai aturan. <Link className="underline" href={mapHref}>Lengkapi pemetaan</Link>
          </StatusLine>
        )}
        {s.no_contra_journals > 0 && (
          <StatusLine status="warning">{formatInt(s.no_contra_journals)} jurnal hanya punya satu sisi, tanpa lawan akun.</StatusLine>
        )}
        {s.derived_journal_count > 0 && (
          <StatusLine status="warning">
            {formatInt(s.derived_journal_count)} No Jurnal dibentuk sistem (AUTO-…); pasangan akun bergantung pada aturan
            pengelompokan.
          </StatusLine>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <button className={`chip ${tab === "anomaly" ? "chip-on" : ""}`} onClick={() => setTab("anomaly")}>
          Anomali ({formatInt(anomalies.length)})
        </button>
        <button className={`chip ${tab === "explore" ? "chip-on" : ""}`} onClick={() => setTab("explore")}>
          Telusur akun
        </button>
        {tab === "explore" && (
          <select className="input" aria-label="Pilih akun" value={account} onChange={(e) => setAccount(e.target.value)}>
            <option value="">Pilih akun…</option>
            {accounts.map((a) => (
              <option key={a.account} value={a.account}>
                {a.account} {a.name ?? ""}
              </option>
            ))}
          </select>
        )}
      </div>
      {tab === "anomaly" &&
        (anomalies.length ? (
          <PairTable pairs={anomalies} glUploadId={glUploadId} />
        ) : (
          <p className="muted text-sm">
            {s.untestable || off ? "Anomali belum dapat dinilai; gunakan Telusur akun." : "Tidak ada pasangan anomali."}
          </p>
        ))}
      {tab === "explore" && account && (
        <div key={account} className="space-y-4">
          <h3 className="text-sm font-semibold">{account} di debit, lawan akun di kredit</h3>
          <PairTable pairs={sides.debit} glUploadId={glUploadId} />
          <h3 className="text-sm font-semibold">{account} di kredit, lawan akun di debit</h3>
          <PairTable pairs={sides.credit} glUploadId={glUploadId} />
        </div>
      )}
    </section>
  );
}

function PairTable({ pairs, glUploadId }: { pairs: ContraPair[]; glUploadId: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const pct = (v: number) => `${(100 * v).toFixed(1)}%`;
  if (!pairs.length) return <p className="muted text-sm">Tidak ada.</p>;
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <table className="tbl">
          <thead>
            <tr>
              <th>Akun debit</th>
              <th>Akun kredit</th>
              <th className="text-right">Jurnal</th>
              <th className="text-right" title="Porsi dari seluruh jurnal akun debit / akun kredit">
                Porsi Dr / Cr
              </th>
              <th className="text-right">Nilai</th>
              <th>Alasan</th>
            </tr>
          </thead>
          <tbody>
            {pairs.slice(0, limit).map((p) => {
              const key = `${p.debit_account}|${p.credit_account}`;
              return (
                <Fragment key={key}>
                  <tr
                    onClick={() => setOpen(open === key ? null : key)}
                    className={`cursor-pointer hover:bg-black/5 dark:hover:bg-white/10 ${open === key ? "bg-blue-50 dark:bg-blue-950" : ""}`}
                  >
                    <td className="text-xs">
                      <b className="font-mono">{p.debit_account}</b> {p.debit_name}
                    </td>
                    <td className="text-xs">
                      <b className="font-mono">{p.credit_account}</b> {p.credit_name}
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums">
                      {formatInt(p.journal_count)}
                      {p.uncertain_count > 0 && (
                        <span className="muted block text-xs">{formatInt(p.uncertain_count)} tidak pasti</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap text-right text-xs tabular-nums">
                      {pct(p.debit_share)} / {pct(p.credit_share)}
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums">{formatRp(p.amount)}</td>
                    <td className="text-xs">{p.reasons.join("; ") || "-"}</td>
                  </tr>
                  {open === key && (
                    <tr>
                      <td colSpan={6} className="bg-black/[0.02] dark:bg-white/[0.04]">
                        <PairJournals pair={p} glUploadId={glUploadId} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {pairs.length > limit && (
        <button className="btn-outline" onClick={() => setLimit((l) => l + PAGE)}>
          Tampilkan {Math.min(PAGE, pairs.length - limit)} lagi
        </button>
      )}
    </div>
  );
}

function PairJournals({ pair, glUploadId }: { pair: ContraPair; glUploadId: string }) {
  const [open, setOpen] = useState<string | null>(null);
  const [lines, setLines] = useState<Record<string, RowsResponse["rows"]>>({});
  const [err, setErr] = useState<string | null>(null);

  async function toggle(j: ContraPair["top_journals"][number]) {
    if (open === j.journal_no) return setOpen(null);
    setOpen(j.journal_no);
    setErr(null);
    if (lines[j.journal_no]) return;
    try {
      const r = await api<RowsResponse>(`/uploads/${glUploadId}/rows?row_index=${j.row_refs.join(",")}`);
      setLines((x) => ({ ...x, [j.journal_no]: r.rows }));
    } catch (e) {
      setErr(errorText(e));
    }
  }

  return (
    <div className="space-y-1 text-sm">
      {pair.journal_count > pair.top_journals.length && (
        <p className="muted text-xs">
          Menampilkan {pair.top_journals.length} jurnal terbesar dari {formatInt(pair.journal_count)}.
        </p>
      )}
      {pair.top_journals.map((j) => (
        <div key={j.journal_no}>
          <button className="flex flex-wrap gap-3 text-left hover:underline" onClick={() => toggle(j)}>
            <b className="font-mono text-xs">{j.journal_no}</b>
            <span>{formatDay(j.posting_date)}</span>
            <span className="tabular-nums">{formatRp(j.amount)}</span>
            {!j.certain && <span className="muted">tidak pasti</span>}
          </button>
          {open === j.journal_no && (
            <>
              <ErrorBox message={err} />
              {lines[j.journal_no] ? (
                <>
                  <p className="muted text-xs">Hanya baris kedua akun ini.</p>
                  <GlLines rows={lines[j.journal_no]} />
                </>
              ) : (
                !err && <p>Memuat baris GL…</p>
              )}
            </>
          )}
        </div>
      ))}
    </div>
  );
}
