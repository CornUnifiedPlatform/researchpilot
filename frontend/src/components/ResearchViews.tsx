import { useState } from "react";
import { Activity, ArrowDownToLine, ArrowUpRight, BookOpen, ChevronDown, FileCode2, FileText, FlaskConical, FolderOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { resolveApiUrl } from "../api/client";
import type { ArtifactRecord, ResearchEvent, RunSnapshot, StageKey, StageStatus } from "../api/types";
import { StageReportView } from "./StageReport";
import { PaperDelivery, ExportButton } from "./Deliverables";
import { MarkdownContent } from "./MarkdownContent";

const sectionClass = "mx-auto w-full min-w-0 max-w-5xl space-y-6 p-4 md:p-6";
const headingClass = "flex flex-wrap items-center justify-between gap-3";

export function StageContents({ run, stage }: { run: RunSnapshot; stage: StageKey }) {
  switch (stage) {
    case "brief": return <StageObject value={run.brief} empty="课题梳理尚未生成。" />;
    case "literature": return run.sources.length ? <SourceCompactList sources={run.sources} /> : <StageEmpty text="文献来源将在检索完成后显示。" />;
    case "plan": return <PlanSummary run={run} />;
    case "experiment": return <ExperimentSnapshot run={run} />;
    case "analysis": return <StageObject value={run.analysis} empty="分析结果尚未生成。" />;
    case "writing": return run.paper_markdown ? <MarkdownContent>{run.paper_markdown}</MarkdownContent> : <StageEmpty text="论文草稿将在写作阶段生成。" />;
    case "review": return <StageObject value={run.review} empty="证据核查将在论文生成后开始。" />;
    case "export": return <ArtifactPreview artifacts={run.artifacts} />;
    default: return <StageEmpty text="暂无阶段报告" />;
  }
}

function PlanSummary({ run }: { run: RunSnapshot }) {
  const plan = asRecord(run.plan);
  if (!plan) return <StageEmpty text="研究方案尚未生成。" />;
  const datasetId = typeof plan.dataset === "string" ? plan.dataset : run.dataset;
  const models = stringValues(plan.models);
  const sampleFractions = numberValues(plan.sample_fractions);
  const missingRates = numberValues(plan.missing_rates);
  const imputations = stringValues(plan.imputations);
  const seeds = numberValues(plan.seeds);
  const testSize = numberValue(plan.test_size);
  const targetColumn = typeof plan.target_column === "string" ? plan.target_column.trim() : "";
  const fields: { label: string; value: string }[] = [{ label: "数据集", value: datasetLabel(null, datasetId) }];
  if (models.length) fields.push({ label: "比较模型", value: models.map(modelLabel).join("、") });
  if (sampleFractions.length) fields.push({ label: "训练样本比例", value: sampleFractions.map(formatPercent).join("、") });
  if (missingRates.length) fields.push({ label: "模拟缺失率", value: missingRates.map(formatPercent).join("、") });
  if (imputations.length) fields.push({ label: "缺失值处理", value: imputations.map(imputationLabel).join("、") });
  if (seeds.length) fields.push({ label: "随机种子", value: seeds.join("、") });
  if (testSize !== null) fields.push({ label: "留出测试集", value: formatPercent(testSize) });
  if (targetColumn) fields.push({ label: "目标列", value: targetColumn });
  return <dl className="divide-y rounded-md border px-4 text-sm" aria-label="实验方案摘要">{fields.map((field) => <div className="grid gap-1 py-3 sm:grid-cols-[150px_1fr] sm:gap-4" key={field.label}><dt className="text-muted-foreground">{field.label}</dt><dd className="min-w-0 [overflow-wrap:anywhere]">{field.value}</dd></div>)}</dl>;
}

function StageObject({ value, empty }: { value: unknown; empty: string }) {
  if (value === null || value === undefined) return <StageEmpty text={empty} />;
  const record = asRecord(value);
  if (!record || !Object.keys(record).length) return <MarkdownContent>{formatValue(value)}</MarkdownContent>;
  const entries = Object.entries(record).filter(([key]) => !key.startsWith("_"));
  return <dl className="divide-y">{entries.map(([key, item]) => <div className="space-y-2 py-4 first:pt-0" key={key}><dt className="text-sm font-medium">{humanizeKey(key)}</dt><dd className="min-w-0"><MarkdownContent>{formatValue(item)}</MarkdownContent></dd></div>)}</dl>;
}

function StageEmpty({ text }: { text: string }) {
  return <p className="stage-empty py-8 text-sm text-muted-foreground">{text}</p>;
}

function ExperimentSnapshot({ run }: { run: RunSnapshot }) {
  const experiment = asRecord(run.experiments);
  if (!experiment) return <StageEmpty text="实验结果将在 CPU 执行后显示。" />;
  const summary = objectRows(experiment.summary);
  return <div className="experiment-snapshot min-w-0 space-y-5"><ExperimentDigest experiment={experiment} datasetId={run.dataset} />{summary.length > 0 && <div className="min-w-0 space-y-3"><h3 className="text-base font-medium">按种子汇总的条件均值</h3><ExperimentSummaryTable rows={summary} /></div>}<ExperimentRecordsLink artifact={findExperimentResultsArtifact(run.artifacts)} /></div>;
}

function InterventionHistory({ run }: { run: RunSnapshot }) {
  if (!run.interventions.length) return null;
  const interventions = [...run.interventions].reverse();
  const runEnded = ["completed", "failed", "cancelled"].includes(run.status);
  return <section className="intervention-history space-y-3" aria-labelledby="intervention-history-heading">
    <h3 id="intervention-history-heading" className="text-base font-semibold">修订意见</h3>
    <ol className="divide-y rounded-md border">{interventions.map((intervention) => {
      const restartStage = intervention.restart_from;
      const restartLabel = restartStage === "human_response" ? "人工确认回复" : isStageKey(restartStage) ? `从${stageTitle(restartStage, run)}重跑` : "阶段未标注";
      const effectiveAt = typeof intervention.effective_at === "string" && intervention.effective_at.trim() ? intervention.effective_at.trim() : null;
      const effectiveStage = effectiveAt ? interventionStageLabel(effectiveAt, run) : null;
      const stateLabel = effectiveAt ? `已生效${effectiveStage ? ` · ${effectiveStage}` : ""}` : runEnded ? "未到达应用节点" : "等待安全节点";
      return <li className="intervention-history-item space-y-3 p-4" key={intervention.id}><div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm"><strong className="font-medium">修订 {intervention.revision_id}</strong><span>{restartLabel}</span><span className="text-muted-foreground">{stateLabel}</span><time className="text-muted-foreground sm:ml-auto" dateTime={intervention.created_at}>{formatLongDate(intervention.created_at)}</time></div><p className="whitespace-pre-wrap text-base leading-7 [overflow-wrap:anywhere]">{intervention.instruction || "没有记录意见文本。"}</p></li>;
    })}</ol>
  </section>;
}

function EventLog({ events, stages }: { events: ResearchEvent[]; stages: RunSnapshot["stages"] }) {
  const [expanded, setExpanded] = useState(false);
  const visible = [...events].sort((a, b) => b.seq - a.seq).slice(0, expanded ? events.length : 12);
  return <section className="event-log min-w-0 space-y-3">
    <div className={headingClass}><h3 className="text-base font-semibold">执行记录</h3>{events.length > 12 && <Button variant="ghost" size="sm" onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>{expanded ? "收起" : `查看全部 ${events.length} 条`}<ChevronDown className={cn("size-4", expanded && "rotate-180")} /></Button>}</div>
    {visible.length ? <div className="event-items divide-y rounded-md border">{visible.map((event) => <EventRow key={`${event.revision_id}-${event.seq}`} event={event} stages={stages} />)}</div> : <p className="py-6 text-sm text-muted-foreground">暂无执行记录</p>}
  </section>;
}

function EventRow({ event, stages }: { event: ResearchEvent; stages: RunSnapshot["stages"] }) {
  return <div className="event-row grid gap-x-4 gap-y-2 p-4 text-sm sm:grid-cols-[44px_120px_minmax(0,1fr)_48px]"><time className="text-muted-foreground">{formatTime(event.timestamp)}</time><span className="font-medium">{eventLabel(event, stages)}</span><p className="min-w-0 leading-6 text-muted-foreground [overflow-wrap:anywhere]">{eventDescription(event, stages)}</p><span className="text-muted-foreground sm:text-right">#{event.seq}</span></div>;
}

export function SourcesPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <WorkflowReportsPanel run={run} phases={["literature", "hypothesis"]} title="文献" icon={<BookOpen className="size-5" />} />;
  const sources = run.sources;
  return <section className={cn("content-section source-section", sectionClass)}><div className={headingClass}><h2 className="text-xl font-semibold">文献来源</h2><span className="text-sm text-muted-foreground">{sources.length} 条记录</span></div>{sources.length ? <div className="divide-y rounded-lg border">{sources.map((source) => <SourceCard source={source} key={source.id} />)}</div> : <LargeEmpty icon={<BookOpen className="size-5" />} title="还没有文献来源" />}</section>;
}

