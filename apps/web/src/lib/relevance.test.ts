import { describe, expect, it } from "vitest";
import { defaultTests, irrelevantReason } from "./relevance";
import type { MappingProfile } from "./types";

const mapped = (kind: string) => ({
  mapping: {
    id: "p",
    confirmed_by: "x",
    created_at: "",
    rules: [{ source_column: null, target_field: "journal_no", transform: { kind } }],
  } as MappingProfile,
});

describe("irrelevantReason", () => {
  it("hides GL tests that cannot say anything", () => {
    const gl = (code: string, kind = "journal_key", tb = false) =>
      irrelevantReason(code, "general-ledger", mapped(kind), tb);
    expect(gl("duplicates")).not.toBeNull();
    expect(gl("gaps")).not.toBeNull();
    expect(gl("gaps", "rename")).toBeNull();
    expect(gl("tb_rollforward")).not.toBeNull();
    expect(gl("tb_rollforward", "rename", true)).toBeNull();
    expect(gl("je_balance")).toBeNull();
    expect(gl("gl_running_balance")).not.toBeNull();
    const withBalance = mapped("rename");
    withBalance.mapping.rules[0].target_field = "balance";
    expect(irrelevantReason("gl_running_balance", "general-ledger", withBalance, false)).toBeNull();
  });

  it("keeps duplicates and gaps for other templates", () => {
    for (const code of ["duplicates", "gaps"])
      expect(irrelevantReason(code, "bank-statement", mapped("rename"), false)).toBeNull();
    expect(irrelevantReason("join_match", "bank-statement", mapped("rename"), false)).not.toBeNull();
  });

  it("limits AR tests to the AR template and needs receipts for subsequent receipts", () => {
    const ar = (code: string, tpl = "ar-open-items", receipts = false) =>
      irrelevantReason(code, tpl, mapped("rename"), false, receipts);
    expect(ar("ar_confirmation_sample")).toBeNull();
    expect(ar("ar_confirmation_sample", "bank-statement")).not.toBeNull();
    expect(ar("ar_subsequent_receipts")).not.toBeNull();
    expect(ar("ar_subsequent_receipts", "ar-open-items", true)).toBeNull();
  });

  it("limits AP tests to the AP template and needs payments for the unrecorded liabilities search", () => {
    const ap = (tpl: string, payments: boolean) =>
      irrelevantReason("ap_unrecorded_liabilities", tpl, mapped("rename"), false, false, payments);
    expect(ap("ap-open-items", true)).toBeNull();
    expect(ap("ap-open-items", false)).not.toBeNull();
    expect(ap("ar-open-items", true)).not.toBeNull();
  });

  it("limits fixed-asset tests to the fixed-asset register", () => {
    const fa = (tpl: string) => irrelevantReason("fa_depreciation_recalc", tpl, mapped("rename"), false);
    expect(fa("fixed-asset-register")).toBeNull();
    expect(fa("ap-open-items")).not.toBeNull();
  });
});

describe("defaultTests", () => {
  it("adds what the API adds without test_codes, only in an engagement", () => {
    expect(defaultTests("ap-open-items", ["aging"], true, false, false, true)).toEqual([
      "aging",
      "ap_unrecorded_liabilities",
    ]);
    expect(defaultTests("ap-open-items", ["aging"], true, false, false, false)).toEqual(["aging"]);
    expect(defaultTests("ar-open-items", ["aging"], true, false, true, false)).toEqual([
      "aging",
      "ar_subsequent_receipts",
    ]);
    expect(defaultTests("general-ledger", ["benford"], true, true, false, false)).toEqual([
      "benford",
      "tb_rollforward",
      "contra_accounts",
    ]);
    expect(defaultTests("ap-open-items", ["aging"], false, false, false, true)).toEqual(["aging"]);
  });
});
