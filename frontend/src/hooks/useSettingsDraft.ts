import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { PublicConfig, RunSnapshot } from "../api/types";
import { parseSettings, settingsValues, type SettingsValues } from "../components/SettingsFields";

interface Draft { values: SettingsValues; version: number; dirty: boolean }
const keyFor = (id: string) => `researchpilot:settings:${id}`;
function fromRun(run: RunSnapshot): Draft {
  return { values: settingsValues(run.mode, run.review_stages ?? [], run.budgets), version: run.settings_version ?? 0, dirty: false };
}
function read(run: RunSnapshot): Draft {
  try {
    const saved = JSON.parse(sessionStorage.getItem(keyFor(run.id)) ?? "null") as Draft | null;
    if (saved?.dirty && Number.isSafeInteger(saved.version) && saved.values && ["auto", "manual"].includes(saved.values.mode)
      && Array.isArray(saved.values.review_stages) && [saved.values.max_calls, saved.values.max_tokens, saved.values.cpu_minutes].every((value) => typeof value === "string")
      && (saved.values.model_timeout_minutes === undefined || typeof saved.values.model_timeout_minutes === "string")) {
      return { ...saved, values: { ...saved.values, model_timeout_minutes: saved.values.model_timeout_minutes ?? fromRun(run).values.model_timeout_minutes } };
    }
  } catch { /* A damaged or unavailable draft does not prevent reading the task. */ }
  return fromRun(run);
}

export function useSettingsDraft(run: RunSnapshot, config: PublicConfig | null, onSnapshot: (run: RunSnapshot) => void, refresh: () => Promise<RunSnapshot>) {
  const [draft, setDraft] = useState(() => read(run));
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const lock = useRef(false);
  const latestRun = useRef(run);
  latestRun.current = run;
  useEffect(() => { setDraft((current) => current.dirty ? current : fromRun(run)); }, [run]);
  useEffect(() => {
    try {
      if (draft.dirty) sessionStorage.setItem(keyFor(run.id), JSON.stringify(draft));
      else sessionStorage.removeItem(keyFor(run.id));
    } catch { /* Keep drafts in memory if browser storage is unavailable. */ }
  }, [draft, run.id]);
  const change = (values: SettingsValues) => { setDraft((current) => ({ ...current, values, dirty: true })); setError(null); };
  const reset = () => { setDraft(fromRun(run)); setError(null); setConflict(false); };
  const keepDraft = () => { setDraft((current) => ({ ...current, version: run.settings_version ?? 0 })); setConflict(false); setError(null); };
  const save = async () => {
    if (lock.current || conflict) return false;
    lock.current = true; setSaving(true); setError(null);
    try {
      const patch = parseSettings(draft.values, config);
      const snapshot = await api.updateSettings(run.id, { expected_settings_version: draft.version, ...patch });
      // Navigation can unmount this hook before the response. Clear only this
      // submitted draft; a newly mounted editor may already have saved new input.
      try {
        if (sessionStorage.getItem(keyFor(run.id)) === JSON.stringify(draft)) {
          sessionStorage.removeItem(keyFor(run.id));
        }
      } catch { /* Browser storage may be unavailable. */ }
      onSnapshot(snapshot);
      setDraft(fromRun((latestRun.current.settings_version ?? 0) > (snapshot.settings_version ?? 0) ? latestRun.current : snapshot));
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "保存设置失败。");
      if (reason instanceof ApiError && reason.code === "settings_conflict") setConflict(true);
      try { await refresh(); } catch { /* Preserve the actionable settings error. */ }
      return false;
    } finally { lock.current = false; setSaving(false); }
  };
  return { ...draft, error, conflict, saving, change, reset, keepDraft, save };
}
