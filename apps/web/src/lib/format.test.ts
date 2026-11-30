import { describe, expect, it } from "vitest";
import { barPercent, canRunAudit, columnsOf, countBySeverity } from "./format";

describe("countBySeverity", () => {
  it("counts per severity", () => {
    expect(
      countBySeverity([{ severity: "error" }, { severity: "warning" }, { severity: "error" }]),
    ).toEqual({ error: 2, warning: 1 });
    expect(countBySeverity([])).toEqual({});
  });
});

describe("barPercent", () => {
  it("scales to the max and guards zero", () => {
    expect(barPercent(5, 10)).toBe(50);
    expect(barPercent(10, 10)).toBe(100);
    expect(barPercent(1, 3)).toBe(33.3);
    expect(barPercent(0, 0)).toBe(0);
  });
});

describe("columnsOf", () => {
  it("returns the union of keys in first-seen order", () => {
    expect(columnsOf([{ a: 1, b: 2 }, { b: 3, c: 4 }])).toEqual(["a", "b", "c"]);
  });
});

describe("canRunAudit", () => {
  it("follows the contract status rules", () => {
    expect(canRunAudit("ingested", "h")).toBe(true);
    expect(canRunAudit("done", "h")).toBe(true);
    expect(canRunAudit("failed", "h")).toBe(true);
    expect(canRunAudit("failed", null)).toBe(false);
    expect(canRunAudit("mapping", null)).toBe(false);
  });
});
