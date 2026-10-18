import { useState } from "react";
import { Activity, ArrowDownToLine, ArrowRight, BookOpen, ChevronDown, FileCode2, FileText, FlaskConical, FolderOpen } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { resolveApiUrl } from "../api/client";
import type { ArtifactRecord, ResearchEvent, RunSnapshot, StageKey, StageStatus } from "../api/types";
import { StageReportView } from "./StageReport";
import { PaperDelivery, ExportButton } from "./Deliverables";

export function StageContents({ run, stage }: { run: RunSnapshot; stage: StageKey }) {
  switch (stage) {
    case "brief": return <StageObject value={run.brief} empty="课题梳理尚未生成。" />;
    case "literature": return run.sources.length ? <SourceCompactList sources={run.sources.slice(0, 3)} /> : <StageEmpty text="文献来源将在检索完成后显示。" />;
    case "plan": return <PlanSummary run={run} />;
    case "experiment": return <ExperimentSnapshot run={run} />;
    case "analysis": return <StageObject value={run.analysis} empty="分析结果尚未生成。" />;
    case "writing": return run.paper_markdown ? <div className="mini-paper markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{run.paper_markdown.slice(0, 1700)}</ReactMarkdown>{run.paper_markdown.length > 1700 && <span className="content-truncated">…</span>}</div> : <StageEmpty text="论文草稿将在写作阶段生成。" />;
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
  const fields: { label: string; value: string }[] = [
    { label: "数据集", value: datasetLabel(null, datasetId) },
  ];

  if (models.length) fields.push({ label: "比较模型", value: models.map(modelLabel).join("、") });
  if (sampleFractions.length) fields.push({ label: "训练样本比例", value: sampleFractions.map(formatPercent).join("、") });
  if (missingRates.length) fields.push({ label: "模拟缺失率", value: missingRates.map(formatPercent).join("、") });
  if (imputations.length) fields.push({ label: "缺失值处理", value: imputations.map(imputationLabel).join("、") });
  if (seeds.length) fields.push({ label: "随机种子", value: seeds.join("、") });
  if (testSize !== null) fields.push({ label: "留出测试集", value: formatPercent(testSize) });
  if (targetColumn) fields.push({ label: "目标列", value: targetColumn });

  return (
    <div className="experiment-digest plan-digest">
      <div className="experiment-facts plan-facts" aria-label="实验方案摘要">
        {fields.map((field) => <div className="experiment-fact" key={field.label}><span>{field.label}</span><strong>{field.value}</strong></div>)}
      </div>
    </div>
  );
}

function StageObject({ value, empty }: { value: unknown; empty: string }) {
  if (value === null || value === undefined) return <StageEmpty text={empty} />;
  const record = asRecord(value);
  if (!record || !Object.keys(record).length) return <div className="stage-object-text">{formatValue(value)}</div>;
  const entries = Object.entries(record).filter(([key]) => !key.startsWith("_")).slice(0, 8);
  return <div className="object-fields">{entries.map(([key, item]) => <div className="object-field" key={key}><span>{humanizeKey(key)}</span><div>{renderValue(item)}</div></div>)}</div>;
}

function StageEmpty({ text }: { text: string }) {
  return <div className="stage-empty"><p>{text}</p></div>;
}

function ExperimentSnapshot({ run }: { run: RunSnapshot }) {
  const experiment = asRecord(run.experiments);
  if (!experiment) return <StageEmpty text="实验结果将在 CPU 执行后显示。" />;
  const summary = objectRows(experiment.summary);
  return (
    <div className="experiment-snapshot">
      <ExperimentDigest experiment={experiment} datasetId={run.dataset} />
      {summary.length > 0 && (
        <div className="results-table-wrap">
          <div className="table-caption"><span>按种子汇总的条件均值</span><span>显示前 {Math.min(4, summary.length)} / {summary.length} 项</span></div>
          <ExperimentSummaryTable rows={summary.slice(0, 4)} compact />
        </div>
      )}
      <ExperimentRecordsLink artifact={findExperimentResultsArtifact(run.artifacts)} />
    </div>
  );
}

function InterventionHistory({ run }: { run: RunSnapshot }) {
  if (!run.interventions.length) return null;
  const interventions = [...run.interventions].reverse();
  const runEnded = ["completed", "failed", "cancelled"].includes(run.status);

  return (
    <section className="intervention-history" aria-labelledby="intervention-history-heading">
      <div className="intervention-history-heading"><strong id="intervention-history-heading">修订意见</strong><span>{interventions.length} 条</span></div>
      <ol className="intervention-history-list">
        {interventions.map((intervention) => {
          const restartStage = intervention.restart_from;
          const restartLabel = restartStage === "human_response"
            ? "人工确认回复"
            : isStageKey(restartStage)
              ? `从${stageTitle(restartStage, run)}重跑`
              : "阶段未标注";
          const effectiveAt = typeof intervention.effective_at === "string" && intervention.effective_at.trim()
            ? intervention.effective_at.trim()
            : null;
          const effectiveStage = effectiveAt ? interventionStageLabel(effectiveAt, run) : null;
          const stateLabel = effectiveAt
            ? `已生效${effectiveStage ? ` · ${effectiveStage}` : ""}`
            : runEnded ? "未到达应用节点" : "等待安全节点";

          return (
            <li className="intervention-history-item" key={intervention.id}>
              <div className="intervention-history-meta">
                <strong>修订 {intervention.revision_id}</strong>
                <span>{restartLabel}</span>
                <span className={`intervention-history-state ${effectiveAt ? "history-effective" : runEnded ? "history-inactive" : "history-pending"}`}>{stateLabel}</span>
                <time dateTime={intervention.created_at}>{formatLongDate(intervention.created_at)}</time>
              </div>
              <p>{intervention.instruction || "没有记录意见文本。"}</p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function EventLog({ events, stages }: { events: ResearchEvent[]; stages: RunSnapshot["stages"] }) {
  const [expanded, setExpanded] = useState(false);
  const visible = [...events].sort((a, b) => b.seq - a.seq).slice(0, expanded ? events.length : 12);
  return (
    <section className="event-log">
      <button className="event-log-heading" onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>
        <span className="event-log-icon"><Activity size={15} /></span><strong>执行记录</strong><span className="event-count">{events.length}</span><ChevronDown size={15} className={expanded ? "rotate-up" : ""} />
      </button>
      {visible.length ? <div className="event-items">{visible.map((event) => <EventRow key={`${event.revision_id}-${event.seq}`} event={event} stages={stages} />)}</div> : <p className="events-empty">工作流事件将在运行后出现在这里。</p>}
    </section>
  );
}

function EventRow({ event, stages }: { event: ResearchEvent; stages: RunSnapshot["stages"] }) {
  const description = eventDescription(event, stages);
  return <div className="event-row"><span className="event-time">{formatTime(event.timestamp)}</span><span className={`event-kind kind-${event.kind}`}>{eventLabel(event, stages)}</span><p>{description}</p><span className="event-seq">#{event.seq}</span></div>;
}

export function SourcesPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <WorkflowReportsPanel run={run} phases={["literature", "hypothesis"]} title="文献" icon={<BookOpen size={22} />} />;
  const sources = run.sources;
  return (
    <section className="content-section source-section">
      <div className="section-heading-row content-heading"><div><h2>文献来源</h2></div><span className="subtle-count">{sources.length} 条记录</span></div>
      {sources.length ? <div className="source-grid">{sources.map((source) => <SourceCard source={source} key={source.id} />)}</div> : <LargeEmpty icon={<BookOpen size={20} />} title="还没有文献来源" />}
    </section>
  );
}

function SourceCard({ source }: { source: RunSnapshot["sources"][number] }) {
  const url = safeExternalUrl(source.url);
  return (
    <article className="source-card">
      <div className="source-card-top"><span className={`verification-pill verification-${statusSlug(source.verification_status)}`}>{sourceStatusLabel(source.verification_status)}</span><span className="source-provider">{source.provider || "来源未标注"}</span></div>
      <h3>{source.title || "未命名来源"}</h3>
      <div className="source-meta">{source.authors?.slice(0, 3).join(", ") || "作者信息缺失"}{source.authors?.length > 3 ? " 等" : ""}{source.year ? ` · ${source.year}` : ""}</div>
      {source.abstract ? <p className="source-abstract">{source.abstract}</p> : <p className="source-abstract muted">没有可用摘要。</p>}
      <div className="source-card-footer"><span><BookOpen size={13} />{{ metadata: "书目信息", abstract: "已查阅摘要", full_text: "已查阅全文", fulltext: "已查阅全文", fulltext_excerpt: "已查阅全文片段" }[source.available_text_scope] || "查阅范围见来源记录"}</span>{url && <a href={url} target="_blank" rel="noreferrer">查看来源 <ArrowRight size={13} /></a>}</div>
      {source.doi && <div className="source-doi">DOI <span>{source.doi}</span></div>}
    </article>
  );
}

function SourceCompactList({ sources }: { sources: RunSnapshot["sources"] }) {
  return <div className="source-compact-list">{sources.map((source) => <div className="source-compact-row" key={source.id}><span className="source-compact-mark"><BookOpen size={14} /></span><div><strong>{source.title}</strong><span>{source.year ?? "年份未核实"} · {sourceStatusLabel(source.verification_status)}</span></div></div>)}<div className="compact-more">{sources.length === 3 ? "显示最近 3 条来源" : "来源记录"}</div></div>;
}

export function ExperimentPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <GeneratedExperimentPanel run={run} />;
  const experiment = asRecord(run.experiments);
  const summary = objectRows(experiment?.summary);
  const figures = run.artifacts.filter((artifact) => artifact.kind === "figure" && artifact.state === "valid");
  const resultArtifact = findExperimentResultsArtifact(run.artifacts);
  const conditionFailures = objectRows(experiment?.condition_failures);
  return (
    <section className="content-section experiment-section">
      <div className="section-heading-row content-heading"><div><h2>实验结果</h2></div><span className="subtle-count">{experiment ? experimentStatusLabel(experiment.status) : run.current_stage === "experiment" ? "实验进行中" : "等待实验"}</span></div>
      {experiment ? (
        <>
          <ExperimentDigest experiment={experiment} datasetId={run.dataset} />
          {summary.length ? (
            <div className="results-table-wrap">
              <div className="table-caption"><span>跨种子条件对照</span><span>显示前 {Math.min(12, summary.length)} / {summary.length} 项</span></div>
              <ExperimentSummaryTable rows={summary.slice(0, 12)} />
            </div>
          ) : <div className="no-table-note"><Activity size={16} />暂无可汇总的测量条件；如有部分逐次结果，可下载原始实验记录查看。</div>}
          {conditionFailures.length > 0 && <div className="experiment-warning">{conditionFailures.length} 项条件未能完成，汇总仅包含已保存的测量结果。</div>}
          <ExperimentRecordsLink artifact={resultArtifact} />
          {figures.length > 0 && <FigureGallery artifacts={figures} />}
        </>
      ) : <LargeEmpty icon={<FlaskConical size={20} />} title="实验尚未执行" />}
    </section>
  );
}

function GeneratedExperimentPanel({ run }: { run: RunSnapshot }) {
  return <WorkflowReportsPanel run={run} phases={["experiment_design", "experiment_execution", "analysis"]} title="实验" icon={<FlaskConical size={22} />} />;
}

function WorkflowReportsPanel({ run, phases, title, icon }: { run: RunSnapshot; phases: string[]; title: string; icon: React.ReactNode }) {
  const stages = run.stages.filter((stage) => phases.includes(stage.phase ?? ""));
  const saved = stages.filter((stage) => stage.report);
  const visible = stages.filter((stage) => stage.report || stage.status !== "pending");
  const latestReport = saved.at(-1)?.key;
  return <section className="content-section workflow-reports-section"><div className="section-heading-row content-heading"><div><h2>{title}</h2></div><span className="subtle-count">{saved.length} 份已保存汇报</span></div>
    {visible.length ? visible.map((stage) => <details className="experiment-report" key={stage.key} open={stage.key === run.current_stage || stage.key === latestReport}><summary>{stage.title}<StageStatusBadge status={stage.status} /></summary>{stage.report ? <StageReportView report={stage.report} run={run} /> : <p className="report-muted">{stage.detail || "本阶段状态已更新，汇报和文件会在后端登记完成后显示。"}</p>}</details>) : <LargeEmpty icon={icon} title="相关阶段汇报尚未登记" />}
  </section>;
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
  const derivedRequested = [models.length, imputations.length, sampleFractions.length, missingRates.length, seeds.length].every((count) => count > 0)
    ? models.length * imputations.length * sampleFractions.length * missingRates.length * seeds.length
    : null;
  const requestedCount = numberValue(experiment.requested_conditions) ?? derivedRequested;
  const completedCount = numberValue(experiment.completed_conditions) ?? measurements.length;
  const recordCount = numberValue(dataset?.rows);
  const featureCount = numberValue(dataset?.features);
  const classCount = numberValue(dataset?.classes);
  const testSize = numberValue(plan?.test_size);
  const protocol = [
    sampleFractions.length ? `训练比例 ${sampleFractions.map(formatPercent).join("、")}` : null,
    missingRates.length ? `模拟缺失 ${missingRates.map(formatPercent).join("、")}` : null,
    imputations.length ? `${imputations.map(imputationLabel).join("、")}` : null,
    seeds.length ? `随机种子 ${seeds.join("、")}` : null,
    testSize !== null ? `留出测试集 ${formatPercent(testSize)}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="experiment-digest">
      <div className="experiment-facts">
        <div className="experiment-fact"><span>数据集</span><strong>{datasetLabel(dataset, datasetId)}</strong><span>{[recordCount !== null ? `${recordCount.toLocaleString()} 条记录` : null, featureCount !== null ? `${featureCount} 项特征` : null, classCount !== null ? `${classCount} 个类别` : null].filter(Boolean).join(" · ") || "数据规模未记录"}</span></div>
        <div className="experiment-fact"><span>比较模型</span><strong>{models.length ? models.map(modelLabel).join("、") : "模型未记录"}</strong><span>{imputations.length ? `预处理：${imputations.map(imputationLabel).join("、")}` : "预处理方式未记录"}</span></div>
        <div className="experiment-fact"><span>测量进度</span><strong>{requestedCount !== null ? `${completedCount} / ${requestedCount} 次拟合` : `${completedCount} 次拟合`}</strong><span>{summaries.length} 项条件 · {seeds.length || "—"} 个随机种子</span></div>
      </div>
      {protocol && <p className="experiment-protocol">{protocol}</p>}
    </div>
  );
}

function ExperimentSummaryTable({ rows, compact = false }: { rows: Record<string, unknown>[]; compact?: boolean }) {
  if (!rows.length) return null;
  return (
    <div className={`data-table-scroll experiment-summary-scroll ${compact ? "data-table-compact" : ""}`}>
      <table className="experiment-summary-table">
        <thead><tr><th>比较条件</th><th>训练比例</th><th>缺失率</th><th>准确率（均值 ± 标准差）</th><th>宏平均 F1（均值 ± 标准差）</th><th>拟合与预测</th><th>种子数</th></tr></thead>
        <tbody>{rows.map((row, index) => (
          <tr key={typeof row.condition_id === "string" ? row.condition_id : `${String(row.model)}-${String(row.sample_fraction)}-${String(row.missing_rate)}-${index}`}>
            <td>{modelLabel(row.model)} · {imputationLabel(row.imputation)}</td>
            <td>{formatPercent(row.sample_fraction)}</td>
            <td>{formatPercent(row.missing_rate)}</td>
            <td>{formatMeanSpread(row.mean_accuracy, row.std_accuracy)}</td>
            <td>{formatMeanSpread(row.mean_macro_f1, row.std_macro_f1)}</td>
            <td>{formatSeconds(row.mean_fit_predict_seconds)}</td>
            <td>{formatValue(row.n_seeds)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function ExperimentRecordsLink({ artifact }: { artifact: ArtifactRecord | undefined }) {
  return (
    <div className="experiment-records-link">
      
      {artifact ? <a href={safeArtifactPath(artifact)} download><ArrowDownToLine size={14} />下载完整实验记录</a> : <span>可在成果文件中查看已保存记录。</span>}
    </div>
  );
}

export function PaperPanel({ run }: { run: RunSnapshot }) {
  const paper = run.paper_markdown;
  return <PaperDelivery run={run} legacyPaper={paper ? <details className="legacy-manuscript" open><summary>历史文本版本</summary><article className="paper-preview markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: ({ src, alt }) => { const artifact = findFigureArtifact(src, run.artifacts); return artifact ? <img src={safeArtifactPath(artifact)} alt={alt ?? artifact.name} loading="lazy" /> : <span>该图表未关联到历史文件。</span>; } }}>{paper}</ReactMarkdown></article></details> : undefined} />;
}

export function ArtifactsPanel({ run }: { run: RunSnapshot }) {
  const [filter, setFilter] = useState("all");
  const artifacts = run.artifacts.filter((artifact) => filter === "all" || artifact.stage === filter);
  return <section className="content-section artifacts-section"><div className="section-heading-row content-heading"><div><h2>过程文件与历史版本</h2></div>{run.workflow_version === "legacy-8-v1" && <ExportButton run={run} />}</div>
    <label className="history-filter">按阶段查看<select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">全部阶段</option>{run.stages.map((stage) => <option key={stage.key} value={stage.key}>{stage.title}</option>)}</select></label>
    {artifacts.length ? <div className="artifact-list">{artifacts.map((artifact) => <ArtifactRow artifact={artifact} key={artifact.id} title={stageTitle(artifact.stage, run)} />)}</div> : <LargeEmpty icon={<FolderOpen size={20} />} title="暂无过程文件" />}
    <InterventionHistory run={run} /><EventLog events={run.events} stages={run.stages} />
  </section>;
}

function ArtifactPreview({ artifacts }: { artifacts: ArtifactRecord[] }) {
  const useful = artifacts.filter((item) => item.state === "valid").slice(0, 4);
  if (!useful.length) return <StageEmpty text="研究产物会在各阶段完成后生成。" />;
  return <div className="artifact-preview-list">{useful.map((artifact) => <a href={safeArtifactPath(artifact)} className="artifact-preview-item" key={artifact.id}><ArtifactIcon kind={artifact.kind} /><span>{artifact.name}</span><ArrowDownToLine size={14} /></a>)}</div>;
}

function ArtifactRow({ artifact, title }: { artifact: ArtifactRecord; title: string }) {
  const isFigure = artifact.kind === "figure";
  return (
    <div className={`artifact-row artifact-${artifact.state}`}>
      <span className="artifact-icon"><ArtifactIcon kind={artifact.kind} /></span>
      <div className="artifact-main"><strong>{artifact.name}</strong><span>{kindLabel(artifact.kind)} <i /> {title} <i /> 修订 {artifact.revision_id}</span></div>
      <span className={`artifact-state artifact-state-${artifact.state}`}>{artifact.state === "valid" ? "有效" : artifact.state === "stale" ? "已过期" : "生成失败"}</span>
      {artifact.state !== "failed" && <a className="artifact-download icon-button" href={safeArtifactPath(artifact)} download title={`下载 ${artifact.name}`} aria-label={`下载 ${artifact.name}`}><ArrowDownToLine size={16} /></a>}
      {isFigure && <span className="artifact-figure-marker" aria-label="图表文件"><Activity size={12} /></span>}
    </div>
  );
}

function FigureGallery({ artifacts }: { artifacts: ArtifactRecord[] }) {
  const previews = previewFigureArtifacts(artifacts);
  if (!previews.length) return null;
  return <div className="figure-gallery"><div className="section-subheading"><h3>实验图表</h3><span>{previews.length} 张预览</span></div><div className="figure-grid">{previews.map((artifact) => <figure className="figure-card" key={artifact.id}><a href={safeArtifactPath(artifact)} target="_blank" rel="noreferrer"><img src={safeArtifactPath(artifact)} alt={artifact.name} loading="lazy" /><span className="figure-open"><ArrowRight size={15} /></span></a><figcaption>{artifact.name}</figcaption></figure>)}</div></div>;
}

function LargeEmpty({ icon, title }: { icon: React.ReactNode; title: string }) {
  return <div className="large-empty"><div className="large-empty-icon">{icon}</div><h3>{title}</h3></div>;
}

export function StatusBadge({ status }: { status: RunSnapshot["status"] }) {
  return <span className={`status-badge status-badge-${status}`}><span />{statusLabel(status)}</span>;
}

export function StageStatusBadge({ status }: { status: StageStatus }) {
  return <span className={`stage-status-badge stage-status-${status}`}><span />{stageStatusLabel(status)}</span>;
}

function ArtifactIcon({ kind }: { kind: string }) {
  if (kind.includes("paper") || kind.includes("latex")) return <FileText size={17} />;
  if (kind.includes("code") || kind.includes("json")) return <FileCode2 size={17} />;
  if (kind.includes("figure")) return <Activity size={17} />;
  if (kind.includes("source") || kind.includes("evidence") || kind.includes("bib")) return <BookOpen size={17} />;
  return <FolderOpen size={17} />;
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

function renderValue(value: unknown) {
  if (Array.isArray(value)) return <span>{formatValue(value)}</span>;
  const nested = asRecord(value);
  if (nested) return <span>{formatValue(nested)}</span>;
  return <span>{formatValue(value)}</span>;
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
  const labels: Record<RunSnapshot["status"], string> = { queued: "排队中", running: "研究中", waiting_for_user: "等待确认", pausing: "正在暂停", paused: "已暂停", completed: "已完成", failed: "失败", cancelled: "已取消" };
  return labels[status] ?? status;
}

export function stageStatusLabel(status: StageStatus) {
  const labels: Record<StageStatus, string> = { pending: "待开始", running: "进行中", completed: "已完成", failed: "失败", stale: "需更新", waiting_for_user: "待确认" };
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

function statusSlug(value: string) {
  return value.toLowerCase().replace(/[^a-z0-9_-]/g, "-");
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