function SourceCard({ source }: { source: RunSnapshot["sources"][number] }) {
  const url = safeExternalUrl(source.url);
  const scope = { metadata: "书目信息", abstract: "已查阅摘要", full_text: "已查阅全文", fulltext: "已查阅全文", fulltext_excerpt: "已查阅全文片段" }[source.available_text_scope] || "查阅范围见来源记录";
  return <article className="source-card min-w-0 space-y-3 p-5">
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground"><span>{sourceStatusLabel(source.verification_status)} · {source.provider || "来源未标注"}</span><span>{scope}</span></div>
    <h3 className="text-base leading-7 font-semibold [overflow-wrap:anywhere]">{source.title || "未命名来源"}</h3>
    <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">{source.authors?.join(", ") || "作者信息缺失"}{source.year ? ` · ${source.year}` : ""}</p>
    <p className="text-base leading-7 [overflow-wrap:anywhere]">{source.abstract || "没有可用摘要。"}</p>
    <div className="flex flex-wrap items-center justify-between gap-3">{source.doi && <p className="min-w-0 text-sm text-muted-foreground [overflow-wrap:anywhere]">DOI {source.doi}</p>}{url && <Button variant="outline" size="sm" asChild><a href={url} target="_blank" rel="noreferrer">查看来源 <ArrowUpRight /></a></Button>}</div>
  </article>;
}

