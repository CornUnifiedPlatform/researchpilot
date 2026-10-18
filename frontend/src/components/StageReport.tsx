import { ArrowDownToLine, CheckCircle2, Clock3, FileText, X } from "lucide-react";
import { resolveApiUrl } from "../api/client";
import type { ArtifactRecord, RunSnapshot, StageCheck, StageReport as Report } from "../api/types";

export function CheckList({ checks }: { checks: StageCheck[] }) {
  if (!checks.length) return null;
  const labels = { passed: "通过", failed: "未通过", pending: "待检查" };
  return <ul className="check-list">{checks.map((check, index) => <li key={`${check.name}-${index}`} className={`check-${check.status}`}>
    {check.status === "passed" ? <CheckCircle2 size={15} /> : check.status === "failed" ? <X size={15} /> : <Clock3 size={15} />}
    <div><strong>{check.name}</strong><span>{check.detail}</span></div><small>{labels[check.status]}</small>
  </li>)}</ul>;
}

export function OutputLinks({ artifacts }: { artifacts: ArtifactRecord[] }) {
  return <div className="report-output-list">{artifacts.map((artifact) => <a key={artifact.id} href={resolveApiUrl(artifact.download_url)} download>
    <FileText size={16} /><span>{artifact.name}</span><ArrowDownToLine size={15} />
  </a>)}</div>;
}

export function StageReportView({ report, run }: { report: Report; run: RunSnapshot }) {
  const artifacts = report.artifact_ids.flatMap((id) => {
    const artifact = run.artifacts.find((item) => item.id === id);
    return artifact ? [artifact] : [];
  });
  return <div className="stage-report">
    <p className="report-summary">{report.summary}</p>
    {report.findings.length > 0 && <section><h3>本阶段发现</h3><ul>{report.findings.map((finding, index) => <li key={index}>{finding}</li>)}</ul></section>}
    {report.changes_from_previous.length > 0 && <section><h3>本次修改</h3><ul>{report.changes_from_previous.map((change, index) => <li key={index}>{change}</li>)}</ul></section>}
    {report.limitations.length > 0 && <section className="report-limitations"><h3>局限与待解决事项</h3><ul>{report.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul></section>}
    {report.checks.length > 0 && <section><h3>检查结果</h3><CheckList checks={report.checks} /></section>}
    <section><h3>阶段文件 <small>{artifacts.length} 项</small></h3>{artifacts.length ? <OutputLinks artifacts={artifacts} /> : <p className="report-muted">本阶段未登记可下载文件。</p>}</section>
    <p className="report-meta">结果修订 {report.revision_id} · {new Date(report.created_at).toLocaleString("zh-CN")}</p>
  </div>;
}
