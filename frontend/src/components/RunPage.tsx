import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, ChevronRight, CircleDot, LoaderCircle, Pause, Play, Square } from "lucide-react";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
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
  if (!run) return <div className="empty-state flex flex-1 flex-col items-center justify-center gap-4 p-6 text-sm text-muted-foreground">{loading ? <><LoaderCircle className="size-5 animate-spin" />正在读取任务…</> : <><p role="alert">{error ?? "任务不存在。"}</p><div className="flex gap-2"><Button variant="outline" onClick={() => void refresh().catch(() => undefined)}>重试</Button><Button variant="ghost" onClick={props.onBack}>返回任务</Button></div></>}</div>;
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
  const [cancelOpen, setCancelOpen] = useState(false);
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
  const settings = <section className="content-section settings-section mx-auto w-full max-w-4xl space-y-6">
    <div className="content-heading flex items-center justify-between gap-3"><h2 className="text-lg font-semibold">任务设置</h2>{!editable && <span className="text-sm text-muted-foreground">只读</span>}</div>
    <form className="space-y-6" onSubmit={(event) => { event.preventDefault(); void draft.save().then((saved) => { if (saved) onNotice("设置已保存。"); }); }}>
      <SettingsFields values={draft.values} onChange={draft.change} catalog={catalog} config={config} disabled={!editable || draft.saving || busy} />
      {draft.error && <p className="inline-error rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{draft.error}</p>}
      {draft.conflict && <div className="settings-conflict space-y-3 rounded-md border p-4 text-sm"><p>设置已被更新，你的输入已保留。</p><div className="flex flex-wrap gap-2"><Button type="button" variant="outline" onClick={draft.keepDraft}>保留输入并继续编辑</Button><Button type="button" variant="ghost" onClick={draft.reset}>载入已保存设置</Button></div></div>}
      {editable && <div className="form-actions flex gap-2 border-t pt-5"><Button type="submit" disabled={!draft.dirty || draft.saving || draft.conflict || busy}>{draft.saving && <LoaderCircle className="size-4 animate-spin" />}{draft.saving ? "正在保存…" : "保存设置"}</Button><Button type="button" variant="outline" onClick={draft.reset} disabled={!draft.dirty || draft.saving || busy}>还原</Button></div>}
    </form>
    <dl className="task-properties grid grid-cols-1 gap-4 border-t pt-6 text-sm sm:grid-cols-2"><div><dt className="mb-1 text-muted-foreground">模型</dt><dd className="break-all">{run.actual_models.at(-1) ?? run.requested_model}</dd></div><div><dt className="mb-1 text-muted-foreground">数据集</dt><dd className="break-words">{config?.datasets.find((item) => item.id === run.dataset)?.name ?? run.dataset}</dd></div><div><dt className="mb-1 text-muted-foreground">论文语言</dt><dd>{run.language === "zh" ? "中文" : "英文"}</dd></div><div><dt className="mb-1 text-muted-foreground">修订</dt><dd>{run.active_revision}</dd></div></dl>
  </section>;
  return <div className="run-page flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
    <header className="run-header shrink-0 space-y-4 px-4 pb-4 pt-5 md:px-6">
      <div className="run-title-area min-w-0">
        <Button variant="ghost" size="sm" className="back-link mb-2 -ml-2 h-8 text-muted-foreground" onClick={onBack}><ArrowLeft className="size-4" />任务</Button>
        <h1 className="line-clamp-2 break-words text-xl font-semibold tracking-tight md:text-2xl" title={run.topic}>{displayRunTitle(run)}</h1>
        {run.topic !== displayRunTitle(run) && <details className="full-topic mt-2 text-sm"><summary className="w-fit cursor-pointer text-muted-foreground">完整主题</summary><p className="mt-2 max-h-28 overflow-y-auto whitespace-pre-wrap break-words leading-6">{run.topic}</p></details>}
      </div>
      <div className="run-actions flex flex-wrap items-center gap-2">
        <StatusBadge status={run.pending_approval && run.status === "waiting_for_user" ? "waiting_for_user" : run.status} />
        <Select value={run.mode === "auto" ? "auto" : "manual"} disabled={!editable || busy || draft.saving} onValueChange={(mode) => void perform(() => api.updateSettings(run.id, { expected_settings_version: run.settings_version ?? 0, mode: mode as "auto" | "manual" }), "运行模式已保存。")}>
          <SelectTrigger className="quick-mode h-9 w-24" aria-label="任务运行模式" disabled={!editable || busy || draft.saving}><SelectValue /></SelectTrigger>
          <SelectContent><SelectItem value="auto">自动</SelectItem><SelectItem value="manual">手动</SelectItem></SelectContent>
        </Select>
        <Button variant="ghost" size="sm" onClick={() => chooseTab("settings")}>审核节点</Button>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {run.available_actions.includes("pause") && <Button variant="outline" size="sm" disabled={busy || run.status === "pausing"} onClick={() => void perform(() => api.pause(run.id), "暂停请求已提交。")}><Pause className="size-4" />{run.status === "pausing" ? "正在暂停" : "暂停"}</Button>}
          {run.available_actions.includes("resume") && <Button size="sm" disabled={busy} onClick={() => void perform(() => api.resume(run.id), "任务已恢复。")}><Play className="size-4" />恢复研究</Button>}
          {run.available_actions.includes("cancel") && <AlertDialog open={cancelOpen} onOpenChange={(open) => { if (!actionLock.current) setCancelOpen(open); }}>
            <AlertDialogTrigger asChild><Button variant="ghost" size="sm" className="text-destructive hover:bg-destructive/10 hover:text-destructive" disabled={busy}><Square className="size-3.5" />取消</Button></AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader><AlertDialogTitle>取消任务？</AlertDialogTitle><AlertDialogDescription className="text-sm">已保存的结果会保留。</AlertDialogDescription></AlertDialogHeader>
              <AlertDialogFooter><AlertDialogCancel disabled={busy}>继续研究</AlertDialogCancel><AlertDialogAction disabled={busy} className="bg-destructive text-white hover:bg-destructive/90" onClick={(event) => { event.preventDefault(); void perform(() => api.cancel(run.id), "任务已取消。").then(() => setCancelOpen(false)); }}>{busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}确认取消</AlertDialogAction></AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>}
        </div>
      </div>
    </header>
    <div className="usage-row flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-y bg-muted/25 px-4 py-3 text-sm md:px-6" aria-label="资源使用量">
      <span className="text-muted-foreground">模型调用 <strong className="ml-1 font-medium tabular-nums text-foreground">{run.usage.calls.toLocaleString()} / {run.budgets.max_calls.toLocaleString()}</strong></span>
      <span className="text-muted-foreground">Token <strong className="ml-1 font-medium tabular-nums text-foreground">{run.usage.tokens.toLocaleString()} / {run.budgets.max_tokens.toLocaleString()}</strong></span>
      <span className="text-muted-foreground">CPU <strong className="ml-1 font-medium tabular-nums text-foreground">{formatDuration(run.usage.cpu_seconds)} / {formatDuration(run.budgets.cpu_seconds)}</strong></span>
      <Button variant="link" className="h-auto p-0 text-sm" onClick={() => chooseTab("settings")}>调整预算</Button>
    </div>
    <Tabs value={tab} onValueChange={(value) => chooseTab(value as Tab)} className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="shrink-0 overflow-x-auto border-b px-4 md:px-6">
        <TabsList className="run-tabs h-12 w-max justify-start gap-5 rounded-none bg-transparent p-0" aria-label="任务视图">
          {tabs.map((item) => <TabsTrigger key={item.key} value={item.key} className="h-full rounded-none border-b-2 border-transparent px-1 py-3 text-sm text-muted-foreground shadow-none transition-colors data-[state=active]:border-foreground data-[state=active]:bg-transparent data-[state=active]:text-foreground data-[state=active]:shadow-none">{item.label}</TabsTrigger>)}
        </TabsList>
      </div>
      {(error || actionError || run.error || run.workflow_version === "legacy-8-v1" || (run.pending_approval && tab !== "flow")) && <div className="max-h-40 shrink-0 space-y-2 overflow-y-auto border-b px-4 py-3 text-sm md:px-6">
        {error && <p className="inline-error text-destructive" role="alert">{error}</p>}
        {actionError && <p className="inline-error text-destructive" role="alert">{actionError}</p>}
        {run.error && <div className="run-error-banner break-words text-destructive"><span>{run.error.message}</span></div>}
        {run.workflow_version === "legacy-8-v1" && <div className="legacy-notice flex flex-wrap items-center gap-3"><span className="text-muted-foreground">历史研究 · 原有 8 阶段流程</span><Button variant="outline" size="sm" disabled={busy} onClick={() => void perform(async () => { const cloned = await api.clone(run.id); onCreated(cloned); return cloned; }, "已创建新任务。")}>使用完整流程重新研究</Button></div>}
        {run.pending_approval && tab !== "flow" && <Button variant="ghost" size="sm" className="pending-review-link -ml-2" onClick={() => { setSelectedStage(run.pending_approval!.stage); chooseTab("flow"); }}>待审核：{run.stages.find((stage) => stage.key === run.pending_approval!.stage)?.title}<ChevronRight className="size-4" /></Button>}
      </div>}
      {tabs.map((item) => <TabsContent key={item.key} value={item.key} className={cn("tab-panel m-0 min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain p-4 outline-none md:p-6", item.key === "flow" && "flow-panel overflow-hidden p-0 md:p-0")}>
        {item.key === "flow" && <WorkflowPanel run={run} catalog={catalog} selected={selectedStage} onSelect={setSelectedStage} applySnapshot={applySnapshot} refresh={refresh} onNotice={onNotice} busy={busy} onIntervene={(instruction, restart) => perform(() => api.intervene(run.id, instruction, restart), "修改意见已提交。")} />}
        {item.key === "sources" && <SourcesPanel run={run} />}
        {item.key === "experiment" && <ExperimentPanel run={run} />}
        {item.key === "paper" && <PaperPanel run={run} />}
        {item.key === "files" && <FinalDeliverables run={run} onPaper={() => chooseTab("paper")} onHistory={() => chooseTab("history")} />}
        {item.key === "history" && <ArtifactsPanel run={run} />}
        {item.key === "settings" && settings}
      </TabsContent>)}
    </Tabs>
  </div>;
}