function SourceCompactList({ sources }: { sources: RunSnapshot["sources"] }) {
  return <div className="divide-y">{sources.map((source) => <div className="flex gap-3 py-4 first:pt-0" key={source.id}><BookOpen className="mt-1 size-4 shrink-0 text-muted-foreground" /><div className="min-w-0 space-y-1"><p className="font-medium leading-7 [overflow-wrap:anywhere]">{source.title}</p><p className="text-sm text-muted-foreground">{source.year ?? "年份未核实"} · {sourceStatusLabel(source.verification_status)}</p></div></div>)}</div>;
}

export function ExperimentPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <WorkflowReportsPanel run={run} phases={["experiment_design", "experiment_execution", "analysis"]} title="实验" icon={<FlaskConical className="size-5" />} />;
  const experiment = asRecord(run.experiments);
  const summary = objectRows(experiment?.summary);
  const figures = run.artifacts.filter((artifact) => artifact.kind === "figure" && artifact.state === "valid");
  const resultArtifact = findExperimentResultsArtifact(run.artifacts);
  const conditionFailures = objectRows(experiment?.condition_failures);
  return <section className={cn("content-section experiment-section", sectionClass)}>
    <div className={headingClass}><h2 className="text-xl font-semibold">实验结果</h2><span className="text-sm text-muted-foreground">{experiment ? experimentStatusLabel(experiment.status) : run.current_stage === "experiment" ? "实验进行中" : "等待实验"}</span></div>
    {experiment ? <><ExperimentDigest experiment={experiment} datasetId={run.dataset} />{summary.length ? <div className="min-w-0 space-y-3"><h3 className="text-base font-medium">跨种子条件对照</h3><ExperimentSummaryTable rows={summary} /></div> : <p className="text-sm text-muted-foreground">暂无可汇总的测量条件；如有部分逐次结果，可下载原始实验记录查看。</p>}{conditionFailures.length > 0 && <p className="text-sm text-amber-800">{conditionFailures.length} 项条件未能完成，汇总仅包含已保存的测量结果。</p>}<ExperimentRecordsLink artifact={resultArtifact} />{figures.length > 0 && <FigureGallery artifacts={figures} />}</> : <LargeEmpty icon={<FlaskConical className="size-5" />} title="实验尚未执行" />}
  </section>;
}

function WorkflowReportsPanel({ run, phases, title, icon }: { run: RunSnapshot; phases: string[]; title: string; icon: React.ReactNode }) {
  const stages = run.stages.filter((stage) => phases.includes(stage.phase ?? ""));
  const saved = stages.filter((stage) => stage.report);
  const visible = stages.filter((stage) => stage.report || stage.status !== "pending");
  const latestReport = saved.at(-1)?.key;
  return <section className={cn("content-section workflow-reports-section", sectionClass)}><div className={headingClass}><h2 className="text-xl font-semibold">{title}</h2><span className="text-sm text-muted-foreground">{saved.length} 份报告</span></div>{visible.length ? <div className="space-y-4">{visible.map((stage) => <details className="experiment-report min-w-0 rounded-lg border" key={stage.key} open={stage.key === run.current_stage || stage.key === latestReport}><summary className="cursor-pointer p-4 font-medium"><span className="inline-flex max-w-full flex-wrap items-center gap-3 align-middle">{stage.title}<StageStatusBadge status={stage.status} /></span></summary><div className="min-w-0 border-t p-4 md:p-6">{stage.report ? <StageReportView report={stage.report} run={run} /> : <p className="text-sm text-muted-foreground">{stage.detail || "本阶段状态已更新，汇报和文件会在后端登记完成后显示。"}</p>}</div></details>)}</div> : <LargeEmpty icon={icon} title="相关阶段汇报尚未登记" />}</section>;
}

