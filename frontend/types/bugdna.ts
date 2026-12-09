export type Severity = "critical" | "high" | "medium" | "low" | "informational";

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  local_path: string | null;
  repo_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface PullRequestReview {
  id: string;
  project_id: string;
  repository: string;
  pull_request_number: number;
  schema_version: string;
  base_sha: string;
  head_sha: string;
  previous_head_sha: string | null;
  analysis_status: string;
  publication_status: string;
  summary: {
    new: number;
    pre_existing: number;
    fixed_by_pr: number;
    needs_review: number;
    fixed_since_previous_review: number;
  };
  created_at: string;
  report?: Record<string, unknown>;
}

export interface CIReviewToken {
  project_id: string;
  token: string;
  created_at: string;
}

export interface DashboardSummary {
  total_projects: number;
  total_scans: number;
  total_scanned_files: number;
  total_findings: number;
  open_findings: number;
  resolved_findings: number;
  recurring_findings: number;
  critical_findings: number;
  high_findings: number;
  code_health_score: number;
  severity_distribution: Record<Severity, number>;
  recent_scans: Array<{
    id: string;
    project_id: string;
    project_name?: string;
    status: string;
    started_at: string;
    summary: ScanSummary;
  }>;
}

export interface DashboardFindingItem {
  fingerprint_id: string;
  finding_id: string | null;
  scan_id: string | null;
  project_id: string;
  project_name: string;
  rule_id: string;
  title: string;
  severity: Severity;
  path: string;
  line: number | null;
  end_line: number | null;
  exact_fingerprint: string;
  lifecycle: string;
  occurrence_count: number;
}

export interface DashboardFindingsPage {
  total: number;
  limit: number;
  offset: number;
  items: DashboardFindingItem[];
}

export interface ScanSummary {
  total_files: number;
  parsed_files: number;
  failed_files: number;
  skipped_files: number;
  total_lines: number;
  total_functions: number;
  total_classes: number;
  total_imports: number;
  total_calls: number;
  async_functions: number;
  nested_functions: number;
  total_methods: number;
}

export interface Finding {
  occurrence_id: string;
  rule_id: string;
  title: string;
  description: string;
  category: string;
  severity: Severity;
  confidence: "high" | "medium" | "low";
  path: string;
  line: number;
  end_line: number;
  column: number;
  end_column: number;
  enclosing: string | null;
  evidence: string;
  recommendation: string;
  detection_method: string;
  analyzer_version: string;
  pattern_hash: string;
  exact_fingerprint: string;
  similarity_group: string;
  historical_id: string | null;
  historical_occurrences: number;
  lifecycle: "new" | "recurring" | "reintroduced" | "ambiguous" | "untracked";
}

export interface FileScanResult {
  path: string;
  size_bytes: number;
  physical_lines: number;
  status: "parsed" | "failed" | "skipped";
  findings: Finding[];
  error: { path: string; category: string; message: string; line?: number } | null;
}

export interface ScanReport {
  scan_id: string;
  history_summary: Record<string, number>;
  scanner_version: string;
  started_at: string;
  completed_at: string;
  duration_seconds: number;
  status: "completed" | "partial" | "failed";
  complete: boolean;
  summary: ScanSummary;
  files: FileScanResult[];
  errors: Array<{ path: string; category: string; message: string; line?: number | null }>;
}

export interface RootCauseExplanation {
  occurrence_id: string;
  rule_id: string;
  what_happened: string;
  why_it_happens: string;
  where: { path: string; start_line: number; end_line: number; enclosing: string | null };
  trigger_conditions: string[];
  potential_impact: string;
  how_to_fix: string;
  affected_symbols: string[];
  imports_in_file: string[];
  historical_occurrences: number;
  confirmed_evidence: string[];
  inferences: string[];
}

export interface FixProposal {
  fix_id: string;
  scan_id: string;
  finding_id: string;
  rule_id: string;
  file_path: string;
  status: string;
  generation_method: string;
  explanation: string;
  original_code: string;
  suggested_code: string;
  unified_diff: string;
  base_file_hash: string;
  diff_hash: string;
  syntax_valid: boolean;
  validation_error: string | null;
  applicable: boolean;
}

export interface RegressionTestProposal {
  test_id: string;
  scan_id: string;
  finding_id: string;
  rule_id: string;
  file_path: string;
  test_filename: string;
  status: string;
  test_code: string;
  edge_cases: string[];
  notes: string;
  execution_result: {
    status: string;
    exit_code: number | null;
    output: string;
    executed_at: string;
  } | null;
}

export interface DependencyGraphReport {
  scan_id: string;
  nodes: Array<{ id: string; label: string; kind: string; file_path: string | null }>;
  edges: Array<{ source: string; target: string; kind: string; confidence: string }>;
  internal_modules: string[];
  external_dependencies: string[];
  unresolved_imports: string[];
  circular_dependencies: string[][];
  impact: {
    target_file: string;
    directly_impacted_files: string[];
    transitively_impacted_files: string[];
    regression_zones: string[];
    confidence_note: string;
  } | null;
  limitations: string[];
}

export interface SavedScan {
  id: string;
  project_id: string;
  status: string;
  complete: boolean;
  started_at: string;
  snapshot_revision?: string | null;
  summary: ScanSummary;
}

export type ComparisonState = "new" | "still_present" | "resolved" | "needs_review" | "reintroduced";
export type TriageStatus = "open" | "investigating" | "accepted_risk" | "false_positive";
export interface ScanComparisonRow {
  id: string;
  state: ComparisonState;
  severity: Severity;
  rule_id: string;
  title: string;
  path: string;
  symbol: string | null;
  baseline: { finding_id: string; path: string; line: number; end_line: number; evidence: string } | null;
  current: { finding_id: string; path: string; line: number; end_line: number; evidence: string } | null;
  explanation: string;
  triage: { status: TriageStatus; note: string | null; updated_at: string | null; actor_id: string | null } | null;
}
export interface ScanComparison {
  project_id: string;
  reintroduced_count?: number;
  coverage_complete?: boolean;
  coverage_note?: string | null;
  baseline: { id: string; started_at: string; revision: string | null; status: string };
  current: { id: string; started_at: string; revision: string | null; status: string };
  summary: Record<ComparisonState, number>;
  total: number;
  offset: number;
  limit: number;
  results: ScanComparisonRow[];
}
export interface TriageRecord {
  finding_id: string;
  status: TriageStatus;
  note: string | null;
  actor_id: string | null;
  updated_at: string | null;
  history: Array<{ previous_status: TriageStatus | null; status: TriageStatus; note: string | null; actor_id: string; created_at: string }>;
}

export interface SavedFinding {
  id: string;
  rule_id: string;
  title: string;
  path: string;
  line: number;
  severity: Severity;
  recommendation: string;
  evidence: string;
  exact_fingerprint: string;
  historical_occurrences: number;
  lifecycle: string;
}
