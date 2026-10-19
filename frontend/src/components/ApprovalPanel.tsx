import { useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError } from "../api/client";
import type { RunSnapshot, StageDecision } from "../api/types";
import { StageReportView } from "./StageReport";

type PendingDecision = { action: "approve" | "revise"; body: StageDecision };
function readPending(key: string): PendingDecision | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || "null") as PendingDecision | null;
    return value && ["approve", "revise"].includes(value.action) && typeof value.body?.idempotency_key === "string" ? value : null;
  } catch { return null; }
}
function savePending(key: string, value: PendingDecision | null) {
  try { if (value) sessionStorage.setItem(key, JSON.stringify(value)); else sessionStorage.removeItem(key); }
  catch { /* Memory retains the exact command if browser storage is unavailable. */ }
}

// Parent keys this component by approval ID: feedback always belongs to one saved result.
export function ApprovalPanel({ run, onSnapshot, onRefresh, onNotice }: {
  run: RunSnapshot;
  onSnapshot: (run: RunSnapshot) => void;
  onRefresh: () => Promise<RunSnapshot>;
  onNotice: (message: string) => void;
}) {
  const gate = run.pending_approval;
  const stage = run.stages.find((item) => item.key === gate?.stage);
  const storageKey = `researchpilot:decision:${run.id}:${gate?.id}`;
  const [pending, setPending] = useState<PendingDecision | null>(() => readPending(storageKey));
  const [instruction, setInstruction] = useState(pending?.body.instruction ?? "");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  if (!gate || !stage) return null;
  const report = stage.report;
  const matching = report?.id === gate.report_id && report.execution_id === gate.execution_id && report.revision_id === gate.revision_id;
  const actionable = matching && gate.status === "pending" && run.status === "waiting_for_user";

  const submit = async (decision: PendingDecision) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError(null);
    setConflict(false);
    setPending(decision);
    savePending(storageKey, decision);
    try {
      const result = await api.decide(run.id, gate.stage, decision.action, decision.body);
      savePending(storageKey, null);
      setPending(null);
      onSnapshot(result.run);
      const restartTitle = result.run.stages.find((item) => item.key === result.run.current_stage)?.title;
      onNotice(result.replayed ? "上次提交已确认，未重复执行。" : decision.action === "approve" ? "已批准，任务继续执行。" : `修改意见已保存，${restartTitle ? `将从「${restartTitle}」重新执行` : "将更新受影响的阶段"}。`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "提交未完成。");
      // A transport/5xx failure may follow a committed command. Preserve the exact key/body.
      if (reason instanceof ApiError && reason.status >= 400 && reason.status < 500) {
        savePending(storageKey, null);
        setPending(null);
        setConflict(true);
      }
      try { await onRefresh(); } catch { /* Keep the original command error. */ }
    } finally { busyRef.current = false; setBusy(false); }
  };
  const decide = (action: "approve" | "revise") => {
    if (!actionable || pending || !stage.allowed_actions.includes(action)) return;
    void submit({ action, body: {
      approval_id: gate.id, expected_revision: gate.revision_id, execution_id: gate.execution_id,
      idempotency_key: crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) => value.toString(16).padStart(2, "0")).join(""), ...(action === "revise" ? { instruction: instruction.trim() } : {}),
    } });
  };
  const next = run.stages.find((item) => item.key === report?.next_stage);
  const restart = run.stages.find((item) => item.key === stage.feedback_restart);
  const revisionEffect = restart && restart.key !== stage.key
    ? `提交修改会返回「${restart.title}」，重新编译并验证论文。` : null;
  return <section className="approval-panel space-y-5" aria-labelledby="approval-heading">
    <div className="content-heading approval-heading flex flex-wrap items-center justify-between gap-3"><h2 id="approval-heading" className="text-lg font-semibold">{stage.title}</h2><span className="stage-waiting inline-flex items-center gap-2 text-sm text-amber-700"><span className="size-1.5 rounded-full bg-amber-500" />待审核</span></div>
    {matching && report ? <StageReportView report={report} run={run} /> : <p role="status" className="text-sm text-muted-foreground">正在同步本次阶段汇报，请刷新后确认。</p>}
    {run.status === "paused" && <p className="approval-note rounded-md border p-4 text-sm">研究已暂停。恢复后仍需单独确认这份汇报。</p>}
    {actionable && <div className="approval-decisions space-y-3 rounded-lg border bg-background p-4">
      {revisionEffect && <p className="text-sm text-muted-foreground">{revisionEffect}</p>}
      <Label htmlFor={`feedback-${gate.id}`}>修改意见</Label>
      <Textarea id={`feedback-${gate.id}`} rows={3} maxLength={10000} value={instruction} onChange={(event) => setInstruction(event.target.value)} disabled={busy || Boolean(pending)} />
      <div className="approval-buttons flex flex-wrap items-center justify-end gap-2">
        <Button type="button" variant="outline" disabled={busy || Boolean(pending) || conflict || !instruction.trim() || !stage.allowed_actions.includes("revise")} onClick={() => decide("revise")}><RefreshCw className="size-4" />提交修改</Button>
        <Button type="button" disabled={busy || Boolean(pending) || conflict || !stage.allowed_actions.includes("approve")} onClick={() => decide("approve")}><CheckCircle2 className="size-4" />{gate.candidate_id && !next ? "批准并交付论文" : "批准并继续"}</Button>
      </div>
    </div>}
    {pending && <div className="decision-retry space-y-3 rounded-lg border bg-muted/30 p-4 text-sm" role="status"><p>{busy ? "正在确认提交结果…" : "上次提交结果尚未确认。可以重试同一次提交，避免重复审批或重复修订。"}</p><Button type="button" variant="outline" disabled={busy} onClick={() => void submit(pending)}>{busy ? <LoaderCircle className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}重试上次提交</Button></div>}
    {error && <div className="inline-error flex flex-wrap items-center gap-3 rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{error}{conflict && <Button type="button" variant="link" onClick={() => void onRefresh().then(() => { setConflict(false); setError(null); }).catch(() => undefined)}>刷新最新汇报</Button>}</div>}
  </section>;
}