function ExperimentDigest({ experiment, datasetId }: { experiment: Record<string, unknown>; datasetId: string }) {
  const dataset = asRecord(experiment.dataset);
  const plan = asRecord(experiment.plan);
  const summaries = objectRows(experiment.summary);
  const measurements = objectRows(experiment.rows);
  const models = stringValues(plan?.models);
  const imputations = stringValues(plan?.imputations);
  const sampleFractions = numberValues(plan?.sample_fractions);
  const missingRates = numberValues(plan?.missing_rates);
  const seeds = numberValues(plan?.seeds);
  const derivedRequested = [models.length, imputations.length, sampleFractions.length, missingRates.length, seeds.length].every((count) => count > 0) ? models.length * imputations.length * sampleFractions.length * missingRates.length * seeds.length : null;
  const requestedCount = numberValue(experiment.requested_conditions) ?? derivedRequested;
  const completedCount = numberValue(experiment.completed_conditions) ?? measurements.length;
  const recordCount = numberValue(dataset?.rows);
  const featureCount = numberValue(dataset?.features);
  const classCount = numberValue(dataset?.classes);
  const testSize = numberValue(plan?.test_size);
  const protocol = [sampleFractions.length ? `训练比例 ${sampleFractions.map(formatPercent).join("、")}` : null, missingRates.length ? `模拟缺失 ${missingRates.map(formatPercent).join("、")}` : null, imputations.length ? `${imputations.map(imputationLabel).join("、")}` : null, seeds.length ? `随机种子 ${seeds.join("、")}` : null, testSize !== null ? `留出测试集 ${formatPercent(testSize)}` : null].filter(Boolean).join(" · ");
  return <div className="experiment-digest space-y-4"><dl className="grid gap-5 rounded-md border p-4 text-sm md:grid-cols-3"><div className="min-w-0 space-y-2"><dt className="text-muted-foreground">数据集</dt><dd className="font-medium">{datasetLabel(dataset, datasetId)}</dd><dd className="text-muted-foreground">{[recordCount !== null ? `${recordCount.toLocaleString()} 条记录` : null, featureCount !== null ? `${featureCount} 项特征` : null, classCount !== null ? `${classCount} 个类别` : null].filter(Boolean).join(" · ") || "数据规模未记录"}</dd></div><div className="min-w-0 space-y-2"><dt className="text-muted-foreground">比较模型</dt><dd className="font-medium [overflow-wrap:anywhere]">{models.length ? models.map(modelLabel).join("、") : "模型未记录"}</dd><dd className="text-muted-foreground">{imputations.length ? `预处理：${imputations.map(imputationLabel).join("、")}` : "预处理方式未记录"}</dd></div><div className="space-y-2"><dt className="text-muted-foreground">测量进度</dt><dd className="font-medium">{requestedCount !== null ? `${completedCount} / ${requestedCount} 次拟合` : `${completedCount} 次拟合`}</dd><dd className="text-muted-foreground">{summaries.length} 项条件 · {seeds.length || "—"} 个随机种子</dd></div></dl>{protocol && <p className="text-sm leading-6 text-muted-foreground [overflow-wrap:anywhere]">{protocol}</p>}</div>;
}

function ExperimentSummaryTable({ rows }: { rows: Record<string, unknown>[] }) {
  if (!rows.length) return null;
  return <div className="data-table-scroll min-w-0 max-w-full overflow-hidden rounded-md border"><Table className="experiment-summary-table whitespace-nowrap"><TableHeader><TableRow><TableHead>比较条件</TableHead><TableHead>训练比例</TableHead><TableHead>缺失率</TableHead><TableHead>准确率（均值 ± 标准差）</TableHead><TableHead>宏平均 F1（均值 ± 标准差）</TableHead><TableHead>拟合与预测</TableHead><TableHead>种子数</TableHead></TableRow></TableHeader><TableBody>{rows.map((row, index) => <TableRow key={typeof row.condition_id === "string" ? row.condition_id : `${String(row.model)}-${String(row.sample_fraction)}-${String(row.missing_rate)}-${index}`}><TableCell>{modelLabel(row.model)} · {imputationLabel(row.imputation)}</TableCell><TableCell>{formatPercent(row.sample_fraction)}</TableCell><TableCell>{formatPercent(row.missing_rate)}</TableCell><TableCell>{formatMeanSpread(row.mean_accuracy, row.std_accuracy)}</TableCell><TableCell>{formatMeanSpread(row.mean_macro_f1, row.std_macro_f1)}</TableCell><TableCell>{formatSeconds(row.mean_fit_predict_seconds)}</TableCell><TableCell>{formatValue(row.n_seeds)}</TableCell></TableRow>)}</TableBody></Table></div>;
}

function ExperimentRecordsLink({ artifact }: { artifact: ArtifactRecord | undefined }) {
  return artifact ? <Button variant="outline" asChild><a href={safeArtifactPath(artifact)} download><ArrowDownToLine />下载完整实验记录</a></Button> : null;
}

export function PaperPanel({ run }: { run: RunSnapshot }) {
  const paper = run.paper_markdown;
  return <PaperDelivery run={run} legacyPaper={paper ? <details className="legacy-manuscript min-w-0 rounded-md border p-4" open><summary className="cursor-pointer text-sm font-medium">历史文本版本</summary><MarkdownContent className="paper-preview mt-5" overrides={{ img: ({ src, alt }) => { const artifact = findFigureArtifact(src, run.artifacts); return artifact ? <img className="my-4 h-auto max-w-full rounded-md" src={safeArtifactPath(artifact)} alt={alt ?? artifact.name} loading="lazy" /> : <span>该图表未关联到历史文件。</span>; } }}>{paper}</MarkdownContent></details> : undefined} />;
}