function WorkflowPanel({ run, catalog, selected, onSelect, applySnapshot, refresh, onNotice, busy, onIntervene }: {
  run: RunSnapshot; catalog: WorkflowCatalog | null; selected: string | null; onSelect: (key: string) => void;
  applySnapshot: (run: RunSnapshot) => void; refresh: () => Promise<RunSnapshot>; onNotice: (message: string) => void;
  busy: boolean; onIntervene: (instruction: string, restart: string) => Promise<boolean>;
}) {
  const stage = run.stages.find((item) => item.key === (selected ?? run.pending_approval?.stage ?? run.current_stage)) ?? run.stages[0];
  const groups = catalog?.workflow_version === run.workflow_version ? catalog.phases.map((phase) => ({ ...phase, stages: run.stages.filter((item) => item.phase === phase.key) })) : [{ key: "history", title: "阶段", stages: run.stages }];
  return <div className="workflow-layout flex h-full min-h-0 min-w-0 flex-col md:flex-row">
    <div className="shrink-0 border-b p-3 md:hidden">
      <Select value={stage?.key ?? ""} onValueChange={onSelect}>
        <SelectTrigger aria-label="研究阶段"><SelectValue placeholder="选择阶段" /></SelectTrigger>
        <SelectContent>{run.stages.map((item, index) => <SelectItem key={item.key} value={item.key}>{item.order ?? index + 1}. {item.title}{item.status === "waiting_for_user" ? " · 待审核" : item.status === "failed" ? " · 失败" : ""}</SelectItem>)}</SelectContent>
      </Select>
    </div>
    <nav className="workflow-stages hidden min-h-0 w-60 shrink-0 space-y-5 overflow-y-auto overscroll-contain border-r bg-muted/15 px-3 py-5 md:block" aria-label="研究阶段">
      {groups.map((phase) => <section key={phase.key} className="workflow-phase"><h2 className="mb-2 px-2 text-sm font-medium text-muted-foreground">{phase.title}</h2><div className="space-y-1">{phase.stages.map((item) => <Button key={item.key} variant="ghost" className={cn("stage-row h-auto min-h-9 w-full justify-start gap-2 px-2 py-2 text-left text-sm font-normal", stage?.key === item.key && "active bg-muted font-medium")} aria-pressed={stage?.key === item.key} onClick={() => onSelect(item.key)}>
        <span className={cn("stage-number flex size-5 shrink-0 items-center justify-center tabular-nums text-muted-foreground", `state-${item.status}`, item.status === "completed" && "text-emerald-700")}>
          {item.status === "completed" ? <Check className="size-4" /> : item.status === "running" ? <LoaderCircle className="size-4 animate-spin" /> : item.order ?? run.stages.indexOf(item) + 1}
        </span>
        <span className="flex-1 whitespace-normal">{item.title}</span>
        {item.status === "waiting_for_user" && <span className="stage-waiting shrink-0 text-sm text-amber-700">待审核</span>}
        {item.status === "failed" && <span className="stage-failed shrink-0 text-sm text-destructive">失败</span>}
        {(run.review_stages ?? []).includes(item.key) && run.mode === "auto" && item.status !== "waiting_for_user" && <CircleDot className="review-marker size-3.5 shrink-0 text-muted-foreground" aria-label="完成后审核"><title>完成后审核</title></CircleDot>}
      </Button>)}</div></section>)}
    </nav>
    <div className="workflow-detail min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain p-4 md:p-6" key={stage?.key}>
      <div className="mx-auto max-w-5xl space-y-6">
        {stage ? run.pending_approval?.stage === stage.key ? <ApprovalPanel key={run.pending_approval.id} run={run} onSnapshot={applySnapshot} onRefresh={refresh} onNotice={onNotice} /> : <section className="stage-detail space-y-5"><div className="content-heading flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-semibold">{stage.title}</h2><StageStatusBadge status={stage.status} /></div>{stage.report ? <StageReportView report={stage.report} run={run} /> : <StageContents run={run} stage={stage.key} />}</section> : <div className="empty-state py-12 text-center text-sm text-muted-foreground">暂无阶段</div>}
        {run.available_actions.includes("intervene") && <InterventionForm run={run} busy={busy} onSubmit={onIntervene} />}
      </div>
    </div>
  </div>;
}

