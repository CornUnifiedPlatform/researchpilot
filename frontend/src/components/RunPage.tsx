import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, ChevronRight, LoaderCircle, Pause, Play, Square } from "lucide-react";
import { api } from "../api/client";
import type { PublicConfig, RunSnapshot, WorkflowCatalog } from "../api/types";
import { useResearchRun } from "../hooks/useResearchRun";
import { useSettingsDraft } from "../hooks/useSettingsDraft";
import { ApprovalPanel } from "./ApprovalPanel";
import { StageReportView } from "./StageReport";
import { FinalDeliverables } from "./Deliverables";
import { ArtifactsPanel, displayRunTitle, ExperimentPanel, formatDuration, PaperPanel, SourcesPanel, StageContents, StageStatusBadge, StatusBadge } from "./ResearchViews";
import { SettingsFields } from "./SettingsFields";

const tabs = [{ key: "flow", label: "流程" }, { key: "sources", label: "文献" }, { key: "experiment", label: "实验" }, { key: "paper", label: "论文" }, { key: "files", label: "文件" }, { key: "history", label: "记录" }, { key: "settings", label: "设置" }] as const;
type Tab = typeof tabs[number]["key"];
interface Props {
  runId: string;
  catalog: WorkflowCatalog | null;
  config: PublicConfig | null;
  onBack: () => void;
  onCreated: (run: RunSnapshot) => void;
  onSnapshot: (run: RunSnapshot) => void;
  onNotice: (message: string) => void;
}

export function RunPage(props: Props) {
  const { run, loading, error, refresh, applySnapshot } = useResearchRun(props.runId);
  useEffect(() => { if (run) props.onSnapshot(run); }, [run, props.onSnapshot]);
  if (!run) return <div className="empty-state">{loading ? <><LoaderCircle size={22} className="spin" />正在读取任务…</> : <><p role="alert">{error ?? "任务不存在。"}</p><button className="secondary-button" onClick={() => void refresh().catch(() => undefined)}>重试</button><button className="text-action" onClick={props.onBack}>返回任务</button></>}</div>;
  return <RunDetail {...props} run={run} error={error} applySnapshot={applySnapshot} refresh={refresh} />;
}

