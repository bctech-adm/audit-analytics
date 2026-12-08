import { describe, expect, it } from "vitest";
import {
  applyFilter,
  attention,
  coverage,
  flaggedByMonth,
  HEAT_STEPS,
  heatmap,
  heatStep,
  NO_FILTER,
  sortJournals,
  topAccounts,
  type Journal,
} from "./dashboard";
import type { Overview } from "./types";

const j = (no: string, date: string, criteria: string[], value: number, dr = "1101", cr = "4101"): Journal => ({
  kind: "journal",
  journal_no: no,
  posting_date: date,
  criteria,
  criteria_count: criteria.length,
  debit_total: value,
  debit_accounts: [dr],
  credit_accounts: [cr],
  created_by: null,
  approved_by: null,
  description: `Ket ${no}`,
  source: null,
  row_refs: [],
});
const all = [
  j("A", "2024-01-05", ["K4"], 10),
  j("B", "2024-01-20", ["K4", "K5"], 30, "2101"),
  j("C", "2024-03-02", ["K5"], 20),
];
const nos = (x: Journal[]) => x.map((i) => i.journal_no).join("");

describe("journal filters", () => {
  it("combines all filters", () => {
    expect(nos(applyFilter(all, NO_FILTER))).toBe("ABC");
    expect(nos(applyFilter(all, { ...NO_FILTER, month: "2024-01" }))).toBe("AB");
    expect(nos(applyFilter(all, { ...NO_FILTER, month: "2024-01", criterion: "K5" }))).toBe("B");
    expect(nos(applyFilter(all, { ...NO_FILTER, account: "2101" }))).toBe("B");
    expect(nos(applyFilter(all, { ...NO_FILTER, minCriteria: 2 }))).toBe("B");
    expect(nos(applyFilter(all, { ...NO_FILTER, text: " ket c " }))).toBe("C");
  });

  it("sorts without changing the input", () => {
    expect(nos(sortJournals(all, "debit_total", true))).toBe("BCA");
    expect(nos(sortJournals(all, "posting_date", false))).toBe("ABC");
    expect(nos(all)).toBe("ABC");
  });
});

describe("aggregates", () => {
  it("counts journals per criterion and month", () => {
    const cells = heatmap(all, ["K4", "K5"], ["2024-01", "2024-02", "2024-03"]);
    expect(cells.map((r) => r.map((c) => c.count))).toEqual([
      [2, 0, 0],
      [1, 0, 1],
    ]);
    expect(cells[0][0].value).toBe(40);
    expect(flaggedByMonth(all).get("2024-01")).toBe(2);
  });

  it("keeps heat steps within the scale", () => {
    expect([0, 1, 100].map((n) => heatStep(n, 100))).toEqual([0, 1, HEAT_STEPS]);
    expect(heatStep(0, 0)).toBe(0);
  });

  it("ranks accounts by number of journals", () => {
    expect(topAccounts(all, 2)).toEqual([
      { account: "4101", count: 3 },
      { account: "1101", count: 2 },
    ]);
  });
});

describe("attention", () => {
  it("lists facts of the run, most severe first", () => {
    const ov = {
      summaries: {
        je_balance: { severity: "error", summary: "", data: { unbalanced_count: 2, derived_journal_count: 5 } },
        je_risk_screening: {
          severity: "info",
          summary: "",
          data: {
            priority_journals: 3,
            priority_min_criteria: 2,
            criteria: [
              { code: "K1", used: false, untestable: "kolom kosong" },
              { code: "K4", used: true, untestable: null },
            ],
          },
        },
      },
    } as unknown as Overview;
    const items = attention(ov);
    expect(items.map((i) => i.level)).toEqual(["critical", "warning", "none", "none", "none"]);
    expect(items[0].title).toBe("2 jurnal tidak seimbang");
    expect(items[2].title).toBe("K1 tidak dapat diuji");
    expect(coverage(ov)).toEqual({ tested: 1, total: 2 });
  });
});
