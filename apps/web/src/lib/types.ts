// Shapes from docs/API.md (frozen contract).

export type UploadStatus =
  | "uploaded"
  | "mapping"
  | "validating"
  | "ingested"
  | "processing"
  | "done"
  | "failed";

export type RunStatus = "queued" | "running" | "done" | "failed";

export type Severity = "error" | "warning" | "info" | string;

export type Transform = Record<string, unknown>;

export interface TestInfo {
  code: string;
  required_roles: string[];
}

export interface TemplateSummary {
  id: string;
  code: string;
  version: number;
  name: string;
  description: string;
  field_count: number;
}

export interface TemplateField {
  key: string;
  label: string;
  data_type: "date" | "number" | "currency" | "text" | "bool";
  required: boolean;
  unique: boolean;
  rules: Record<string, unknown>;
  guidance: string;
  example: string;
}

export interface Template {
  id: string;
  code: string;
  version: number;
  name: string;
  description: string;
  roles: Record<string, string>;
  default_tests: string[];
  cross_rules: Record<string, unknown>[];
  fields: TemplateField[];
}

export interface UploadSummary {
  id: string;
  filename: string;
  template_id: string;
  source_kind: "template" | "raw";
  status: UploadStatus;
  file_sha256: string;
  dataset_sha256: string | null;
  row_count: number | null;
  created_at: string;
}

export interface Suggestion {
  source_column: string | null;
  target_field: string;
  confidence: number;
  transform: Transform;
}

export interface MappingRule {
  source_column: string | null;
  target_field: string;
  transform: Transform;
}

export interface MappingProfile {
  id: string;
  confirmed_by: string;
  created_at: string;
  rules: MappingRule[];
}

export interface ValidationIssue {
  row_index: number | null;
  field: string | null;
  severity: Severity;
  message: string;
}

export interface ValidationSummary {
  attempt: number;
  errors: number;
  warnings: number;
  infos: number;
  issues: ValidationIssue[];
}

export interface Upload extends UploadSummary {
  file_size: number;
  error: string | null;
  updated_at: string;
  headers: string[];
  sample_rows: Record<string, string | null>[];
  suggestions: Suggestion[];
  profile: MappingProfile | null;
  mapping: MappingProfile | null;
  validation: ValidationSummary | null;
}

export interface MappingResult {
  status: UploadStatus;
  mapping_profile_id: string;
  dataset_sha256: string | null;
  row_count: number | null;
  validation: ValidationSummary;
}

export interface RowsResponse {
  total: number;
  rows: { row_index: number; data: Record<string, unknown> }[];
}

export interface AuditEnqueued {
  run_id: string;
  status: string;
}

export interface RunSummary {
  id: string;
  upload_id: string;
  status: RunStatus;
  test_codes: string[];
  created_at: string;
  finished_at: string | null;
  finding_count: number;
}

export interface TestSummary {
  test_code: string;
  count: number;
  by_severity: Record<string, number>;
}

export interface Run {
  id: string;
  upload_id: string;
  status: RunStatus;
  test_codes: string[];
  params: Record<string, unknown>;
  roles: Record<string, string>;
  dataset_sha256: string | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  summary: TestSummary[];
}

export interface Finding {
  id: number | string;
  test_code: string;
  severity: Severity;
  summary: string;
  row_refs: number[];
  data: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogEntry {
  id: number | string;
  action: string;
  actor: string | null;
  upload_id: string | null;
  run_id: string | null;
  params: unknown;
  result: unknown;
  created_at: string;
}
