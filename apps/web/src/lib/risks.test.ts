import { describe, expect, it } from "vitest";
import { parseRefKey, refKey, resultText } from "./risks";

describe("resultText", () => {
  it("mirrors the KKP RR-1 result column", () => {
    const result = { run_id: "abcdef12-0000", status: "done", findings: 3, summary: "3 jurnal" };
    expect(resultText({ kind: "test", ref: "benford", result })).toBe(
      "3 temuan (run abcdef12): 3 jurnal",
    );
    expect(resultText({ kind: "run", ref: "x", result: { ...result, summary: null } })).toBe(
      "3 temuan (run abcdef12)",
    );
    expect(resultText({ kind: "run", ref: "x", result: { ...result, status: "queued" } })).toBe(
      "Run queued",
    );
    expect(resultText({ kind: "test", ref: "gaps", result: null })).toBe("Belum dijalankan");
    expect(resultText({ kind: "kkp", ref: "JE-4", result: null })).toBe("Lihat KKP");
  });
});

describe("refKey", () => {
  it("round-trips refs containing colons", () => {
    const r = { kind: "kkp" as const, ref: "a:b" };
    expect(parseRefKey(refKey(r))).toEqual(r);
  });
});
