export type RepairVerdict =
  | "verified_repair"
  | "partially_verified_repair"
  | "unverified_candidate"
  | "rejected_repair"
  | "investigation_inconclusive";

export type HypothesisStatus =
  | "untested"
  | "supported"
  | "weakened"
  | "rejected"
  | "confirmed";

export interface HealthResponse {
  status: "ok";
  docker_available: boolean;
  default_provider: string;
  default_model: string;
}

export interface InvestigationSummary {
  investigation_id: string;
  repository_path: string;
  bug_description: string;
  phase: string;
  stopping_reason: string | null;
  verification_verdict: RepairVerdict;
  experiments_count: number;
  started_at: string;
}

export interface DashboardOverview {
  total_investigations: number;
  verified_repairs: number;
  partially_verified_repairs: number;
  inconclusive_or_rejected: number;
  active_jobs: number;
  recent: InvestigationSummary[];
}

export interface Hypothesis {
  hypothesis_id: string;
  description: string;
  status: HypothesisStatus;
  confidence: number;
  supporting_evidence_ids: string[];
  contradicting_evidence_ids: string[];
  proposed_experiment: string | null;
  experiment_result: string | null;
}

export interface EvidenceItem {
  evidence_id: string;
  kind: string;
  summary: string;
  source_ref: string;
  recorded_at: string;
}

export interface ExperimentRecord {
  experiment_id: string;
  objective: string;
  hypothesis_id: string | null;
  command_description: string;
  execution: {
    exit_code: number;
    stdout: string;
    stderr: string;
    duration_seconds: number;
    timed_out: boolean;
    environment: string;
  };
  trace_summary: {
    captured_calls: number;
    exceptions: string[];
    redacted_keys_count: number;
    truncated: boolean;
  } | null;
  conclusion: string;
  executed_at: string;
}

export interface VerificationResult {
  patch_id: string;
  applied_cleanly: boolean;
  reproduction_passed: boolean | null;
  existing_tests_passed: boolean | null;
  regression_count: number;
  syntax_ok: boolean;
  static_checks_ok: boolean;
  verdict: RepairVerdict;
  failure_reasons: string[];
}

export interface PatchCandidate {
  patch_id: string;
  description: string;
  target_files: string[];
  unified_diff: string;
  created_at: string;
  verification: VerificationResult | null;
}

export interface AuditEntry {
  timestamp: string;
  phase: string;
  action: string;
  detail: string;
}

export interface InvestigationState {
  investigation_id: string;
  repository_path: string;
  bug_description: string;
  initial_error: string | null;
  phase: string;
  iteration: number;
  model_calls_used: number;
  relevant_files: string[];
  relevant_symbols: string[];
  hypotheses: Hypothesis[];
  experiments: ExperimentRecord[];
  evidence: EvidenceItem[];
  candidate_patches: PatchCandidate[];
  root_cause_candidates: string[];
  stopping_reason: string | null;
  audit_log: AuditEntry[];
  started_at: string;
}

export interface EngineeringReport {
  investigation_id: string;
  bug_summary: string;
  root_cause: string | null;
  confidence: number;
  evidence_summary: string[];
  experiments_run: number;
  proposed_repair_diff: string | null;
  verification_verdict: RepairVerdict;
  remaining_uncertainty: string[];
}

export interface TraceEvent {
  seq: number;
  kind: "call" | "return" | "exception";
  file_path: string;
  line: number;
  function_name: string;
  depth: number;
  elapsed_ms: number;
  locals_snapshot: Record<string, string>;
  return_preview: string | null;
  exception_type: string | null;
  exception_message: string | null;
}

export interface ExecutionTrace {
  trace_id: string;
  events: TraceEvent[];
  total_events_seen: number;
  truncated: boolean;
  redacted_keys_count: number;
  duration_ms: number;
}

export interface InvestigationDetail {
  investigation_id: string;
  status: "queued" | "running" | "completed" | "failed";
  error_message: string | null;
  state: InvestigationState | null;
  report: EngineeringReport | null;
  traces: Record<string, ExecutionTrace>;
}

export interface SymbolInfo {
  name: string;
  qualified_name: string;
  kind: string;
  file_path: string;
  start_line: number;
  end_line: number;
  signature: string | null;
}

export interface FileEntry {
  path: string;
  size_bytes: number;
  is_test: boolean;
  imports: string[];
  symbols: SymbolInfo[];
}

export interface DependencyEdge {
  source: string;
  target: string;
  kind: string;
}

export interface RepoAnalysis {
  repo_map: {
    root_path: string;
    total_files: number;
    python_files: number;
    test_files: number;
    files: FileEntry[];
    dependencies: DependencyEdge[];
    summary: string;
  };
  parse_errors: Record<string, string>;
  relevant_candidates: Array<{
    file_path: string;
    score: number;
    matched_terms: string[];
    is_test: boolean;
  }>;
}
