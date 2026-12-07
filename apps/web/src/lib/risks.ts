// C3 risk register helpers (mirror audit_engine.reports.risk_register.result_text).
import type { ResponseRef, ResponseResult, RiskInput } from "./types";

export const EMPTY_RISK: RiskInput = {
  fs_line: "",
  assertion: "",
  description: "",
  inherent: "medium",
  control: "medium",
  significant: false,
  fraud: false,
  response_refs: [],
};

export function resultText(r: ResponseRef & { result: ResponseResult | null }): string {
  if (r.kind === "kkp") return "Lihat KKP";
  if (!r.result) return "Belum dijalankan";
  if (r.result.status !== "done") return `Run ${r.result.status}`;
  const text = `${r.result.findings} temuan (run ${r.result.run_id.slice(0, 8)})`;
  return r.result.summary ? `${text}: ${r.result.summary}` : text;
}

/** "kind:ref" key used by the response picker. */
export function refKey(r: ResponseRef): string {
  return `${r.kind}:${r.ref}`;
}

export function parseRefKey(key: string): ResponseRef {
  const i = key.indexOf(":");
  return { kind: key.slice(0, i) as ResponseRef["kind"], ref: key.slice(i + 1) };
}
