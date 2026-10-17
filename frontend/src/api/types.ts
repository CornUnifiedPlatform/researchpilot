export type RunStatus =
  | "queued"
  | "running"
  | "waiting_for_user"
  | "pausing"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type StageKey =
  | "brief"
  | "literature"
  | "plan"
  | "experiment"
  | "analysis"
  | "writing"
  | "review"
  | "export";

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
  [key: string]: unknown;
}

export interface InterventionRecord {
  id: string;
  instruction: string;
  revision_id: number;
  restart_from: "literature" | "plan" | "writing" | "human_response" | null;
  created_at: string;
  effective_at?: string | null;
}

export interface RunSnapshot {
  id: string;
  topic: string;
  status: RunStatus;
  current_stage: StageKey | null;
  active_revision: number;
  mode: "auto" | "guided";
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

export interface StageProjection {
  key: StageKey;
  title: string;
  status: StageStatus;
  detail?: string | null;
  index: number;
}

export const STAGE_ORDER: StageProjection[] = [
  { key: "brief", title: "课题梳理", status: "pending", index: 0 },
  { key: "literature", title: "文献调研", status: "pending", index: 1 },
  { key: "plan", title: "研究设计", status: "pending", index: 2 },
  { key: "experiment", title: "CPU 实验", status: "pending", index: 3 },
  { key: "analysis", title: "结果分析", status: "pending", index: 4 },
  { key: "writing", title: "论文撰写", status: "pending", index: 5 },
  { key: "review", title: "证据核查", status: "pending", index: 6 },
  { key: "export", title: "成果导出", status: "pending", index: 7 },
];
