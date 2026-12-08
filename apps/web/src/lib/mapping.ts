import type { JournalOption, MappingRule, TemplateField, Upload } from "./types";

/** One editable row of the mapping-confirm table. */
export interface MappingRow {
  target_field: string;
  /** Selected source column; null = not mapped (direct rows) / always null for derived rows. */
  source_column: string | null;
  /** Transform as JSON text, edited by the user. */
  transformText: string;
  confidence: number | null;
  /** Derived rule: built from several columns (source_column null in the contract). */
  derived: boolean;
}

function toText(t: unknown): string {
  return t && typeof t === "object" && Object.keys(t).length ? JSON.stringify(t) : "";
}

/**
 * Initial mapping rows. Source priority: confirmed mapping > saved profile > detector suggestions.
 * Every template field gets one direct row (unmapped if nothing matches), in template order;
 * rules with source_column null are added as derived rows right after their field.
 */
export function initialRows(fields: TemplateField[], upload: Upload): MappingRow[] {
  const rules: (MappingRule & { confidence?: number })[] =
    upload.mapping?.rules ?? upload.profile?.rules ?? upload.suggestions;

  const rows: MappingRow[] = [];
  const known = new Set(fields.map((f) => f.key));
  const pushDerived = (target: string) => {
    for (const r of rules) {
      if (r.target_field === target && r.source_column === null) {
        rows.push({
          target_field: target,
          source_column: null,
          transformText: toText(r.transform),
          confidence: r.confidence ?? null,
          derived: true,
        });
      }
    }
  };

  for (const f of fields) {
    const direct = rules.find((r) => r.target_field === f.key && r.source_column !== null);
    rows.push({
      target_field: f.key,
      source_column: direct?.source_column ?? null,
      transformText: direct ? toText(direct.transform) : "",
      confidence: direct?.confidence ?? null,
      derived: false,
    });
    pushDerived(f.key);
  }
  // Derived rules targeting something outside the template (kept visible so the user sees them).
  for (const target of new Set(rules.map((r) => r.target_field))) {
    if (!known.has(target)) pushDerived(target);
  }
  return rows;
}

/** Replace whatever fills the rule's target field by this rule (row order is kept). */
export function applyRule(rows: MappingRow[], rule: MappingRule): MappingRow[] {
  const filled = {
    source_column: rule.source_column,
    transformText: toText(rule.transform),
    confidence: null,
  };
  return rows
    .filter((r) => r.target_field !== rule.target_field || !r.derived)
    .flatMap((r) => {
      if (r.target_field !== rule.target_field) return [r];
      if (rule.source_column !== null) return [{ ...r, ...filled }];
      return [
        { ...r, source_column: null, transformText: "", confidence: null },
        { ...r, ...filled, derived: true },
      ];
    });
}

/**
 * Assemble the POST /uploads/{id}/mapping rules from the table rows.
 * - direct rows without a source column are skipped (field not mapped);
 * - derived rows with an empty transform are skipped (user removed them);
 * - a direct row with an empty transform defaults to `{"kind": "rename"}`.
 * Throws `"<field>: ..."` if a transform is not a JSON object.
 */
export function buildRules(rows: MappingRow[]): MappingRule[] {
  const out: MappingRule[] = [];
  for (const row of rows) {
    const text = row.transformText.trim();
    if (row.derived ? !text : row.source_column === null) continue;
    let transform: Record<string, unknown> = { kind: "rename" };
    if (text) {
      let parsed: unknown;
      try {
        parsed = JSON.parse(text);
      } catch {
        throw new Error(`${row.target_field}: transform is not valid JSON`);
      }
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error(`${row.target_field}: transform must be a JSON object`);
      }
      transform = parsed as Record<string, unknown>;
    }
    out.push({
      source_column: row.derived ? null : row.source_column,
      target_field: row.target_field,
      transform,
    });
  }
  return out;
}

/** JSON with sorted keys: rules read back from the database have another key order. */
function canonical(v: unknown): string {
  return JSON.stringify(v, (_, x) =>
    x && typeof x === "object" && !Array.isArray(x)
      ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : 1)))
      : x,
  );
}

/** The journal option the table currently holds; null = another (or no) way to fill journal_no. */
export function activeOption(rows: MappingRow[], options: JournalOption[]): JournalOption | null {
  let rules: MappingRule[];
  try {
    rules = buildRules(rows.filter((r) => r.target_field === "journal_no"));
  } catch {
    return null; // JSON being edited
  }
  if (rules.length !== 1) return null;
  return options.find((o) => canonical(o.rule) === canonical(rules[0])) ?? null;
}

/** Clearly worse than the suggested (first) option: the grouping probably does not fit the file.
 * Same rule as is_poor in audit_engine/mapping/journal_options.py (the API enforces it). */
export function isPoorOption(option: JournalOption | null, options: JournalOption[]): boolean {
  return option !== null && option.unbalanced > 2 * options[0].unbalanced + 10;
}
