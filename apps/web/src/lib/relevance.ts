import type { Upload } from "./types";

/**
 * Why a test would say nothing (or something misleading) about this upload; null = relevant.
 * hasTb: the engagement has an ingested trial balance; hasReceipts / hasPayments: an ingested
 * cash-receipts / cash-disbursements dataset.
 */
export function irrelevantReason(
  testCode: string,
  templateCode: string,
  upload: Pick<Upload, "mapping">,
  hasTb: boolean,
  hasReceipts = false,
  hasPayments = false,
): string | null {
  if (testCode === "join_match") return "belum ada data pembanding";
  if (testCode.startsWith("ar_") && templateCode !== "ar-open-items") return "khusus Daftar Piutang Usaha";
  if (testCode === "ar_subsequent_receipts" && !hasReceipts)
    return "Penerimaan Kas dari Pelanggan belum ada di penugasan";
  if (testCode.startsWith("ap_") && templateCode !== "ap-open-items") return "khusus Daftar Utang Usaha";
  if (testCode === "ap_unrecorded_liabilities" && !hasPayments)
    return "Pengeluaran Kas ke Pemasok belum ada di penugasan";
  if (testCode.startsWith("fa_") && templateCode !== "fixed-asset-register") return "khusus Daftar Aset Tetap";
  if (testCode === "tb_rollforward" && !hasTb) return "Neraca Saldo (TB) belum ada di penugasan";
  if (templateCode !== "general-ledger") return null;
  if (testCode === "gl_running_balance" && !upload.mapping?.rules.some((r) => r.target_field === "balance"))
    return "kolom Saldo Akhir tidak dipetakan";
  if (testCode === "duplicates") return "No Jurnal memang berulang di setiap baris jurnal";
  if (testCode === "gaps" && upload.mapping?.rules.some((r) => r.transform.kind === "journal_key"))
    return "No Jurnal dibentuk sistem, urutannya tidak membuktikan kelengkapan";
  return null;
}
