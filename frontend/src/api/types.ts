export type RunStatus =
  | "queued"
  | "running"
  | "waiting_for_user"
  | "pausing"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

// Stage identities and ordering are supplied by the versioned backend catalog.
export type StageKey = string;

export type StageStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "stale"
  | "waiting_for_user";

export interface BudgetLimits {
  max_calls: number;
  max_tokens: number;
  cpu_seconds: number;
  model_timeout_seconds: number;
}

export interface Usage {
  calls: number;
  tokens: number;
  cpu_seconds: number;
}

export interface RunError {
  code: string;
  message: string;
  recoverable: boolean;
}

export interface RunStage {
  key: StageKey;
  title: string;
  status: StageStatus;
  detail?: string | null;
  phase: string | null;
  order: number | null;
  execution_id: string | null;
  result_revision: number | null;
  report: StageReport | null;
  approval_status: "not_required" | "pending" | "approved" | "changes_requested" | "superseded" | "cancelled";
  allowed_actions: string[];
  feedback_restart?: string | null;
}

export interface ResearchEvent {
  schema_version: 1;
  run_id: string;
  revision_id: string;
  attempt_id: string;
  seq: number;
  kind: string;
  timestamp: string;
  stage: StageKey | null;
  payload: Record<string, unknown>;
}

export interface SourceRecord {
  id: string;
  title: string;
  authors: string[];
  year: number | null;
  doi: string | null;
  url: string;
  abstract: string | null;
  verification_status: string;
  available_text_scope: string;
  provider: string;
  retrieved_at: string;
  [key: string]: unknown;
}

export interface ArtifactRecord {
  id: string;
  run_id: string;
  revision_id: number;
  stage: StageKey;
  kind: string;
  name: string;
  relative_path: string;
  sha256: string;
  state: "valid" | "stale" | "failed";
  created_at: string;
  download_url: string;
  logical_role: string | null;
  visibility: "deliverable" | "process";
  execution_id: string | null;
  media_type: string | null;
  preview_url: string | null;
}

export interface InterventionRecord {
  id: string;
  instruction: string;
  revision_id: number;
  restart_from: string;
  created_at: string;
  effective_at?: string | null;
}

export interface RunSnapshot {
  id: string;
  topic: string;
  status: RunStatus;
  current_stage: StageKey | null;
  active_revision: number;
  mode: "auto" | "manual" | "guided";
  review_stages: StageKey[];
  settings_version: number;
  workflow_version: string;
  state_version: number;
  parent_run_id: string | null;
  pending_approval: StageApproval | null;
  available_actions: string[];
  deliverables: DeliverablesSnapshot;
  language: "en" | "zh";
  dataset: string;
  requested_model: string;
  actual_models: string[];
  created_at: string;
  updated_at: string;
  budgets: BudgetLimits;
  usage: Usage;
  last_event_seq: number;
  error: RunError | null;
  stages: RunStage[];
  brief: unknown | null;
  plan: unknown | null;
  sources: SourceRecord[];
  experiments: unknown | null;
  analysis: unknown | null;
  paper_markdown: string | null;
  review: unknown | null;
  artifacts: ArtifactRecord[];
  interventions: InterventionRecord[];
  events: ResearchEvent[];
}

export interface DatasetOption {
  id: string;
  name: string;
  description: string;
}

export interface PublicConfig {
  configured: boolean;
  default_model: string;
  fallback_models: string[];
  datasets: DatasetOption[];
  default_budgets: BudgetLimits;
  budget_limits?: Partial<Record<keyof BudgetLimits, { min: number; max: number }>>;
}

export interface HealthResponse {
  status: string;
  framework: string;
  version: string;
}

export interface DatasetUploadResult {
  id: string;
  name: string;
  rows: number;
  columns: string[];
  target_column: string;
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    recoverable?: boolean;
  };
}

export interface WorkflowCatalog {
  workflow_version: string;
  phases: { key: string; title: string }[];
  stages: { key: string; title: string; phase: string; order: number; description: string }[];
  modes: ("auto" | "manual")[];
}

export interface StageCheck {
  name: string;
  status: "passed" | "failed" | "pending";
  detail: string;
}

export interface StageReport {
  id: string;
  stage: string;
  execution_id: string;
  revision_id: number;
  summary: string;
  findings: string[];
  changes_from_previous: string[];
  limitations: string[];
  checks: StageCheck[];
  artifact_ids: string[];
  next_stage: string | null;
  created_at: string;
}

export interface StageApproval {
  id: string;
  stage: string;
  execution_id: string;
  report_id: string;
  revision_id: number;
  candidate_id: string | null;
  status: "pending" | "approved" | "changes_requested" | "superseded" | "cancelled";
  created_at: string;
  resolved_at: string | null;
}

export interface StageDecision {
  approval_id: string;
  expected_revision: number;
  execution_id: string;
  idempotency_key: string;
  instruction?: string;
}

export interface CommandResult {
  command_id: string;
  replayed: boolean;
  run: RunSnapshot;
}

export interface DeliverablesSnapshot {
  status: "unavailable" | "draft" | "blocked" | "ready";
  candidate_id: string | null;
  primary_pdf: ArtifactRecord | null;
  groups: { key: "paper" | "code" | "data_and_figures"; title: string; artifacts: ArtifactRecord[] }[];
  checks: StageCheck[];
  unresolved_issues: string[];
  history_url: string;
}

export interface RunSettingsPatch {
  expected_settings_version: number;
  mode?: "auto" | "manual";
  review_stages?: StageKey[];
  budgets?: Partial<BudgetLimits>;
}