export function ArtifactsPanel({ run }: { run: RunSnapshot }) {
  const [filter, setFilter] = useState("all");
  const artifacts = run.artifacts.filter((artifact) => filter === "all" || artifact.stage === filter);
  return <section className={cn("content-section artifacts-section", sectionClass)}><div className={headingClass}><h2 className="text-xl font-semibold">过程文件与历史版本</h2>{run.workflow_version === "legacy-8-v1" && <ExportButton run={run} />}</div>
    <div className="history-filter flex flex-wrap items-center gap-3"><Label htmlFor="history-stage-filter">按阶段查看</Label><Select value={filter} onValueChange={setFilter}><SelectTrigger id="history-stage-filter" className="w-full sm:w-64"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">全部阶段</SelectItem>{run.stages.map((stage) => <SelectItem key={stage.key} value={stage.key}>{stage.title}</SelectItem>)}</SelectContent></Select></div>
    {artifacts.length ? <div className="artifact-list min-w-0 overflow-hidden rounded-md border"><Table><TableHeader><TableRow><TableHead>文件</TableHead><TableHead className="hidden md:table-cell">阶段</TableHead><TableHead>修订</TableHead><TableHead>状态</TableHead><TableHead><span className="sr-only">下载</span></TableHead></TableRow></TableHeader><TableBody>{artifacts.map((artifact) => <ArtifactRow artifact={artifact} key={artifact.id} title={stageTitle(artifact.stage, run)} />)}</TableBody></Table></div> : <LargeEmpty icon={<FolderOpen className="size-5" />} title="暂无过程文件" />}
    <InterventionHistory run={run} /><EventLog events={run.events} stages={run.stages} />
  </section>;
}

function ArtifactPreview({ artifacts }: { artifacts: ArtifactRecord[] }) {
  const useful = artifacts.filter((item) => item.state === "valid");
  if (!useful.length) return <StageEmpty text="研究产物会在各阶段完成后生成。" />;
  return <div className="divide-y rounded-md border">{useful.map((artifact) => <Button variant="ghost" asChild className="h-auto min-h-11 w-full justify-start rounded-none px-4 py-3 text-left font-normal" key={artifact.id}><a href={safeArtifactPath(artifact)} download><ArtifactIcon kind={artifact.kind} /><span className="min-w-0 flex-1 whitespace-normal [overflow-wrap:anywhere]">{artifact.name}</span><ArrowDownToLine className="shrink-0" /></a></Button>)}</div>;
}

function ArtifactRow({ artifact, title }: { artifact: ArtifactRecord; title: string }) {
  return <TableRow className={`artifact-row artifact-${artifact.state}`}><TableCell><div className="flex min-w-0 items-start gap-3"><span className="mt-0.5 hidden text-muted-foreground sm:block"><ArtifactIcon kind={artifact.kind} /></span><div className="artifact-main min-w-0 space-y-1"><p className="max-w-80 font-medium [overflow-wrap:anywhere]">{artifact.name}</p><p className="text-muted-foreground">{kindLabel(artifact.kind)}</p></div></div></TableCell><TableCell className="hidden md:table-cell">{title}</TableCell><TableCell>{artifact.revision_id}</TableCell><TableCell className="whitespace-nowrap text-muted-foreground">{artifact.state === "valid" ? "有效" : artifact.state === "stale" ? "已过期" : "生成失败"}</TableCell><TableCell>{artifact.state !== "failed" && <Button variant="ghost" size="icon" asChild><a href={safeArtifactPath(artifact)} download title={`下载 ${artifact.name}`} aria-label={`下载 ${artifact.name}`}><ArrowDownToLine /></a></Button>}</TableCell></TableRow>;
}

function FigureGallery({ artifacts }: { artifacts: ArtifactRecord[] }) {
  const previews = previewFigureArtifacts(artifacts);
  if (!previews.length) return null;
  return <div className="figure-gallery min-w-0 space-y-3"><h3 className="text-base font-semibold">实验图表</h3><div className="grid gap-4 lg:grid-cols-2">{previews.map((artifact) => <figure className="figure-card min-w-0 overflow-hidden rounded-md border" key={artifact.id}><a href={safeArtifactPath(artifact)} target="_blank" rel="noreferrer"><img className="h-auto w-full" src={safeArtifactPath(artifact)} alt={artifact.name} loading="lazy" /></a><figcaption className="border-t px-4 py-3 text-sm [overflow-wrap:anywhere]">{artifact.name}</figcaption></figure>)}</div></div>;
}

function LargeEmpty({ icon, title }: { icon: React.ReactNode; title: string }) {
  return <div className="large-empty flex min-h-40 flex-col items-center justify-center gap-3 rounded-lg border border-dashed p-8 text-center text-muted-foreground">{icon}<p className="text-sm">{title}</p></div>;
}

