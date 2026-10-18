import type { BudgetLimits, PublicConfig, RunSnapshot, WorkflowCatalog } from "../api/types";

export interface SettingsValues {
  mode: "auto" | "manual";
  review_stages: string[];
  max_calls: string;
  max_tokens: string;
  cpu_minutes: string;
}

export function settingsValues(mode: RunSnapshot["mode"], review: string[], budgets: BudgetLimits): SettingsValues {
  return { mode: mode === "auto" ? "auto" : "manual", review_stages: review, max_calls: String(budgets.max_calls), max_tokens: String(budgets.max_tokens), cpu_minutes: String(budgets.cpu_seconds / 60) };
}

export const defaultLimits = {
  max_calls: { min: 4, max: 1024 },
  max_tokens: { min: 1000, max: 10000000 },
  cpu_seconds: { min: 30, max: 28800 },
};

export function parseSettings(values: SettingsValues, config: PublicConfig | null) {
  const limits = config?.budget_limits ?? defaultLimits;
  const seconds = Number(values.cpu_minutes) * 60;
  const budgets: BudgetLimits = { max_calls: Number(values.max_calls), max_tokens: Number(values.max_tokens), cpu_seconds: Math.round(seconds) };
  if (!values.cpu_minutes.trim() || !Number.isFinite(seconds) || Math.abs(seconds - budgets.cpu_seconds) > 0.000001) {
    throw new Error("CPU 时间需对应整数秒，例如 0.5 分钟为 30 秒。");
  }
  for (const key of Object.keys(budgets) as (keyof BudgetLimits)[]) {
    const value = budgets[key];
    const label = { max_calls: "模型调用上限", max_tokens: "Token 上限", cpu_seconds: "CPU 时间上限（秒）" }[key];
    if (!Number.isSafeInteger(value) || value < limits[key].min || value > limits[key].max) {
      throw new Error(`${label}需为 ${limits[key].min.toLocaleString()}–${limits[key].max.toLocaleString()} 之间的整数。`);
    }
  }
  return { mode: values.mode, review_stages: values.review_stages, budgets };
}

export function SettingsFields({ values, onChange, catalog, config, disabled = false }: {
  values: SettingsValues;
  onChange: (values: SettingsValues) => void;
  catalog: WorkflowCatalog | null;
  config: PublicConfig | null;
  disabled?: boolean;
}) {
  const limits = config?.budget_limits ?? defaultLimits;
  const set = <K extends keyof SettingsValues>(key: K, value: SettingsValues[K]) => onChange({ ...values, [key]: value });
  return <div className="settings-fields">
    <fieldset disabled={disabled} className="mode-field">
      <legend>运行模式</legend>
      <div className="mode-options">
        {(["auto", "manual"] as const).map((mode) => <label key={mode}><input type="radio" name="execution-mode" checked={values.mode === mode} onChange={() => set("mode", mode)} />{mode === "auto" ? "自动" : "手动"}</label>)}
      </div>
    </fieldset>
    <fieldset className="review-field" disabled={disabled}>
      <legend>完成后审核</legend>
      {values.mode === "manual" && <p className="setting-state">手动模式审核每个阶段。</p>}
      <div className="review-grid">{catalog?.stages.map((stage) => <label key={stage.key} className="review-option"><input type="checkbox" checked={values.review_stages.includes(stage.key)} onChange={(event) => set("review_stages", event.target.checked ? [...values.review_stages, stage.key] : values.review_stages.filter((key) => key !== stage.key))} /><span>{stage.order}. {stage.title}</span></label>)}</div>
      {!catalog && <p>正在读取阶段…</p>}
    </fieldset>
    <fieldset disabled={disabled} className="budget-field">
      <legend>预算上限</legend>
      <div className="budget-fields">
        <label>模型调用上限<input type="number" required min={limits.max_calls.min} max={limits.max_calls.max} step="1" value={values.max_calls} onChange={(event) => set("max_calls", event.target.value)} /></label>
        <label>Token 上限<input type="number" required min={limits.max_tokens.min} max={limits.max_tokens.max} step="1" value={values.max_tokens} onChange={(event) => set("max_tokens", event.target.value)} /></label>
        <label>CPU 时间上限（分钟）<input type="number" required min={limits.cpu_seconds.min / 60} max={limits.cpu_seconds.max / 60} step="any" value={values.cpu_minutes} onChange={(event) => set("cpu_minutes", event.target.value)} /></label>
      </div>
    </fieldset>
  </div>;
}
