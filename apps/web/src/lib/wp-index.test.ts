import { describe, expect, it } from "vitest";
import { refHref, signText } from "./wp-index";

describe("refHref", () => {
  it("points each ref at the page that holds it", () => {
    expect(refHref("e1", "JE-4")).toBe("/engagements/e1/kertas-kerja");
    expect(refHref("e1", "JE-3B")).toBe("/engagements/e1");
    expect(refHref("e1", "RR")).toBe("/engagements/e1/risiko");
    expect(refHref("e1", "unknown")).toBe("/engagements/e1");
  });
});

describe("signText", () => {
  it("shows name, date, slot and stale flag", () => {
    expect(signText(null)).toBe("—");
    expect(signText({ name: "Ani", date: "2026-12-01", slot: "prepared", stale: false })).toBe(
      "Ani · 2026-12-01 (prepared)",
    );
    expect(signText({ name: "Budi", date: null, slot: "manager", stale: true })).toBe(
      "Budi (manager, kedaluwarsa)",
    );
    expect(signText({ name: "user", date: "2026-12-08", slot: null, stale: false })).toBe(
      "user · 2026-12-08",
    );
  });
});
