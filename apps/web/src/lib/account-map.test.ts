import { describe, expect, it } from "vitest";
import {
  type AccountRow,
  type AccountRule,
  acceptHigh,
  acceptHighFs,
  coverage,
  disabledRules,
  initialDraft,
  initialFsDraft,
  mergeScreening,
  needsReview,
  toAccountMap,
} from "./account-map";

const row = (account: string, confirmed: string | null, category: string | null, confidence: AccountRow["suggestion"]["confidence"]) =>
  ({
    account,
    name: null,
    journals: 1,
    debit: 0,
    credit: 0,
    confirmed,
    suggestion: { category, confidence, source: "kamus", reason: "" },
    fs_confirmed: confirmed ? "pos_" + confirmed : null,
    fs_suggestion: { fs_line: category && "pos_" + category, confidence, source: "kamus", reason: "" },
  }) as AccountRow;

describe("account map", () => {
  const rows = [row("1101", "kas_bank", "kas_bank", "tinggi"), row("4101", null, "pendapatan_usaha", "tinggi"), row("9", null, "beban_lain", "rendah"), row("X", null, null, null)];

  it("starts from confirmed categories only; high suggestions on request", () => {
    expect(initialDraft(rows)).toEqual({ "1101": "kas_bank", "4101": "", "9": "", X: "" });
    expect(acceptHigh(rows, initialDraft(rows))).toEqual({ "1101": "kas_bank", "4101": "pendapatan_usaha", "9": "", X: "" });
    expect(acceptHigh(rows, { ...initialDraft(rows), "4101": "hpp" })["4101"]).toBe("hpp");
    expect(rows.filter(needsReview).map((r) => r.account)).toEqual(["9", "X"]);
  });

  it("handles financial-statement lines the same way", () => {
    expect(initialFsDraft(rows)).toEqual({ "1101": "pos_kas_bank", "4101": "", "9": "", X: "" });
    expect(acceptHighFs(rows, initialFsDraft(rows))["4101"]).toBe("pos_pendapatan_usaha");
    // a confirmed category with an unconfirmed low-confidence line still needs a look
    const r = { ...rows[0], fs_confirmed: null, fs_suggestion: { ...rows[0].fs_suggestion, confidence: "sedang" as const } };
    expect(needsReview(r)).toBe(true);
  });

  it("saves only accounts with a category and counts coverage", () => {
    const d = acceptHigh(rows, initialDraft(rows));
    expect(toAccountMap(d)).toEqual({ "1101": "kas_bank", "4101": "pendapatan_usaha" });
    expect(coverage(rows, d)).toEqual({ mapped: 2, total: 4 });
  });

  it("requires a reason for disabled rules", () => {
    const r = (enabled: boolean, disabled_reason: string | null) =>
      ({ debit: "kas_bank", credit: "hpp", reason: "", enabled, disabled_reason }) as AccountRule;
    expect(disabledRules([r(true, null), r(false, " klien ritel ")])).toEqual([{ debit: "kas_bank", credit: "hpp", reason: "klien ritel" }]);
    expect(() => disabledRules([r(false, " ")])).toThrow();
  });

  it("keeps params the form does not edit", () => {
    expect(mergeScreening({ account_map: { "1": "kas_bank" }, round_multiple: 5 }, { round_multiple: 9 })).toEqual({
      account_map: { "1": "kas_bank" },
      round_multiple: 9,
    });
  });
});
