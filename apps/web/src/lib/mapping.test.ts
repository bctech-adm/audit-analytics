import { describe, expect, it } from "vitest";
import { activeOption, applyRule, buildRules, initialRows, isPoorOption, type MappingRow } from "./mapping";
import type { JournalOption, TemplateField, Upload } from "./types";

const field = (key: string): TemplateField => ({
  key,
  label: key,
  data_type: "text",
  required: false,
  unique: false,
  rules: {},
  guidance: "",
  example: "",
});
const fields = ["transaction_date", "description", "amount"].map(field);

const upload = (over: Partial<Upload>): Upload =>
  ({
    headers: ["Tanggal", "Keterangan", "Debit", "Kredit"],
    suggestions: [],
    profile: null,
    mapping: null,
    ...over,
  }) as Upload;

describe("initialRows", () => {
  it("prefills from suggestions, one row per field, derived rows after their field", () => {
    const rows = initialRows(
      fields,
      upload({
        suggestions: [
          { source_column: "Tanggal", target_field: "transaction_date", confidence: 0.95, transform: { kind: "date", format: "%d/%m/%Y" } },
          { source_column: null, target_field: "amount", confidence: 0.8, transform: { kind: "debit_credit_amount", debit: "Debit", credit: "Kredit" } },
        ],
      }),
    );
    expect(rows.map((r) => [r.target_field, r.source_column, r.derived])).toEqual([
      ["transaction_date", "Tanggal", false],
      ["description", null, false],
      ["amount", null, false],
      ["amount", null, true],
    ]);
    expect(rows[0].transformText).toBe('{"kind":"date","format":"%d/%m/%Y"}');
    expect(rows[0].confidence).toBe(0.95);
  });

  it("prefers the saved profile over suggestions", () => {
    const rows = initialRows(
      fields,
      upload({
        suggestions: [{ source_column: "Keterangan", target_field: "description", confidence: 0.5, transform: {} }],
        profile: {
          id: "p1",
          confirmed_by: "a@b.c",
          created_at: "",
          rules: [{ source_column: "Keterangan", target_field: "description", transform: { kind: "rename" } }],
        },
      }),
    );
    expect(rows[1]).toMatchObject({ source_column: "Keterangan", transformText: '{"kind":"rename"}', confidence: null });
  });
});

describe("buildRules", () => {
  const row = (over: Partial<MappingRow>): MappingRow => ({
    target_field: "f",
    source_column: null,
    transformText: "",
    confidence: null,
    derived: false,
    ...over,
  });

  it("skips unmapped fields and empty derived rules, defaults transform to rename", () => {
    expect(
      buildRules([
        row({ target_field: "a", source_column: "A" }),
        row({ target_field: "b" }),
        row({ target_field: "c", derived: true }),
        row({ target_field: "d", derived: true, transformText: '{"kind":"debit_credit_amount"}' }),
      ]),
    ).toEqual([
      { source_column: "A", target_field: "a", transform: { kind: "rename" } },
      { source_column: null, target_field: "d", transform: { kind: "debit_credit_amount" } },
    ]);
  });

  it("rejects invalid or non-object transforms with the field name", () => {
    expect(() => buildRules([row({ target_field: "amount", source_column: "X", transformText: "{bad" })])).toThrow(
      "amount: transform is not valid JSON",
    );
    expect(() => buildRules([row({ target_field: "amount", source_column: "X", transformText: "[1]" })])).toThrow(
      "amount: transform must be a JSON object",
    );
  });
});

describe("applyRule", () => {
  const rows = initialRows(
    fields,
    upload({
      suggestions: [
        { source_column: "Keterangan", target_field: "description", confidence: 0.9, transform: { kind: "rename" } },
      ],
    }),
  );
  const transform = { kind: "journal_key", method: "group" };

  it("replaces a mapped column by a derived rule, and is idempotent", () => {
    const rule = { source_column: null, target_field: "description", transform };
    const once = applyRule(rows, rule);
    expect(buildRules(once)).toEqual([rule]);
    expect(applyRule(once, rule)).toEqual(once);
  });

  it("keeps a source column when the rule has one", () => {
    const rule = { source_column: "Keterangan", target_field: "description", transform };
    expect(buildRules(applyRule(rows, rule))).toEqual([rule]);
  });
});

describe("journal options", () => {
  const option = (method: JournalOption["method"], unbalanced: number): JournalOption => ({
    method,
    rule: {
      source_column: null,
      target_field: "journal_no",
      transform: { kind: "journal_key", method, date: "Tanggal" },
    },
    journals: 100,
    merged: 0,
    unbalanced,
    unbalanced_lines: unbalanced,
  });
  const options = [option("group_match", 2), option("group", 14), option("balance_run", 8024)];
  const rows = initialRows([field("journal_no")], upload({}));

  it("recognises the option in use, whatever the key order", () => {
    expect(activeOption(rows, options)).toBeNull();
    expect(activeOption(applyRule(rows, options[2].rule), options)).toBe(options[2]);
    const transform = { date: "Tanggal", method: "group", kind: "journal_key" };
    const saved = applyRule(rows, { ...options[1].rule, transform });
    expect(activeOption(saved, options)).toBe(options[1]);
    const edited = applyRule(rows, { ...options[1].rule, transform: { ...transform, date: "X" } });
    expect(activeOption(edited, options)).toBeNull();
  });

  it("flags an option that is much worse than the suggested one", () => {
    expect(options.map((o) => isPoorOption(o, options))).toEqual([false, false, true]);
    expect(isPoorOption(null, options)).toBe(false);
  });
});
