import { useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, MessageSquareText, RefreshCw } from "lucide-react";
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
      onNotice(result.replayed ? "上次提交已确认，未重复执行。" : decision.action === "approve" ? "已认可本次结果，研究将按流程继续。" : `修改意见已保存，${restartTitle ? `将从「${restartTitle}」重新执行` : "将更新受影响的阶段"}；新结果仍需逐步确认。`);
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
    ? `要求修改会返回「${restart.title}」，更新受影响的内容并重新编译、验证论文；重新执行的阶段都需要再次确认。`
    : restart
      ? "要求修改会重新执行本阶段并更新受影响的后续成果，之后再次等待你的确认。"
      : "要求修改会按研究流程重新执行受影响的阶段，更新后的结果需要再次确认。";
  return <section className="approval-panel" aria-labelledby="approval-heading">
    <div className="approval-heading"><MessageSquareText size={21} /><div><span className="section-kicker">阶段汇报 · 等待你的决定</span><h2 id="approval-heading">{stage.title}</h2></div></div>
    {matching && report ? <StageReportView report={report} run={run} /> : <p role="status">正在同步本次阶段汇报，请刷新后确认。</p>}
    {run.status === "paused" && <p className="approval-note">研究已暂停。恢复后仍需单独确认这份汇报。</p>}
    {actionable && <div className="approval-decisions">
      <p>认可后{next ? `进入「${next.title}」` : gate.candidate_id ? "完成最终验证并交付这份论文" : "按研究流程继续"}。{revisionEffect}</p>
      <label htmlFor={`feedback-${gate.id}`}>修改意见</label>
      <textarea id={`feedback-${gate.id}`} rows={3} maxLength={10000} value={instruction} onChange={(event) => setInstruction(event.target.value)} disabled={busy || Boolean(pending)} placeholder="指出需要补充的证据、调整的方法或修改的内容…" />
      <div className="approval-buttons">
        <button className="secondary-button" disabled={busy || Boolean(pending) || conflict || !instruction.trim() || !stage.allowed_actions.includes("revise")} onClick={() => decide("revise")}><RefreshCw size={16} />提出修改并重做</button>
        <button className="primary-button small-primary" disabled={busy || Boolean(pending) || conflict || !stage.allowed_actions.includes("approve")} onClick={() => decide("approve")}><CheckCircle2 size={16} />{gate.candidate_id && !next ? "认可并交付论文" : "认可并继续"}</button>
      </div>
    </div>}
    {pending && <div className="decision-retry" role="status"><p>{busy ? "正在确认提交结果…" : "上次提交结果尚未确认。可以重试同一次提交，避免重复审批或重复修订。"}</p><button className="secondary-button" disabled={busy} onClick={() => void submit(pending)}>{busy ? <LoaderCircle className="spin" size={15} /> : <RefreshCw size={15} />}重试上次提交</button></div>}
    {error && <div className="inline-error" role="alert">{error}{conflict && <button className="text-action" onClick={() => void onRefresh().then(() => { setConflict(false); setError(null); }).catch(() => undefined)}>刷新最新汇报</button>}</div>}
  </section>;
}