function InterventionForm({ run, busy, onSubmit }: { run: RunSnapshot; busy: boolean; onSubmit: (instruction: string, restart: string) => Promise<boolean> }) {
  const [instruction, setInstruction] = useState("");
  const [restart, setRestart] = useState(run.current_stage ?? run.stages[0]?.key ?? "");
  const effective = run.stages.find((stage) => stage.key === run.stages.find((stage) => stage.key === restart)?.feedback_restart);
  return <details className="intervention-panel rounded-lg border p-4 text-sm" open={run.status === "failed"}>
    <summary className="cursor-pointer font-medium">修改并重新执行</summary>
    <form className="mt-5 space-y-4" onSubmit={(event) => { event.preventDefault(); if (instruction.trim()) void onSubmit(instruction.trim(), restart).then((success) => { if (success) setInstruction(""); }); }}>
      <div className="space-y-2"><Label htmlFor={`restart-${run.id}`}>重新执行阶段</Label><Select value={restart} onValueChange={setRestart} disabled={busy}><SelectTrigger id={`restart-${run.id}`} disabled={busy}><SelectValue /></SelectTrigger><SelectContent>{run.stages.map((stage) => <SelectItem key={stage.key} value={stage.key}>{stage.title}</SelectItem>)}</SelectContent></Select></div>
      <div className="space-y-2"><Label htmlFor={`instruction-${run.id}`}>修改内容</Label><Textarea id={`instruction-${run.id}`} rows={3} required maxLength={10000} value={instruction} onChange={(event) => setInstruction(event.target.value)} disabled={busy} /></div>
      {effective && effective.key !== restart && <p className="text-sm text-muted-foreground">将从「{effective.title}」重新执行，并重新编译、验证论文。</p>}
      <Button type="submit" disabled={busy || !instruction.trim()}>{busy && <LoaderCircle className="size-4 animate-spin" />}提交修改</Button>
    </form>
  </details>;
}