export function StatusBadge({ status }: { status: RunSnapshot["status"] }) {
  return <span className={`status-badge status-badge-${status}`}><span />{statusLabel(status)}</span>;
}

export function StageStatusBadge({ status }: { status: StageStatus }) {
  return <span className={`stage-status-badge stage-status-${status}`}><span />{stageStatusLabel(status)}</span>;
}

function ArtifactIcon({ kind }: { kind: string }) {
  if (kind.includes("paper") || kind.includes("latex")) return <FileText className="size-4 shrink-0" />;
  if (kind.includes("code") || kind.includes("json")) return <FileCode2 className="size-4 shrink-0" />;
  if (kind.includes("figure")) return <Activity className="size-4 shrink-0" />;
  if (kind.includes("source") || kind.includes("evidence") || kind.includes("bib")) return <BookOpen className="size-4 shrink-0" />;
  return <FolderOpen className="size-4 shrink-0" />;
}
function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function objectRows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    const record = asRecord(item);
    return record ? [record] : [];
  });
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function stringValues(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && Boolean(item.trim())) : [];
}

function numberValues(value: unknown): number[] {
  return Array.isArray(value) ? value.filter((item): item is number => typeof item === "number" && Number.isFinite(item)) : [];
}

function datasetLabel(dataset: Record<string, unknown> | null, datasetId: string) {
  const id = typeof dataset?.id === "string" ? dataset.id : datasetId;
  if (id === "auto") return "按课题设计数据与实验";
  if (id === "wine") return "Wine 葡萄酒识别数据集";
  if (id === "digits") return "Digits 手写数字数据集";
  if (id === "upload" || datasetId.startsWith("upload:")) return "用户上传数据集";
  return typeof dataset?.name === "string" && dataset.name.trim() ? dataset.name : "数据集未标注";
}

function modelLabel(value: unknown) {
  if (typeof value !== "string" || !value.trim()) return "未标注模型";
  const normalized = value.trim().toLowerCase();
  const labels: Record<string, string> = {
    logistic_regression: "逻辑回归",
    "logistic regression": "逻辑回归",
    random_forest: "随机森林",
    "random forest": "随机森林",
  };
  return labels[normalized] ?? value.replaceAll("_", " ");
}

function imputationLabel(value: unknown) {
  if (typeof value !== "string" || !value.trim()) return "未标注插补";
  const normalized = value.trim().toLowerCase();
  const labels: Record<string, string> = {
    median: "中位数插补",
    mean: "均值插补",
    most_frequent: "众数插补",
    knn: "KNN 插补",
  };
  return labels[normalized] ?? `${value.replaceAll("_", " ")} 插补`;
}

function formatPercent(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "—" : new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 1 }).format(numeric);
}

function formatMeanSpread(meanValue: unknown, spreadValue: unknown) {
  const mean = numberValue(meanValue);
  if (mean === null) return "—";
  const spread = numberValue(spreadValue);
  return spread === null ? formatPercent(mean) : `${formatPercent(mean)} ± ${formatPercent(spread)}`;
}

function formatSeconds(value: unknown) {
  const seconds = numberValue(value);
  if (seconds === null) return "—";
  if (seconds < 1) return `${(seconds * 1000).toFixed(1)} 毫秒`;
  if (seconds < 60) return `${seconds.toFixed(2)} 秒`;
  return `${Math.floor(seconds / 60)} 分 ${(seconds % 60).toFixed(1)} 秒`;
}

function experimentStatusLabel(value: unknown) {
  if (value === "completed") return "测量完成";
  if (value === "running") return "测量进行中";
  if (value === "failed") return "测量未完成";
  return "测量已保存";
}

function findExperimentResultsArtifact(artifacts: ArtifactRecord[]) {
  return artifacts.find((artifact) => artifact.stage === "experiment"
    && artifact.state === "valid"
    && (artifact.name.toLowerCase() === "results.json" || artifact.relative_path.toLowerCase().endsWith("/results.json")));
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof value === "boolean") return value ? "是" : "否";
  if (Array.isArray(value)) return value.map((item) => formatValue(item)).join("、");
  return JSON.stringify(value);
}

function humanizeKey(value: string) {
  return value.replaceAll("_", " ").replace(/\b[a-z]/g, (letter) => letter.toUpperCase()).replace(/\bCpu\b/g, "CPU").replace(/\bId\b/g, "ID");
}

function safeExternalUrl(value: string | null | undefined) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function safeArtifactPath(artifact: ArtifactRecord) { return resolveApiUrl(artifact.download_url); }