function RunDetail({ run, catalog, config, onBack, onCreated, onNotice, error, applySnapshot, refresh }: Props & {
  run: RunSnapshot;
  error: string | null;
  applySnapshot: (run: RunSnapshot) => void;
  refresh: () => Promise<RunSnapshot>;
}) {
  const [tab, setTab] = useState<Tab>(() => run.status === "completed" && run.deliverables.primary_pdf ? "paper" : "flow");
  const [selectedStage, setSelectedStage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const actionLock = useRef(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const draft = useSettingsDraft(run, config, applySnapshot, refresh);
  const editable = run.workflow_version !== "legacy-8-v1" && !["completed", "cancelled"].includes(run.status);
  useEffect(() => { if (run.pending_approval) setSelectedStage(run.pending_approval.stage); }, [run.pending_approval?.id]);
  const perform = async (action: () => Promise<RunSnapshot>, message: string) => {
    if (actionLock.current) return false;
    actionLock.current = true; setBusy(true); setActionError(null);
    try { applySnapshot(await action()); onNotice(message); return true; }
    catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "操作失败。");
      try { await refresh(); } catch { /* Preserve the original action error. */ }
      return false;
    } finally { actionLock.current = false; setBusy(false); }
  };
  const chooseTab = (key: Tab) => setTab(key);
  const settings = <section className="content-section settings-section">
    <div className="content-heading"><h2>任务设置</h2>{!editable && <span>只读</span>}</div>
    <form onSubmit={(event) => { event.preventDefault(); void draft.save().then((saved) => { if (saved) onNotice("设置已保存。"); }); }}>
      <SettingsFields values={draft.values} onChange={draft.change} catalog={catalog} config={config} disabled={!editable || draft.saving || busy} />
      {draft.error && <p className="inline-error" role="alert">{draft.error}</p>}
      {draft.conflict && <div className="settings-conflict"><p>设置已被更新，你的输入已保留。</p><button type="button" className="secondary-button" onClick={draft.keepDraft}>保留输入并继续编辑</button><button type="button" className="text-action" onClick={draft.reset}>载入已保存设置</button></div>}
      {editable && <div className="form-actions"><button className="primary-button" disabled={!draft.dirty || draft.saving || draft.conflict || busy}>{draft.saving && <LoaderCircle className="spin" size={16} />}{draft.saving ? "正在保存…" : "保存设置"}</button><button type="button" className="secondary-button" onClick={draft.reset} disabled={!draft.dirty || draft.saving}>还原</button></div>}
    </form>
    <dl className="task-properties"><div><dt>模型</dt><dd>{run.actual_models.at(-1) ?? run.requested_model}</dd></div><div><dt>数据集</dt><dd>{config?.datasets.find((item) => item.id === run.dataset)?.name ?? run.dataset}</dd></div><div><dt>论文语言</dt><dd>{run.language === "zh" ? "中文" : "英文"}</dd></div><div><dt>修订</dt><dd>{run.active_revision}</dd></div></dl>
  </section>;
  return <div className="run-page">
    <header className="run-header">
      <div className="run-title-area"><button className="back-link" onClick={onBack}><ArrowLeft size={16} />任务</button><h1>{displayRunTitle(run)}</h1>{run.topic !== displayRunTitle(run) && <details className="full-topic"><summary>完整主题</summary><p>{run.topic}</p></details>}</div>
      <div className="run-actions"><StatusBadge status={run.status} /><select className="quick-mode" aria-label="任务运行模式" value={run.mode === "auto" ? "auto" : "manual"} disabled={!editable || busy || draft.saving} onChange={(event) => void perform(() => api.updateSettings(run.id, { expected_settings_version: run.settings_version ?? 0, mode: event.target.value as "auto" | "manual" }), "运行模式已保存。")}><option value="auto">自动</option><option value="manual">手动</option></select>
        {run.available_actions.includes("pause") && <button className="secondary-button" disabled={busy || run.status === "pausing"} onClick={() => void perform(() => api.pause(run.id), "暂停请求已提交。")}><Pause size={15} />{run.status === "pausing" ? "正在暂停" : "暂停"}</button>}
        {run.available_actions.includes("resume") && <button className="primary-button" disabled={busy} onClick={() => void perform(() => api.resume(run.id), "任务已恢复。")}><Play size={15} />恢复研究</button>}
        {run.available_actions.includes("cancel") && <button className="danger-quiet-button" disabled={busy} onClick={() => { if (window.confirm("确认取消任务？已保存的结果会保留。")) void perform(() => api.cancel(run.id), "任务已取消。"); }}><Square size={13} />取消</button>}
      </div>
    </header>
    <div className="usage-row" aria-label="资源使用量"><span>模型调用 <strong>{run.usage.calls.toLocaleString()} / {run.budgets.max_calls.toLocaleString()}</strong></span><span>Token <strong>{run.usage.tokens.toLocaleString()} / {run.budgets.max_tokens.toLocaleString()}</strong></span><span>CPU <strong>{formatDuration(run.usage.cpu_seconds)} / {formatDuration(run.budgets.cpu_seconds)}</strong></span><button className="text-action" onClick={() => chooseTab("settings")}>调整预算</button></div>
    <div className="run-tabs" role="tablist" aria-label="任务视图" onKeyDown={(event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const index = tabs.findIndex((item) => item.key === tab);
      const nextIndex = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      const next = tabs[nextIndex]!; chooseTab(next.key); document.getElementById(`tab-${next.key}`)?.focus();
    }}>{tabs.map((item) => <button key={item.key} id={`tab-${item.key}`} type="button" role="tab" aria-controls={`panel-${item.key}`} aria-selected={tab === item.key} tabIndex={tab === item.key ? 0 : -1} className={tab === item.key ? "active" : ""} onClick={() => chooseTab(item.key)}>{item.label}</button>)}</div>
    <div className={`tab-panel ${tab === "flow" ? "flow-panel" : ""}`} role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} tabIndex={0}>
      {error && <p className="inline-error" role="alert">{error}</p>}
      {actionError && <p className="inline-error" role="alert">{actionError}</p>}
      {run.error && <div className="run-error-banner"><span>{run.error.message}</span></div>}
      {run.workflow_version === "legacy-8-v1" && <div className="legacy-notice"><span>历史研究 · 原有 8 阶段流程</span><button className="secondary-button" disabled={busy} onClick={() => void perform(async () => { const cloned = await api.clone(run.id); onCreated(cloned); return cloned; }, "已创建新任务。")}>使用完整流程重新研究</button></div>}
      {run.pending_approval && tab !== "flow" && <button className="pending-review-link" onClick={() => { setSelectedStage(run.pending_approval!.stage); chooseTab("flow"); }}>待审核：{run.stages.find((stage) => stage.key === run.pending_approval!.stage)?.title}<ChevronRight size={16} /></button>}
      {tab === "flow" && <WorkflowPanel run={run} catalog={catalog} selected={selectedStage} onSelect={setSelectedStage} applySnapshot={applySnapshot} refresh={refresh} onNotice={onNotice} busy={busy} onIntervene={(instruction, restart) => perform(() => api.intervene(run.id, instruction, restart), "修改意见已提交。")} />}
      {tab === "sources" && <SourcesPanel run={run} />}
      {tab === "experiment" && <ExperimentPanel run={run} />}
      {tab === "paper" && <PaperPanel run={run} />}
      {tab === "files" && <FinalDeliverables run={run} onPaper={() => chooseTab("paper")} onHistory={() => chooseTab("history")} />}
      {tab === "history" && <ArtifactsPanel run={run} />}
      {tab === "settings" && settings}
    </div>
  </div>;
}

