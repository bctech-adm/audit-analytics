import { describe, expect, it } from "vitest";
import { countByStage, daysText, isUrgent, signoffText } from "./portfolio";
import type { PortfolioRow } from "./types";

const row = (over: Partial<PortfolioRow> = {}): PortfolioRow => ({
  engagement_id: "e1", client_name: "PT A", period_end: "2026-12-31", stage: "response",
  report_date: null, locked_at: null, papers_total: 16, papers_done: 4, papers_in_progress: 2,
  open_notes: 1, signoff_level: 2, signoff_levels: 3, days_to_report: null, ...over,
});

describe("portfolio helpers", () => {
  it("formats days to the report date", () => {
    expect(daysText(null)).toBe("—");
    expect(daysText(0)).toBe("Hari ini");
    expect(daysText(12)).toBe("12 hari lagi");
    expect(daysText(-3)).toBe("Lewat 3 hari");
  });

  it("labels the sign-off level", () => {
    expect(signoffText(row())).toBe("Direviu (2/3)");
    expect(signoffText(row({ signoff_level: 0 }))).toBe("Belum diparaf (0/3)");
  });

  it("flags due or overdue engagements unless archived", () => {
    expect(isUrgent(row())).toBe(false);
    expect(isUrgent(row({ days_to_report: 14 }))).toBe(true);
    expect(isUrgent(row({ days_to_report: -1, stage: "archived" }))).toBe(false);
    expect(isUrgent(row({ days_to_report: 30 }))).toBe(false);
  });

  it("counts engagements per stage in stage order", () => {
    const c = countByStage([row(), row({ stage: "planning" }), row()]);
    expect(c.map(([s]) => s)).toEqual(
      ["acceptance", "planning", "risk", "response", "reporting", "archived"],
    );
    expect(c.find(([s]) => s === "response")?.[2]).toBe(2);
    expect(c.find(([s]) => s === "acceptance")?.[2]).toBe(0);
  });
});