function findFigureArtifact(source: string | undefined, artifacts: ArtifactRecord[]) {
  if (!source) return undefined;
  if (source.startsWith("/api/artifacts/")) {
    const artifactId = source.slice("/api/artifacts/".length).split(/[?#]/)[0];
    return artifacts.find((artifact) => artifact.id === artifactId && artifact.kind === "figure" && artifact.state === "valid");
  }
  let path = source;
  try { path = decodeURIComponent(source); } catch { /* preserve the original path */ }
  const normalized = path.replaceAll("\\", "/").replace(/^\.\//, "").replace(/^\//, "");
  return [...artifacts].sort((left, right) => right.revision_id - left.revision_id).find((artifact) => {
    if (artifact.kind !== "figure" || artifact.state !== "valid") return false;
    const candidate = artifact.relative_path.replaceAll("\\", "/");
    return candidate === normalized || candidate.endsWith(`/${normalized}`) || artifact.name === normalized;
  });
}

function previewFigureArtifacts(artifacts: ArtifactRecord[]) {
  const supported = new Map<string, { artifact: ArtifactRecord; priority: number }>();
  const priorityByExtension: Record<string, number> = { png: 4, svg: 3, webp: 2, jpg: 1, jpeg: 1 };
  for (const artifact of artifacts) {
    if (artifact.kind !== "figure" || artifact.state !== "valid") continue;
    const path = artifact.relative_path || artifact.name;
    const extension = path.split(".").at(-1)?.toLowerCase() ?? "";
    const priority = priorityByExtension[extension];
    if (!priority) continue;
    const filename = artifact.name || path.split("/").at(-1) || path;
    const basename = filename.slice(0, filename.lastIndexOf("."));
    const existing = supported.get(basename);
    if (!existing || artifact.revision_id > existing.artifact.revision_id ||
      (artifact.revision_id === existing.artifact.revision_id && priority > existing.priority)) {
      supported.set(basename, { artifact, priority });
    }
  }
  return [...supported.values()].map((entry) => entry.artifact);
}

export function statusLabel(status: RunSnapshot["status"]) {
  const labels: Record<RunSnapshot["status"], string> = { queued: "排队中", running: "研究中", waiting_for_user: "待审核", pausing: "正在暂停", paused: "已暂停", completed: "已完成", failed: "失败", cancelled: "已取消" };
  return labels[status] ?? status;
}

export function stageStatusLabel(status: StageStatus) {
  const labels: Record<StageStatus, string> = { pending: "待开始", running: "进行中", completed: "已完成", failed: "失败", stale: "需更新", waiting_for_user: "待审核" };
  return labels[status] ?? status;
}

export function stageTitle(stage: StageKey, run?: Pick<RunSnapshot, "stages">) {
  return run?.stages.find((item) => item.key === stage)?.title ?? "研究阶段";
}

function sourceStatusLabel(value: string) {
  const normalized = value.toLowerCase();
  if (["verified", "resolved", "confirmed"].includes(normalized)) return "标识已核实";
  if (["unverified", "candidate", "unresolved"].includes(normalized)) return "候选来源";
  if (normalized.includes("abstract")) return "摘要可用";
  return value || "状态未标注";
}

function kindLabel(kind: string) {
  const labels: Record<string, string> = { paper_markdown: "Markdown 论文", paper_pdf: "PDF 论文", latex: "LaTeX 源码", bibtex: "参考文献", figure: "实验图表", results_csv: "实验数据", experiment_code: "实验代码", plan_json: "研究计划", evidence_json: "证据记录", source_json: "来源记录" };
  return labels[kind] ?? kind.replaceAll("_", " ");
}

function briefTitle(brief: unknown) {
  const record = asRecord(brief);
  const title = record?.title;
  return typeof title === "string" && title.trim() ? title.trim() : null;
}

export function displayRunTitle(run: RunSnapshot) {
  const title = briefTitle(run.brief);
  if (title) return title;
  const topic = run.topic.trim();
  return topic.length > 100 ? `${topic.slice(0, 97).trimEnd()}…` : topic || "未命名研究";
}

function eventLabel(event: ResearchEvent, stages: RunSnapshot["stages"]) {
  if (event.stage) return stageTitle(event.stage, { stages });
  const labels: Record<string, string> = {
    run_settings_updated: "设置已更新",
    run_queued: "已排队",
    run_started: "研究启动",
    run_completed: "研究完成",
    run_failed: "研究失败",
    run_cancelled: "研究取消",
    run_paused: "研究暂停",
    run_resumed: "研究恢复",
    run_interrupted: "运行中断",
    pause_requested: "暂停请求",
    cancel_requested: "取消请求",
    revision_queued: "修订排队",
    intervention_received: "收到研究意见",
    human_prompt: "人工确认",
    human_reply_sent: "回复已提交",
    artifact_created: "成果已保存",
    model_fallback: "模型切换",
    paper_pdf_failed: "PDF 未生成",
    swarmflow_workflow_started: "智能体启动",
    swarmflow_workflow_completed: "智能体完成",
    swarmflow_workflow_failed: "智能体失败",
    swarmflow_phase: "阶段进度",
    swarmflow_agent_started: "角色启动",
    swarmflow_agent_completed: "角色完成",
    swarmflow_agent_failed: "角色失败",
    swarmflow_human_prompt: "人工确认",
    swarmflow_human_replied: "收到回复",
    literature_tool_completed: "文献检索",
  };
  return labels[event.kind] ?? "研究进度";
}

function eventDescription(event: ResearchEvent, stages: RunSnapshot["stages"]) {
  const payload = event.payload;
  const count = typeof payload.result_count === "number" ? payload.result_count : null;
  const name = typeof payload.name === "string" ? payload.name : null;
  const revision = typeof payload.revision === "number" ? payload.revision : null;
  const restartFrom = isStageKey(payload.restart_from) ? stageTitle(payload.restart_from, { stages }) : null;
  const worker = typeof payload.label === "string" ? payload.label : null;
  const workerNames: Record<string, string> = {
    research_problem_formulator: "课题梳理员",
    literature_researcher: "文献研究员",
    experiment_designer: "实验设计员",
    scientific_writer: "科研写作员",
    evidence_reviewer: "证据核查员",
    researcher_review: "研究者确认",
  };
  const role = worker ? workerNames[worker] ?? "研究智能体" : "研究智能体";

  switch (event.kind) {
    case "run_settings_updated": return "运行模式、审核节点或预算已更新。";
    case "run_queued": return "研究任务已创建，等待本机工作流启动。";
    case "run_started": return "本轮研究已开始执行。";
    case "run_completed": return "研究流程已完成。";
    case "run_failed": return "研究流程未能完成；已保存的成果仍可查看并恢复。";
    case "run_cancelled": return "研究已取消，已生成的成果会保留。";
    case "run_paused": return "研究已暂停，可从已保存的阶段继续。";
    case "run_resumed": return "研究已恢复执行。";
    case "run_interrupted": return "服务中断了本轮执行；请检查已保存的阶段成果后再继续。";
    case "pause_requested": return "已请求暂停，将在安全节点生效。";
    case "cancel_requested": return "已请求取消，正在等待当前步骤结束。";
    case "revision_queued": return `修订${revision ? ` ${revision}` : ""}已排队${restartFrom ? `，将从${restartFrom}重新执行` : ""}。`;
    case "intervention_received": return `已收到研究意见${restartFrom ? `，将从${restartFrom}开始更新` : "，将在安全节点应用更新"}。`;
    case "human_prompt":
    case "swarmflow_human_prompt": return "研究已到达人工确认点，正在等待回复。";
    case "human_reply_sent":
    case "swarmflow_human_replied": return "已收到研究者回复，继续执行当前阶段。";
    case "stage_report_saved": return "阶段汇报和文件已保存。";
    case "stage_approval_required": return "请审阅本阶段结果，明确认可或提出修改。";
    case "stage_approved": return "本次阶段结果已获认可。";
    case "stage_changes_requested": return "修改意见已保存，本阶段将重新执行。";
    case "publication_ready": return "论文与完整成果包已经通过最终验证。";
    case "stage_started": return "阶段开始执行。";
    case "stage_completed": return "阶段已完成。";
    case "artifact_created": return name ? `已保存成果：${name}` : "已保存阶段成果。";
    case "model_fallback": return "首选模型暂不可用，已切换到配置的备用模型。";
    case "paper_pdf_failed": return "PDF 未能编译；Markdown 与 LaTeX 源文件仍可查看。";
    case "swarmflow_workflow_started": return "智能体已开始处理当前阶段。";
    case "swarmflow_workflow_completed": return "智能体已返回阶段结果，研究服务正在校验并保存。";
    case "swarmflow_workflow_failed": return "智能体未能完成当前阶段，请检查阶段状态后恢复。";
    case "swarmflow_phase": return "智能体正在处理当前阶段。";
    case "swarmflow_agent_started": return `${role}开始工作。`;
    case "swarmflow_agent_completed": return `${role}已完成本阶段工作。`;
    case "swarmflow_agent_failed": return `${role}未能完成本阶段工作。`;
    case "literature_tool_completed": return `文献检索返回 ${count ?? 0} 条候选来源。`;
    default: return "研究进度已更新。";
  }
}

function isStageKey(value: unknown): value is StageKey {
  return typeof value === "string" && value.length > 0;
}

function interventionStageLabel(value: string, run: RunSnapshot) {
  if (value === "plan_review") return "方案确认点";
  if (value === "human_response") return "人工确认";
  return isStageKey(value) ? `${stageTitle(value, run)}阶段` : null;
}

function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "--:--" : new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(date);
}

export function formatLongDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "时间未知" : new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(date);
}

export function formatDuration(value: number) {
  if (!Number.isFinite(value) || value <= 0) return "0 秒";
  if (value < 60) return `${Math.round(value)} 秒`;
  const minutes = Math.floor(value / 60);
  const seconds = Math.round(value % 60);
  return seconds ? `${minutes} 分 ${seconds} 秒` : `${minutes} 分钟`;
}

