"use client";

import { formatCell } from "@/lib/format";
import type { LayoutChange, SkipRule, Upload } from "@/lib/types";

const REASON: Record<SkipRule["kind"], string> = {
  repeated_header: "header berulang",
  blank: "tanpa nilai (mis. Saldo Awal, judul akun)",
  total: "baris total / saldo",
  text_only: "judul / catatan kaki halaman",
};

function skipLabel(r: SkipRule): string {
  if (r.kind === "repeated_header") return "Lewati baris yang mengulang header";
  if (r.kind === "blank") return `Lewati baris jika semua kosong: ${r.columns.join(", ")}`;
  if (r.kind === "text_only")
    return `Lewati baris tanpa tanggal di "${r.date_column}" jika kosong: ${r.columns.join(", ")}`;
  return `Lewati baris Total/Jumlah/Saldo jika "${r.blank_column}" kosong`;
}

/** Shows how the file is read and lets the auditor correct it before confirming the mapping. */
export function LayoutPanel({
  upload,
  editable,
  busy,
  onChange,
}: {
  upload: Upload;
  editable: boolean;
  busy: boolean;
  onChange: (change: LayoutChange) => void;
}) {
  const { layout, file_preview: preview } = upload;
  const disabled = !editable || busy;
  const sheet = layout?.sheet ?? preview.sheets[0] ?? "";
  const { excluded } = preview;
  // keep the current header row, change one aspect
  const patch = (p: Partial<LayoutChange>) =>
    layout &&
    onChange({ sheet, header_row: layout.header_row, skip: layout.skip, fill_down: layout.fill_down, ...p });
  const width = Math.max(0, ...preview.rows.map((r) => r.length));

  return (
    <section className="card space-y-3">
      <h2 className="h2">Susunan file</h2>
      <p className="text-sm text-black/60 dark:text-white/60">
        {layout
          ? `Header dibaca dari baris ${layout.header_row}. ${preview.kept_rows} baris data dipakai, ${excluded.count} baris dikecualikan. File asli tidak diubah. Periksa sebelum konfirmasi pemetaan.`
          : "Diunggah sebelum deteksi susunan file tersedia: baris berisi pertama dipakai sebagai header."}
      </p>

      {upload.filename.toLowerCase().endsWith(".pdf") && (
        <p className="rounded-lg border border-amber-500/50 bg-amber-50 p-3 text-sm dark:bg-amber-950/30">
          <b>Sumber PDF.</b> Tabel dibaca dari posisi teks, jadi kolom bisa bergeser. Bandingkan contoh data, jumlah baris,
          dan total dengan dokumen asli. Jika klien punya Excel/CSV, pakai itu.
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3 text-sm">
        {preview.sheets.length > 1 && (
          <label className="flex items-center gap-2">
            Sheet
            <select
              className="input"
              value={sheet}
              disabled={disabled}
              onChange={(e) => onChange({ sheet: e.target.value })}
            >
              {preview.sheets.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        )}
        {editable && (
          <button className="btn-outline" disabled={disabled} onClick={() => onChange({ sheet })}>
            Deteksi ulang otomatis
          </button>
        )}
      </div>

      <details>
        <summary className="cursor-pointer text-sm font-medium">Pratinjau file &amp; pilih baris header</summary>
        <div className="mt-2 max-h-96 overflow-auto">
          <table className="tbl">
            <tbody>
              {preview.rows.map((row, i) => {
                const on = layout?.header_row === i + 1;
                return (
                  <tr key={i} className={on ? "bg-blue-50 font-medium dark:bg-blue-950" : ""}>
                    <td className="whitespace-nowrap">
                      <label className="flex items-center gap-1">
                        <input
                          type="radio"
                          name="header_row"
                          aria-label={`Jadikan baris ${i + 1} header`}
                          checked={on}
                          disabled={disabled || row.every((c) => c === null)}
                          onChange={() => onChange({ sheet, header_row: i + 1 })}
                        />
                        {i + 1}
                      </label>
                    </td>
                    {Array.from({ length: width }, (_, c) => (
                      <td key={c}>{row[c] ?? ""}</td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>

      {layout && (
        <div className="space-y-1 text-sm">
          {layout.skip.map((r, i) => (
            <label key={i} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked
                disabled={disabled}
                onChange={() => patch({ skip: layout.skip.filter((_, j) => j !== i) })}
              />
              {skipLabel(r)}
            </label>
          ))}
        </div>
      )}

      {excluded.count > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            {excluded.count} baris dikecualikan (
            {Object.entries(excluded.by_reason)
              .map(([k, n]) => `${REASON[k as SkipRule["kind"]]}: ${n}`)
              .join(", ")}
            )
          </summary>
          <div className="mt-2 max-h-72 overflow-auto">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Baris file</th>
                  <th>Alasan</th>
                  {upload.headers.map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {excluded.rows.map((r) => (
                  <tr key={r.row}>
                    <td>{r.row}</td>
                    <td>{REASON[r.reason]}</td>
                    {r.cells.map((c, i) => (
                      <td key={i}>{formatCell(c)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {excluded.count > excluded.rows.length && (
            <p className="muted text-xs">
              Menampilkan {excluded.rows.length} baris pertama; semua nomor baris tercatat di log audit saat validasi.
            </p>
          )}
        </details>
      )}

      {layout && (
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            Isi sel kosong dari baris di atasnya
            {layout.fill_down.length > 0 && `: ${layout.fill_down.join(", ")}`}
          </summary>
          <p className="muted my-1 text-xs">
            Untuk daftar jurnal yang hanya menulis nomor/tanggal pada baris pertama setiap jurnal.
          </p>
          <div className="flex flex-wrap gap-3 text-sm">
            {upload.headers.map((h) => (
              <label key={h} className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={layout.fill_down.includes(h)}
                  disabled={disabled}
                  onChange={(e) =>
                    patch({
                      fill_down: e.target.checked
                        ? [...layout.fill_down, h]
                        : layout.fill_down.filter((x) => x !== h),
                    })
                  }
                />
                {h}
              </label>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}
