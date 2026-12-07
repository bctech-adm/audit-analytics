import { describe, expect, it } from "vitest";
import { lineError, lineTotals, toDraft, toLines } from "./adjustments";

describe("adjustments", () => {
  const draft = [
    { account: " 6101 ", debit: "1.250.000", credit: "" },
    { account: "", debit: "", credit: "" },
    { account: "2103", debit: "", credit: "1250000" },
  ];

  it("parses draft rows and drops blank ones", () => {
    expect(toLines(draft)).toEqual([
      { account: "6101", debit: 1250000, credit: 0 },
      { account: "2103", debit: 0, credit: 1250000 },
    ]);
  });

  it("accepts a balanced entry and totals it", () => {
    const lines = toLines(draft);
    expect(lineError(lines)).toBeNull();
    expect(lineTotals(lines)).toEqual({ debit: 1250000, credit: 1250000 });
  });

  it("rejects unbalanced, one-line and two-sided entries", () => {
    expect(lineError(toLines([draft[0], { account: "2103", debit: "", credit: "1" }]))).toMatch(/seimbang/);
    expect(lineError(toLines([draft[0]]))).toMatch(/dua baris/);
    expect(lineError([{ account: "1", debit: 5, credit: 5 }, { account: "2", debit: 0, credit: 0 }])).toMatch(/salah satu/);
    expect(lineError([{ account: "", debit: 5, credit: 0 }, { account: "2", debit: 0, credit: 5 }])).toMatch(/akun/);
  });

  it("round-trips an entry into a draft", () => {
    const data = { type: "AJE" as const, reason: "x", lines: toLines(draft) };
    expect(toLines(toDraft(data))).toEqual(data.lines);
  });
});
