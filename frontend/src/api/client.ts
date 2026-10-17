import type {
  ApiErrorBody,
  ArtifactRecord,
  DatasetUploadResult,
  HealthResponse,
  PublicConfig,
  ResearchEvent,
  RunSnapshot,
} from "./types";

export class ApiError extends Error {
  readonly code: string;
  readonly recoverable: boolean;
  readonly status: number;

  constructor(message: string, status: number, code = "request_failed", recoverable = true) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.recoverable = recoverable;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError("无法连接本地研究服务，请确认服务已启动。", 0, "network_unavailable");
  }

  if (!response.ok) {
    const body = (await readJsonBody(response)) as ApiErrorBody | null;
    throw new ApiError(
      body?.error?.message ?? `请求失败（${response.status}）`,
      response.status,
      body?.error?.code,
      body?.error?.recoverable,
    );
  }

  const body = await readJsonBody(response);
  if (body === null) {
    throw new ApiError("本地研究 API 没有返回有效数据。请确认 FastAPI 服务已启动后重试。", response.status, "invalid_api_response");
  }
  return body as T;
}

async function readJsonBody(response: Response): Promise<unknown | null> {
  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("application/json")) return null;
  try {
    return await response.json();
  } catch {
    return null;
  }
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  config: () => request<PublicConfig>("/api/config/public"),
  listRuns: () => request<{ runs: RunSnapshot[] }>("/api/runs"),
  getRun: (id: string) => request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}`),
  createRun: (input: {
    topic: string;
    dataset: string;
    mode: "auto" | "guided";
    language: "en" | "zh";
    model: string;
    budgets: { max_calls: number; max_tokens: number; cpu_seconds: number };
  }) =>
    request<RunSnapshot>("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),
  uploadDataset: (file: File, targetColumn: string) => {
    const body = new FormData();
    body.append("file", file);
    body.append("target_column", targetColumn);
    return request<DatasetUploadResult>("/api/datasets", { method: "POST", body });
  },
  pause: (id: string) => request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}/pause`, { method: "POST" }),
  resume: (id: string, instruction?: string) =>
    request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}/resume`, {
      method: "POST",
      headers: instruction ? { "Content-Type": "application/json" } : undefined,
      body: instruction ? JSON.stringify({ instruction }) : undefined,
    }),
  cancel: (id: string) => request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  intervene: (id: string, instruction: string, restartFrom?: "literature" | "plan" | "writing") =>
    request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}/interventions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction, restart_from: restartFrom }),
    }),
  updateTokenBudget: (id: string, maxTokens: number) =>
    request<RunSnapshot>(`/api/runs/${encodeURIComponent(id)}/budgets`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_tokens: maxTokens }),
    }),
  artifacts: (id: string) => request<{ artifacts: ArtifactRecord[] }>(`/api/runs/${encodeURIComponent(id)}/artifacts`),
  exportRun: (id: string) => fetchBinary(`/api/runs/${encodeURIComponent(id)}/export`),
};

async function fetchBinary(path: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(path);
  } catch {
    throw new ApiError("无法连接本地研究服务，请确认服务已启动。", 0, "network_unavailable");
  }
  if (!response.ok) {
    const body = (await readJsonBody(response)) as ApiErrorBody | null;
    throw new ApiError(body?.error?.message ?? `下载失败（${response.status}）`, response.status, body?.error?.code);
  }
  return response.blob();
}

export function subscribeToRunEvents(
  runId: string,
  initialSeq: number,
  onEvent: (event: ResearchEvent) => void,
  onConnection: (connected: boolean) => void,
): () => void {
  let lastSeq = initialSeq;
  let source: EventSource | null = null;
  let reconnectTimer: number | undefined;
  let stopped = false;

  const connect = () => {
    if (stopped) return;
    source = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events?after=${lastSeq}`);
    source.onopen = () => onConnection(true);
    source.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data) as ResearchEvent;
        if (event.run_id !== runId || !Number.isFinite(event.seq)) return;
        lastSeq = Math.max(lastSeq, event.seq);
        onEvent(event);
      } catch {
        onConnection(false);
      }
    };
    source.onerror = () => {
      onConnection(false);
      source?.close();
      if (!stopped) reconnectTimer = window.setTimeout(connect, 1800);
    };
  };

  connect();
  return () => {
    stopped = true;
    source?.close();
    if (reconnectTimer) window.clearTimeout(reconnectTimer);
  };
}
