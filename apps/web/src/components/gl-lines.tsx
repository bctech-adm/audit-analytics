import { formatCell } from "@/lib/format";
import { formatRp } from "@/lib/je";
import type { RowsResponse } from "@/lib/types";

export function GlLines({ rows }: { rows: RowsResponse["rows"] }) {
  const cols = ["account_no", "account_name", "debit", "credit", "transaction_date", "posting_date", "description", "source"];
  const labels: Record<string, string> = {
    account_no: "Akun",
    account_name: "Nama akun",
    debit: "Debit",
    credit: "Kredit",
    transaction_date: "Tgl transaksi",
    posting_date: "Tgl posting",
    description: "Keterangan",
    source: "Sumber",
  };
  return (
    <table className="tbl">
      <thead>
        <tr>
          <th>Baris</th>
          {cols.map((c) => (
            <th key={c} className={c === "debit" || c === "credit" ? "text-right" : ""}>
              {labels[c]}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.row_index}>
            <td className="mono">{r.row_index}</td>
            {cols.map((c) => (
              <td key={c} className={c === "debit" || c === "credit" ? "text-right tabular-nums" : ""}>
                {c === "debit" || c === "credit" ? formatRp(r.data[c] as number) : formatCell(r.data[c])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
