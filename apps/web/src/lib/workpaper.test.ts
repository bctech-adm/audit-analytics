import { describe, expect, it } from "vitest";
import { attributeResult, canCloseNote, parseAmount, resultStatus, roleCanSign } from "./workpaper";

describe("attributeResult", () => {
  it("mirrors the KKP formula", () => {
    expect(attributeResult({ A: "✓", B: "✗" })).toBe("Pengecualian");
    expect(attributeResult({ A: "✓", B: "✓", C: "✓", D: "N/A", E: "✓" })).toBe("Memuaskan");
    expect(attributeResult({ A: "✓" })).toBe("Belum selesai");
    expect(attributeResult(undefined)).toBe("Belum selesai");
    expect(resultStatus("Pengecualian")).toBe("critical");
  });
});

describe("parseAmount", () => {
  it("parses Indonesian-formatted amounts", () => {
    expect(parseAmount("1.750.000.000")).toBe(1750000000);
    expect(parseAmount("(35.000.000)")).toBe(-35000000);
    expect(parseAmount("-210000000")).toBe(-210000000);
    expect(parseAmount(" ")).toBeNull();
  });
});

describe("roleCanSign", () => {
  it("follows the minimum role per sign-off column; admins never sign", () => {
    expect(roleCanSign("staff", "staff")).toBe(true);
    expect(roleCanSign("staff", "senior")).toBe(false);
    expect(roleCanSign("partner", "manager")).toBe(true);
    expect(roleCanSign("manager", "partner")).toBe(false);
    expect(roleCanSign("admin", "staff")).toBe(false);
    expect(roleCanSign(undefined, "staff")).toBe(false);
  });
});

describe("canCloseNote", () => {
  it("allows the opener or a manager/partner", () => {
    expect(canCloseNote("u1", { id: "u1", role: "senior" })).toBe(true);
    expect(canCloseNote("u1", { id: "u2", role: "staff" })).toBe(false);
    expect(canCloseNote("u1", { id: "u2", role: "manager" })).toBe(true);
    expect(canCloseNote("u1", null)).toBe(false);
  });
});
