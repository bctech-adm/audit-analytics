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
  engagement_id?: string | null;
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

export type SkipRule =
  | { kind: "repeated_header" }
  | { kind: "blank"; columns: string[] }
  | { kind: "total"; blank_column: string }
  | { kind: "text_only"; date_column: string; columns: string[] };

export interface FileLayout {
  sheet: string;
  delimiter: string | null;
  header_row: number;
  skip: SkipRule[];
  fill_down: string[];
}

/** POST /uploads/{id}/layout body; omitted header_row/skip are detected by the server. */
export interface LayoutChange {
  sheet: string;
  header_row?: number;
  skip?: SkipRule[];
  fill_down?: string[];
}

export interface FilePreview {
  sheets: string[];
  rows: (string | null)[][];
  kept_rows: number;
  excluded: {
    count: number;
    by_reason: Record<string, number>;
    rows: { row: number; reason: SkipRule["kind"]; cells: (string | null)[] }[];
  };
}

/** A ready rule for journal_no when the file has no (complete) journal number. */
export interface JournalOption {
  method: "group" | "group_match" | "balance_run";
  rule: MappingRule;
  journals: number;
  merged: number;
  unbalanced: number;
  unbalanced_lines: number;
}

export interface Upload extends UploadSummary {
  layout: FileLayout | null;
  file_preview: FilePreview;
  journal_options: JournalOption[];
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

// --- Engagements & JE testing (docs/API.md "Engagements") ---

export interface AccountPair {
  debit_prefix: string;
  credit_prefix: string;
  label?: string;
}

export interface ScreeningParams {
  revenue_prefixes: string[];
  estimate_prefixes: string[];
  window_start: string | null;
  window_end: string | null;
  unusual_users: string[];
  round_multiple: number | null;
  performance_materiality: number | null;
  manual_values: string[];
  account_pairs: AccountPair[];
  contra_max_journals: number | null;
  contra_max_share: number;
  account_categories: Record<string, string[]>;
  account_map?: Record<string, string>;
  priority_min_criteria: number;
}

export interface Engagement {
  id: string;
  client_name: string;
  period_start: string;
  period_end: string;
  balance_date: string;
  overall_materiality: string | number | null;
  performance_materiality: string | number | null;
  screening_params: Partial<ScreeningParams>;
  effective_screening_params?: ScreeningParams;
  stage: Stage;
  created_at: string;
  updated_at: string;
  locked_at: string | null;
  locked_by: string | null;
  archive_sha256: string | null;
  archive_size: number | null;
  report_date: string | null;
}

export interface EngagementUpload {
  id: string;
  filename: string;
  template_code: string;
  template_name: string;
  status: UploadStatus;
  row_count: number | null;
  file_sha256: string;
  dataset_sha256: string | null;
  created_at: string;
}

export interface EngagementRun {
  id: string;
  upload_id: string;
  status: RunStatus;
  test_codes: string[];
  params: Record<string, unknown>;
  datasets: Record<string, { upload_id: string; dataset_sha256: string }>;
  dataset_sha256: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface MonthPoint {
  month: string;
  debit: number;
  lines: number;
  journals: number;
}

export interface BalanceSummary {
  kind: "summary";
  total_debit: number;
  total_credit: number;
  difference: number;
  row_count: number;
  journal_count: number;
  unbalanced_count: number;
  derived_journal_count?: number; // absent in runs from before derived journal numbers
  first_posting: string | null;
  last_posting: string | null;
  monthly: MonthPoint[];
}

export interface CriterionResult {
  code: string;
  label: string;
  used: boolean;
  untestable?: string | null; // reason; absent in older runs
  journal_count: number;
  line_value: number;
}

export interface ScreeningSummary {
  kind: "summary";
  journal_count: number;
  flagged_journals: number;
  priority_journals: number;
  priority_min_criteria: number;
  criteria: CriterionResult[];
}

export interface RollforwardSummary {
  kind: "summary";
  account_count: number;
  exception_count: number;
  opening: number;
  debit: number;
  credit: number;
  computed_closing: number;
  tb_closing: number;
  difference: number;
}

export interface GlBalanceSummary {
  kind: "summary";
  untestable: string | null; // reason; the counts are absent then
  account_count?: number;
  break_count?: number;
  reordered_count?: number;
  conflict_count?: number;
}

export interface GlBalanceRow {
  kind: "gl_balance";
  accounts: string[];
  account_name: string;
  status: "ok" | "reordered" | "break";
  lines: number;
  opening: number | null; // null: equal to closing, order lost
  debit: number;
  credit: number;
  closing: number | null;
  break_count: number;
}

export interface ContraSummary {
  kind: "summary";
  journal_count: number;
  pair_count: number;
  anomaly_count: number;
  uncertain_pair_count: number;
  unjudged_pair_count: number;
  no_contra_journals: number;
  derived_journal_count: number;
  rarity_used: boolean;
  rules_used: boolean;
  rules_apply: boolean;
  rule_set?: string; // absent in runs before the account map
  account_count?: number;
  unmapped_account_count?: number;
  unmapped_value_share?: number;
  untestable: string | null;
}

export interface ContraPair {
  kind: "contra_pair";
  debit_account: string;
  debit_name: string | null;
  credit_account: string;
  credit_name: string | null;
  journal_count: number;
  uncertain_count: number;
  amount: number;
  debit_share: number;
  credit_share: number;
  judgeable: boolean;
  anomaly: boolean;
  reasons: string[];
  top_journals: {
    journal_no: string;
    posting_date: string;
    amount: number;
    certain: boolean;
    row_refs: number[];
  }[];
}

export interface SummaryFinding<T> {
  test_code: string;
  severity: Severity;
  summary: string;
  data: T;
}

export interface Overview {
  engagement: Engagement;
  uploads: EngagementUpload[];
  runs: EngagementRun[];
  latest_run: EngagementRun | null;
  summaries: {
    je_balance?: SummaryFinding<BalanceSummary>;
    je_risk_screening?: SummaryFinding<ScreeningSummary>;
    tb_rollforward?: SummaryFinding<RollforwardSummary>;
    contra_accounts?: SummaryFinding<ContraSummary>;
    gl_running_balance?: SummaryFinding<GlBalanceSummary>;
  };
  risks: { total: number; unanswered: string[] };
}

export interface JournalHit {
  kind: "journal";
  journal_no: string;
  posting_date: string;
  criteria: string[];
  criteria_count: number;
  debit_total: number;
  debit_accounts: string[];
  credit_accounts: string[];
  created_by: string | null;
  approved_by: string | null;
  description: string | null;
  source: string | null;
}

export interface RollforwardRow {
  kind: "rollforward";
  account: string;
  account_name: string | null;
  opening: number;
  debit: number;
  credit: number;
  computed_closing: number;
  tb_closing: number | null;
  difference: number;
  in_tb: boolean;
}

// --- Working paper (docs/API.md "Working paper") ---

export type Tick = "✓" | "✗" | "N/A" | null;
export type Attributes = Partial<Record<"A" | "B" | "C" | "D" | "E", Tick>>;
export type WpKind =
  | "memo"
  | "je1"
  | "je_test"
  | "topside"
  | "finding"
  | "signoff"
  | "review_note"
  | "adjustment"
  | "checklist"
  | "tickmark_legend"
  | "tickmark"
  | "xref";

export interface WpEntry<T = Record<string, unknown>> {
  id: number;
  kind: WpKind;
  ref: string;
  data: T;
  author: string;
  created_at: string;
  result?: string;
  stale?: boolean;
  thread?: WpEntry<T>[];
}

export interface MemoData {
  risk_ref?: string;
  scope?: string;
  system?: string;
  extraction?: string;
  analytics_tool?: string;
  approach?: string;
  conclusion?: string;
  profit_per_tb?: number | null;
  topside_net?: number | null;
  profit_per_fs?: number | null;
}

/** JE-1 process understanding for one fixed aspect (ref = aspect number). */
export interface Je1Data {
  description: string;
  evidence: (typeof JE1_EVIDENCE)[number] | null;
  interviewee: string;
  weakness: "Ya" | "Tidak" | null;
  wp_ref: string;
}

export const JE1_EVIDENCE = ["Inquiry", "Inspeksi", "Observasi", "Kombinasi"] as const;

export interface JeTestData {
  attributes: Attributes;
  reversal?: "Ya" | "Tidak" | null;
  documents?: string;
  wp_ref?: string;
  finding_ref?: string;
  deleted?: boolean;
  snapshot?: {
    run_id: string;
    value: number;
    posting_date: string;
    criteria: string[];
  };
}

export interface TopsideData {
  type: string;
  description?: string;
  debit_account?: string;
  credit_account?: string;
  amount?: number | null;
  made_by?: string;
  approved_by?: string;
  attributes: Attributes;
  notes?: string;
  finding_ref?: string;
  deleted?: boolean;
}

export interface FindingData {
  journal_ref?: string;
  source: "JE-4" | "JE-5" | "Lainnya";
  description: string;
  category: string;
  misstatement?: number | null;
  assertions?: string;
  follow_up?: string;
  communicated_via?: string | null;
  management_response?: string;
  status: "Terbuka" | "Selesai";
  deleted?: boolean;
}

export interface SignoffData {
  name: string;
  date: string;
  level?: "prepared" | "reviewed" | "approved";
  role?: string;
  user_id?: string;
  state_hash?: string;
}

export type NoteTarget = "je0" | "je1" | "je4" | "je5" | "je6" | "paraf";

export interface ReviewNoteData {
  target_ref: NoteTarget;
  text: string;
  status: "open" | "answered" | "closed";
  opened_by?: string;
}

export type AdjustmentType = "AJE" | "RJE" | "PAJE";

export interface AdjustmentLine {
  account: string;
  debit: number;
  credit: number;
}

export interface AdjustmentData {
  type: AdjustmentType;
  lines: AdjustmentLine[];
  reason: string;
  finding_ref?: string;
  deleted?: boolean;
  tb_upload_id?: string;
}

export interface AdjustedTbRow {
  account: string;
  name: string | null;
  unadjusted: number;
  aje: number;
  rje: number;
  adjusted: number;
  paje: number;
}

export interface AdjustedTb {
  tb_upload_id: string | null;
  tb_dataset_sha256: string | null;
  rows: AdjustedTbRow[];
  totals: Record<"unadjusted" | "aje" | "rje" | "adjusted" | "paje", number>;
  entries_on_other_tb: string[];
}

export type LeadSheetAmounts = Record<
  "py" | "unadjusted" | "aje" | "rje" | "audited" | "paje",
  number
>;

export interface LeadSheetRow extends LeadSheetAmounts {
  account: string;
  name: string | null;
  refs: string[];
}

export interface LeadSheets {
  lines: {
    code: string;
    name: string;
    section: string;
    accounts: LeadSheetRow[];
    totals: LeadSheetAmounts;
  }[];
  unmapped: LeadSheetRow[];
  totals: LeadSheetAmounts;
  tb_upload_id: string;
  tb_dataset_sha256: string;
  fs_line_set: string;
  entry_refs: string[];
  entries_on_other_tb: string[];
}

export interface FluctuationRow {
  current: number;
  py: number | null;
  change: number | null;
  change_pct: number | null;
  threshold: number | null;
  flagged: boolean;
  py_source: "tb_py" | "opening" | "none";
}

export interface FluctuationAccount extends FluctuationRow {
  account: string;
  name: string | null;
}

export interface AnalyticalReview {
  lines: (FluctuationRow & {
    code: string;
    name: string;
    section: string;
    accounts: FluctuationAccount[];
  })[];
  unmapped: FluctuationAccount[];
  ratios: {
    code: string;
    name: string;
    current: number | null;
    py: number | null;
  }[];
  flagged_count: number;
  params: {
    pm: number | null;
    k: number;
    pct: number;
    days: number;
    py_source: "tb_py" | "opening";
  };
  tb_upload_id: string;
  tb_dataset_sha256: string;
  py_upload_id: string | null;
  py_dataset_sha256: string | null;
  entry_refs: string[];
}

export type SadLevel = "below_pm" | "above_pm" | "above_om" | "no_materiality";

export interface SadItem {
  source: "PAJE" | "JE-6";
  ref: string;
  description: string;
  finding_ref: string;
  amount: number;
  profit: number | null;
  by_line: Record<string, number>;
  trivial: boolean;
  unmapped_accounts: string[];
}

export interface Sad {
  params: {
    om: number | null;
    pm: number | null;
    trivial_pct: number;
    trivial_threshold: number | null;
  };
  items: SadItem[];
  lines: {
    code: string;
    name: string;
    section: string;
    net: number;
    flagged: boolean;
  }[];
  unmapped_net: number;
  totals: {
    items: number;
    trivial: number;
    accumulated: number;
    profit: number;
    unallocated: number;
  };
  level: SadLevel;
  trivial_pct_source: "materiality" | "default";
  materiality_entry_id: number | null;
  tb_upload_id: string | null;
  tb_dataset_sha256: string | null;
  entry_refs: string[];
  finding_refs: string[];
}

export type Benchmark = "revenue" | "total_assets" | "profit_before_tax" | "equity";

export interface MaterialityData {
  benchmark: Benchmark;
  pct: number;
  pm_pct: number;
  trivial_pct: number;
  rationale: string;
  basis: number;
  om: number;
  pm: number;
  trivial: number;
  outside_typical: ("pct" | "pm_pct" | "trivial_pct")[];
  benchmarks: Record<Benchmark, number>;
  unmapped_accounts: string[];
  tb_upload_id: string;
  tb_dataset_sha256: string;
}

export interface Materiality {
  tb: {
    values: Record<Benchmark, number>;
    unmapped_accounts: string[];
    fs_map_confirmed: boolean;
    tb_upload_id: string;
    tb_dataset_sha256: string;
  } | null;
  benchmarks: { code: Benchmark; name: string; typical: [number, number] }[];
  pm_range: [number, number];
  trivial_range: [number, number];
  engagement: { om: number | null; pm: number | null };
  current: {
    id: number;
    data: MaterialityData;
    author: string | null;
    created_at: string;
  } | null;
  in_sync: boolean | null;
}

export interface WorkpaperSummary {
  je_tested: number;
  je_tested_value: number;
  je_exceptions: number;
  je_incomplete: number;
  topside_tested: number;
  topside_exceptions: number;
  findings: number;
  findings_open: number;
  misstatement_total: number;
  fraud_indications: number;
  notes_open: number;
  adjustments: Record<AdjustmentType, number>;
}

export interface Workpaper {
  entries: {
    memo: WpEntry<MemoData>[];
    je1: WpEntry<Je1Data>[];
    je_test: WpEntry<JeTestData>[];
    topside: WpEntry<TopsideData>[];
    finding: WpEntry<FindingData>[];
    signoff: WpEntry<SignoffData>[];
    review_note: WpEntry<ReviewNoteData>[];
    adjustment: WpEntry<AdjustmentData>[];
    tickmark: WpEntry<TickmarkData>[];
    xref: WpEntry<XrefData>[];
  };
  /** A3: engagement legend (defaults + added symbols) and target -> cross-refs pointing at it. */
  legend: LegendRow[];
  backlinks: Record<string, string[]>;
  summary: WorkpaperSummary;
  /** JE-1 fixed aspects, ref -> label. */
  je1_aspects: Record<string, string>;
  state_hash: string;
  latest_run_id: string | null;
}

export type Stage = "acceptance" | "planning" | "risk" | "response" | "reporting" | "archived";
export type ChecklistStatus = "open" | "done" | "na";

export interface ChecklistItem {
  code: string;
  stage: Stage;
  text: string;
  sa: string;
  required: boolean;
  status: ChecklistStatus;
  note: string;
  entry: WpEntry<{ status: ChecklistStatus; note: string; version: string }> | null;
}

export interface Checklist {
  version: string;
  stage: Stage;
  stages: { code: Stage; label: string }[];
  gated_stage: Stage;
  items: ChecklistItem[];
  open_required: string[];
}

export type RiskLevel = "low" | "medium" | "high";

export interface ResponseRef {
  kind: "test" | "run" | "kkp";
  ref: string;
}

export interface ResponseResult {
  run_id: string;
  status: string;
  findings: number;
  summary: string | null;
}

export interface RiskInput {
  fs_line: string;
  assertion: string;
  description: string;
  inherent: RiskLevel;
  control: RiskLevel;
  significant: boolean;
  fraud: boolean;
  response_refs: ResponseRef[];
}

export interface RiskRow extends RiskInput {
  ref: string;
  entry_id: number;
  author: string;
  created_at: string;
  fs_line_label: string;
  assertion_label: string;
  responses: (ResponseRef & { result: ResponseResult | null })[];
  answered: boolean;
}

type RiskOption = { code: string; label: string };

export interface RiskRegister {
  rows: RiskRow[];
  total: number;
  significant: number;
  fraud: number;
  unanswered: string[];
  options: {
    fs_lines: RiskOption[];
    assertions: RiskOption[];
    levels: RiskOption[];
    kkp_refs: RiskOption[];
    tests: string[];
    runs: { id: string; status: string; test_codes: string[]; created_at: string }[];
  };
}

// C4 working-paper index (GET /engagements/{id}/index)
export type IndexStatus = "not_started" | "in_progress" | "done";

export interface IndexSign {
  name: string | null;
  date: string | null;
  slot: string | null;
  stale: boolean;
}

export interface IndexRow {
  ref: string;
  title: string;
  status: IndexStatus;
  items: number | null;
  detail: string;
  evidence: number;
  open_notes: number;
  prepared: IndexSign | null;
  reviewed: IndexSign | null;
}

export interface WpIndex {
  latest_run_id: string | null;
  rows: IndexRow[];
}

// C5 lock & archive (GET/POST /engagements/{id}/lock)
export interface LockStatus {
  locked: boolean;
  locked_at: string | null;
  locked_by: string | null;
  archive_sha256: string | null;
  archive_size: number | null;
  blockers: string[];
}

// C6 partner portfolio (GET /portfolio)
export interface PortfolioRow {
  engagement_id: string;
  client_name: string;
  period_end: string;
  stage: Stage;
  report_date: string | null;
  locked_at: string | null;
  papers_total: number;
  papers_done: number;
  papers_in_progress: number;
  open_notes: number;
  signoff_level: number;
  signoff_levels: number;
  days_to_report: number | null;
}

/** A3 tick marks: a target is a working-paper item "kind:ref" (je_test:GJ-1, fs_line:kas_setara_kas). */
export type TargetKind = "je_test" | "topside" | "finding" | "fs_line" | "adjustment";

export interface LegendRow {
  symbol: string;
  meaning: string;
  default: boolean;
  used: number;
}

export interface TickmarkData {
  symbols: string[];
  note: string;
  deleted?: boolean;
}

export interface XrefData {
  from_ref: string;
  to_ref: string;
  deleted?: boolean;
}
