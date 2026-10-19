import { useId } from "react";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import type { BudgetLimits, PublicConfig, RunSnapshot, WorkflowCatalog } from "../api/types";

export interface SettingsValues {
  mode: "auto" | "manual";
  review_stages: string[];
  max_calls: string;
  max_tokens: string;
  cpu_minutes: string;
  model_timeout_minutes: string;
}

export function settingsValues(mode: RunSnapshot["mode"], review: string[], budgets: BudgetLimits): SettingsValues {
  return {
    mode: mode === "auto" ? "auto" : "manual", review_stages: review,
    max_calls: String(budgets.max_calls), max_tokens: String(budgets.max_tokens),
    cpu_minutes: String(budgets.cpu_seconds / 60),
    model_timeout_minutes: String((budgets.model_timeout_seconds ?? 900) / 60),
  };
}

export const defaultLimits = {
  max_calls: { min: 4, max: 1024 },
  max_tokens: { min: 1000, max: 10000000 },
  cpu_seconds: { min: 30, max: 28800 },
  model_timeout_seconds: { min: 60, max: 1800 },
};

function minutesToSeconds(value: string, label: string) {
  const seconds = Number(value) * 60;
  const rounded = Math.round(seconds);
  if (!value.trim() || !Number.isFinite(seconds) || Math.abs(seconds - rounded) > 0.000001) {
    throw new Error(`${label}需对应整数秒。`);
  }
  return rounded;
}

export function parseSettings(values: SettingsValues, config: PublicConfig | null) {
  const limits = { ...defaultLimits, ...config?.budget_limits };
  const budgets: BudgetLimits = {
    max_calls: Number(values.max_calls), max_tokens: Number(values.max_tokens),
    cpu_seconds: minutesToSeconds(values.cpu_minutes, "CPU 时间"),
    model_timeout_seconds: minutesToSeconds(values.model_timeout_minutes, "模型等待上限"),
  };
  for (const key of Object.keys(budgets) as (keyof BudgetLimits)[]) {
    const value = budgets[key];
    const label = { max_calls: "模型调用上限", max_tokens: "Token 上限", cpu_seconds: "CPU 时间上限（秒）", model_timeout_seconds: "模型等待上限（秒）" }[key];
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
  const id = useId();
  const limits = { ...defaultLimits, ...config?.budget_limits };
  const set = <K extends keyof SettingsValues>(key: K, value: SettingsValues[K]) => onChange({ ...values, [key]: value });
  const budgetFields = [
    { key: "max_calls", label: "模型调用上限", min: limits.max_calls.min, max: limits.max_calls.max, step: "1" },
    { key: "max_tokens", label: "Token 上限", min: limits.max_tokens.min, max: limits.max_tokens.max, step: "1" },
    { key: "cpu_minutes", label: "CPU 时间上限（分钟）", min: limits.cpu_seconds.min / 60, max: limits.cpu_seconds.max / 60, step: "any" },
    { key: "model_timeout_minutes", label: "模型等待上限（分钟）", min: limits.model_timeout_seconds.min / 60, max: limits.model_timeout_seconds.max / 60, step: "any" },
  ] as const;
  return <div className="settings-fields space-y-8">
    <fieldset disabled={disabled} className="mode-field min-w-0 space-y-4">
      <legend className="mb-3 text-sm font-semibold">运行模式</legend>
      <RadioGroup value={values.mode} onValueChange={(mode) => set("mode", mode as SettingsValues["mode"])} disabled={disabled} className="mode-options flex flex-wrap gap-6" aria-label="运行模式">
        {(["auto", "manual"] as const).map((mode) => <div key={mode} className="flex items-center gap-2">
          <RadioGroupItem id={`${id}-${mode}`} value={mode} disabled={disabled} />
          <Label htmlFor={`${id}-${mode}`} className="cursor-pointer text-sm font-normal">{mode === "auto" ? "自动" : "手动"}</Label>
        </div>)}
      </RadioGroup>
    </fieldset>
    <fieldset disabled={disabled} className="budget-field min-w-0 border-t pt-6">
      <legend className="float-left mb-4 w-full text-sm font-semibold">预算与等待时间</legend>
      <div className="budget-fields clear-both grid grid-cols-1 gap-4 sm:grid-cols-2">
        {budgetFields.map((field) => <div key={field.key} className="space-y-2">
          <Label htmlFor={`${id}-${field.key}`} className="text-sm font-normal">{field.label}</Label>
          <Input id={`${id}-${field.key}`} type="number" required min={field.min} max={field.max} step={field.step} disabled={disabled} value={values[field.key]} onChange={(event) => set(field.key, event.target.value)} />
        </div>)}
      </div>
    </fieldset>
    <fieldset className="review-field min-w-0 border-t pt-6" disabled={disabled}>
      <legend className="float-left mb-4 w-full text-sm font-semibold">完成后审核</legend>
      {values.mode === "manual" && <p className="setting-state clear-both mb-4 text-sm text-muted-foreground">手动模式审核每个阶段。</p>}
      <div className="review-grid clear-both grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        {catalog?.stages.map((stage) => <div key={stage.key} className="review-option flex min-w-0 items-start gap-2.5">
          <Checkbox id={`${id}-review-${stage.key}`} className="mt-0.5" checked={values.review_stages.includes(stage.key)} disabled={disabled} onCheckedChange={(checked) => set("review_stages", checked === true ? [...values.review_stages, stage.key] : values.review_stages.filter((key) => key !== stage.key))} />
          <Label htmlFor={`${id}-review-${stage.key}`} className="cursor-pointer text-sm font-normal leading-5">{stage.order}. {stage.title}</Label>
        </div>)}
      </div>
      {!catalog && <p className="clear-both text-sm text-muted-foreground">正在读取阶段…</p>}
    </fieldset>
  </div>;
}
