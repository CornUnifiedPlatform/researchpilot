import { ArrowDownToLine, CheckCircle2, Clock3, FileText, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { resolveApiUrl } from "../api/client";
import type { ArtifactRecord, RunSnapshot, StageCheck, StageReport as Report } from "../api/types";
import { MarkdownContent } from "./MarkdownContent";

export function CheckList({ checks }: { checks: StageCheck[] }) {
  if (!checks.length) return null;
  const labels = { passed: "通过", failed: "未通过", pending: "待检查" };
  return <ul className="check-list divide-y rounded-md border">{checks.map((check, index) => <li key={`${check.name}-${index}`} className={`check-${check.status} flex items-start gap-3 p-4 text-sm`}>
    {check.status === "passed" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-700" /> : check.status === "failed" ? <X className="mt-0.5 size-4 shrink-0 text-red-700" /> : <Clock3 className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
    <div className="min-w-0 flex-1 space-y-1"><strong className="font-medium [overflow-wrap:anywhere]">{check.name}</strong><p className="whitespace-pre-wrap text-sm leading-6 text-muted-foreground [overflow-wrap:anywhere]">{check.detail}</p></div>
    <span className={cn("shrink-0", check.status === "failed" ? "text-red-700" : "text-muted-foreground")}>{labels[check.status]}</span>
  </li>)}</ul>;
}

export function OutputLinks({ artifacts }: { artifacts: ArtifactRecord[] }) {
  return <div className="report-output-list min-w-0 divide-y rounded-md border">{artifacts.map((artifact) => <Button key={artifact.id} variant="ghost" asChild className="h-auto min-h-11 w-full justify-start rounded-none px-4 py-3 text-left font-normal first:rounded-t-md last:rounded-b-md">
    <a href={resolveApiUrl(artifact.download_url)} download><FileText className="size-4 shrink-0 text-muted-foreground" /><span className="min-w-0 flex-1 whitespace-normal [overflow-wrap:anywhere]">{artifact.name}</span><ArrowDownToLine className="size-4 shrink-0 text-muted-foreground" /></a>
  </Button>)}</div>;
}

function ReportSection({ title, items }: { title: string; items: string[] }) {
  return <section className="min-w-0 space-y-3"><h3 className="text-base font-semibold">{title}</h3><div className="space-y-4">{items.map((item, index) => <MarkdownContent key={index}>{item}</MarkdownContent>)}</div></section>;
}

export function StageReportView({ report, run }: { report: Report; run: RunSnapshot }) {
  const artifacts = report.artifact_ids.flatMap((id) => {
    const artifact = run.artifacts.find((item) => item.id === id);
    return artifact ? [artifact] : [];
  });
  return <div className="stage-report min-w-0 space-y-7">
    <MarkdownContent className="report-summary">{report.summary}</MarkdownContent>
    {report.findings.length > 0 && <ReportSection title="发现" items={report.findings} />}
    {report.changes_from_previous.length > 0 && <ReportSection title="本次修改" items={report.changes_from_previous} />}
    {report.limitations.length > 0 && <ReportSection title="局限与待解决事项" items={report.limitations} />}
    {report.checks.length > 0 && <section className="space-y-3"><h3 className="text-base font-semibold">检查结果</h3><CheckList checks={report.checks} /></section>}
    {artifacts.length > 0 && <section className="min-w-0 space-y-3"><h3 className="text-base font-semibold">阶段文件</h3><OutputLinks artifacts={artifacts} /></section>}
    <p className="report-meta border-t pt-4 text-sm text-muted-foreground">结果修订 {report.revision_id} · {new Date(report.created_at).toLocaleString("zh-CN")}</p>
  </div>;
}