function WorkflowPanel({ run, catalog, selected, onSelect, applySnapshot, refresh, onNotice, busy, onIntervene }: {
  run: RunSnapshot; catalog: WorkflowCatalog | null; selected: string | null; onSelect: (key: string) => void;
  applySnapshot: (run: RunSnapshot) => void; refresh: () => Promise<RunSnapshot>; onNotice: (message: string) => void;
  busy: boolean; onIntervene: (instruction: string, restart: string) => Promise<boolean>;
}) {
  const stage = run.stages.find((item) => item.key === (selected ?? run.pending_approval?.stage ?? run.current_stage)) ?? run.stages[0];
  const groups = catalog?.workflow_version === run.workflow_version ? catalog.phases.map((phase) => ({ ...phase, stages: run.stages.filter((item) => item.phase === phase.key) })) : [{ key: "history", title: "阶段", stages: run.stages }];
  return <div className="workflow-layout">
    <nav className="workflow-stages" aria-label="研究阶段">{groups.map((phase) => <section key={phase.key} className="workflow-phase"><h2>{phase.title}</h2>{phase.stages.map((item) => <button key={item.key} className={`stage-row ${stage?.key === item.key ? "active" : ""}`} aria-pressed={stage?.key === item.key} onClick={() => onSelect(item.key)}><span className={`stage-number state-${item.status}`}>{item.status === "completed" ? <Check size={16} /> : item.status === "running" ? <LoaderCircle size={16} className="spin" /> : item.order ?? run.stages.indexOf(item) + 1}</span><span>{item.title}</span>{item.status === "waiting_for_user" && <span className="stage-waiting">待审核</span>}{item.status === "failed" && <span className="stage-failed">失败</span>}{(run.review_stages ?? []).includes(item.key) && run.mode === "auto" && item.status !== "waiting_for_user" && <span className="review-marker" aria-label="完成后审核" title="完成后审核" />}</button>)}</section>)}</nav>
    <div className="workflow-detail" key={stage?.key}>
      {stage ? run.pending_approval?.stage === stage.key ? <ApprovalPanel key={run.pending_approval.id} run={run} onSnapshot={applySnapshot} onRefresh={refresh} onNotice={onNotice} /> : <section className="stage-detail"><div className="content-heading"><h2>{stage.title}</h2><StageStatusBadge status={stage.status} /></div>{stage.report ? <StageReportView report={stage.report} run={run} /> : <StageContents run={run} stage={stage.key} />}</section> : <div className="empty-state">暂无阶段</div>}
      {run.available_actions.includes("intervene") && <InterventionForm run={run} busy={busy} onSubmit={onIntervene} />}
    </div>
  </div>;
}

function InterventionForm({ run, busy, onSubmit }: { run: RunSnapshot; busy: boolean; onSubmit: (instruction: string, restart: string) => Promise<boolean> }) {
  const [instruction, setInstruction] = useState("");
  const [restart, setRestart] = useState(run.current_stage ?? run.stages[0]?.key ?? "");
  const effective = run.stages.find((stage) => stage.key === run.stages.find((stage) => stage.key === restart)?.feedback_restart);
  return <details className="intervention-panel" open={run.status === "failed"}><summary>修改并重新执行</summary><form onSubmit={(event) => { event.preventDefault(); if (instruction.trim()) void onSubmit(instruction.trim(), restart).then((success) => { if (success) setInstruction(""); }); }}><label>重新执行阶段<select value={restart} onChange={(event) => setRestart(event.target.value)} disabled={busy}>{run.stages.map((stage) => <option key={stage.key} value={stage.key}>{stage.title}</option>)}</select></label><label>修改内容<textarea rows={3} required maxLength={10000} value={instruction} onChange={(event) => setInstruction(event.target.value)} disabled={busy} /></label>{effective && effective.key !== restart && <p>将从「{effective.title}」重新执行，并重新编译、验证论文。</p>}<button className="primary-button" disabled={busy || !instruction.trim()}>提交修改</button></form></details>;
}
