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

/**
 * Tests pre-selected for a run: the template's defaults plus what the API adds when it is called
 * without test_codes (keep in sync with enqueue_audit). inEngagement: the upload belongs to one.
 */
export function defaultTests(
  templateCode: string,
  templateDefaults: string[],
  inEngagement: boolean,
  hasTb: boolean,
  hasReceipts: boolean,
  hasPayments: boolean,
): string[] {
  const codes = [...templateDefaults];
  if (!inEngagement) return codes;
  if (templateCode === "general-ledger" && hasTb) codes.push("tb_rollforward");
  if (templateCode === "ar-open-items" && hasReceipts) codes.push("ar_subsequent_receipts");
  if (templateCode === "ap-open-items" && hasPayments) codes.push("ap_unrecorded_liabilities");
  if (templateCode === "general-ledger") codes.push("contra_accounts");
  return codes;
}
