import { describe, expect, it } from "vitest";
import {
  accountsOf,
  contraOf,
  filterJournals,
  formatCategories,
  formatDay,
  formatMonth,
  formatPairs,
  formatRp,
  formatRpShort,
  latestDataset,
  latestGlRun,
  niceMax,
  parseCategories,
  parseList,
  parsePairs,
} from "./je";
import type { ContraPair, EngagementRun, EngagementUpload, JournalHit } from "./types";

describe("money formatting", () => {
  it("formats full rupiah with Indonesian grouping", () => {
    expect(formatRp(1750000000)).toBe("Rp1.750.000.000");
    expect(formatRp(-35000000)).toBe("(Rp35.000.000)");
    expect(formatRp(null)).toBe("-");
  });
  it("formats short rupiah", () => {
    expect(formatRpShort(1750000000)).toBe("Rp1,75 M");
    expect(formatRpShort(125000000)).toBe("Rp125 jt");
    expect(formatRpShort(-2e12)).toBe("-Rp2 T");
    expect(formatRpShort(500)).toBe("Rp500");
  });
});

describe("dates", () => {
  it("formats ISO day and month", () => {
    expect(formatDay("2027-01-09")).toBe("09/01/2027");
    expect(formatMonth("2026-05")).toBe("Mei 26");
  });
});

describe("parameter parsing", () => {
  it("parses lists", () => {
    expect(parseList("1209, 2301;\n 4 ,,")).toEqual(["1209", "2301", "4"]);
  });
  it("round-trips account pairs", () => {
    const pairs = parsePairs("12 > 6 Dr Piutang – Cr Beban\n\n11>4");
    expect(pairs).toEqual([
      { debit_prefix: "12", credit_prefix: "6", label: "Dr Piutang – Cr Beban" },
      { debit_prefix: "11", credit_prefix: "4", label: "" },
    ]);
    expect(parsePairs(formatPairs(pairs))).toEqual(pairs);
  });
  it("rejects malformed pair lines", () => {
    expect(() => parsePairs("Dr piutang")).toThrow(/tidak valid/);
  });
});

const j = (no: string, criteria: string[]): JournalHit => ({
  kind: "journal",
  journal_no: no,
  posting_date: "2026-12-31",
  criteria,
  criteria_count: criteria.length,
  debit_total: 1,
  debit_accounts: [],
  credit_accounts: [],
  created_by: null,
  approved_by: null,
  description: null,
  source: null,
});

describe("journal filtering", () => {
  const js = [j("A", ["K1", "K2"]), j("B", ["K2"]), j("C", ["K4"])];
  it("filters by criterion and minimum count", () => {
    expect(filterJournals(js, "K2").map((x) => x.journal_no)).toEqual(["A", "B"]);
    expect(filterJournals(js, null, 2).map((x) => x.journal_no)).toEqual(["A"]);
  });
});

describe("engagement datasets", () => {
  const up = (id: string, code: string, sha: string | null) =>
    ({ id, template_code: code, dataset_sha256: sha }) as EngagementUpload;
  const uploads = [up("u3", "trial-balance", null), up("u2", "general-ledger", "x"), up("u1", "trial-balance", "y")];
  it("picks the latest ingested dataset and GL run", () => {
    expect(latestDataset(uploads, "trial-balance")?.id).toBe("u1");
    const runs = [{ id: "r2", upload_id: "u9" }, { id: "r1", upload_id: "u2" }] as EngagementRun[];
    expect(latestGlRun(runs, uploads)?.id).toBe("r1");
  });
});

describe("niceMax", () => {
  it("rounds up to a readable axis bound", () => {
    expect(niceMax(1_750_000_000)).toBe(2_000_000_000);
    expect(niceMax(2_862_300_000)).toBe(3_000_000_000);
    expect(niceMax(7)).toBe(8);
    expect(niceMax(0)).toBe(1);
  });
});

describe("contra accounts", () => {
  it("parses and formats account categories", () => {
    const c = parseCategories("Kas: 1101, 1102\n\nAset tetap: 15\nkas: 1103");
    expect(c).toEqual({ kas: ["1101", "1102", "1103"], aset_tetap: ["15"] });
    expect(parseCategories(formatCategories(c))).toEqual(c);
    expect(() => parseCategories("laba: 3")).toThrow();
    expect(() => parseCategories("kas")).toThrow();
  });

  it("lists the counterparts of an account per side, largest first", () => {
    const p = (debit_account: string, credit_account: string, amount: number) =>
      ({ debit_account, credit_account, amount, debit_name: null, credit_name: null }) as ContraPair;
    const pairs = [p("1101", "4101", 1), p("1201", "4101", 5), p("4101", "1101", 2)];
    expect(accountsOf(pairs).map((a) => a.account)).toEqual(["1101", "1201", "4101"]);
    const s = contraOf(pairs, "4101");
    expect(s.debit.map((x) => x.credit_account)).toEqual(["1101"]);
    expect(s.credit.map((x) => x.debit_account)).toEqual(["1201", "1101"]);
  });
});
