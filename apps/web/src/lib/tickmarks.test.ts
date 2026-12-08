import { describe, expect, it } from "vitest";
import { linksOf, marksOf, parseTarget, targetHref, targetLabel, targetTab } from "./tickmarks";
import type { Workpaper } from "./types";

const wp = {
  entries: {
    tickmark: [{ ref: "finding:1", data: { symbols: ["✓", "Σ"], note: "cek" } }],
    xref: [
      { ref: "1", data: { from_ref: "je_test:GJ-1", to_ref: "finding:1" } },
      { ref: "2", data: { from_ref: "finding:1", to_ref: "fs_line:kas_setara_kas" } },
    ],
  },
  backlinks: { "finding:1": ["je_test:GJ-1"] },
} as unknown as Workpaper;

describe("targets", () => {
  it("parses, labels and links kind:ref targets", () => {
    expect(parseTarget("je_test:GJ-1")).toEqual({ kind: "je_test", ref: "GJ-1" });
    expect(parseTarget("raw_row:1")).toBeNull();
    expect(parseTarget("finding:")).toBeNull();
    expect(targetLabel("adjustment:AJE-1")).toBe("Penyesuaian AJE-1");
    expect(targetHref("e1", "finding:1")).toBe("/engagements/e1/kertas-kerja#finding%3A1");
    expect(targetHref("e1", "fs_line:kas_setara_kas")).toBe("/engagements/e1/lead-sheet#fs_line%3Akas_setara_kas");
    expect(targetTab("topside:TS-1")).toBe("je5");
    expect(targetTab("adjustment:AJE-1")).toBeNull();
  });
});

describe("marks and links", () => {
  it("finds marks, outgoing refs and backlinks of a target", () => {
    expect(marksOf(wp, "finding:1")?.symbols).toEqual(["✓", "Σ"]);
    expect(marksOf(wp, "finding:2")).toBeNull();
    expect(linksOf(wp, "finding:1")).toEqual({ out: [{ ref: "2", to: "fs_line:kas_setara_kas" }], back: ["je_test:GJ-1"] });
    expect(linksOf(wp, "topside:X")).toEqual({ out: [], back: [] });
  });
});
