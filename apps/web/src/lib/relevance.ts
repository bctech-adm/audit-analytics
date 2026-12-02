import type { Upload } from "./types";

/**
 * Why a test would say nothing (or something misleading) about this upload; null = relevant.
 * hasTb: the engagement has an ingested trial balance.
 */
export function irrelevantReason(
  testCode: string,
  templateCode: string,
  upload: Pick<Upload, "mapping">,
  hasTb: boolean,
): string | null {
  if (testCode === "join_match") return "belum ada data pembanding";
  if (testCode === "tb_rollforward" && !hasTb) return "Neraca Saldo (TB) belum ada di penugasan";
  if (templateCode !== "general-ledger") return null;
  if (testCode === "gl_running_balance" && !upload.mapping?.rules.some((r) => r.target_field === "balance"))
    return "kolom Saldo Akhir tidak dipetakan";
  if (testCode === "duplicates") return "No Jurnal memang berulang di setiap baris jurnal";
  if (testCode === "gaps" && upload.mapping?.rules.some((r) => r.transform.kind === "journal_key"))
    return "No Jurnal dibentuk sistem, urutannya tidak membuktikan kelengkapan";
  return null;
}
