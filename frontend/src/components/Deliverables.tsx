import { useRef, useState } from "react";
import { ArrowDownToLine, ArrowUpRight, FileText, FolderOpen, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { api, resolveApiUrl } from "../api/client";
import type { RunSnapshot } from "../api/types";
import { CheckList, OutputLinks } from "./StageReport";

const publicationLabels = { unavailable: "尚未生成", draft: "候选稿 · 待最终确认", blocked: "检查未通过", ready: "正式成果" };

export function PaperDelivery({ run, legacyPaper }: { run: RunSnapshot; legacyPaper?: React.ReactNode }) {
  const delivery = run.deliverables;
  const pdf = delivery.primary_pdf;
  const preview = pdf?.preview_url;
  const readerUrl = preview ? new URL(resolveApiUrl(preview)) : null;
  if (readerUrl && !readerUrl.hash) readerUrl.hash = "view=FitH&navpanes=0";
  const legacy = run.workflow_version === "legacy-8-v1";
  const sources = delivery.groups.find((group) => group.key === "paper")?.artifacts.filter((artifact) => artifact.id !== pdf?.id) ?? [];
  return <section className="content-section paper-section mx-auto w-full min-w-0 max-w-6xl space-y-6 p-4 md:p-6">
    <div className="content-heading flex flex-wrap items-center justify-between gap-3"><h2 className="text-xl font-semibold">{legacy ? "历史论文" : "论文"}</h2>{pdf && <Button variant="outline" asChild><a href={resolveApiUrl(pdf.download_url)} download><ArrowDownToLine />下载 PDF</a></Button>}</div>
    <PublicationState run={run} unavailableLabel="尚未生成 PDF" />
    {pdf ? <div className="pdf-viewer min-w-0 overflow-hidden rounded-lg border">
      <div className="pdf-toolbar flex flex-wrap items-center justify-between gap-2 border-b bg-muted/40 px-4 py-2 text-sm"><span className="flex min-w-0 items-center gap-2 [overflow-wrap:anywhere]"><FileText className="size-4 shrink-0" />{pdf.name}</span><Button variant="ghost" size="sm" asChild><a href={resolveApiUrl(preview || pdf.download_url)} target="_blank" rel="noreferrer">打开 PDF <ArrowUpRight /></a></Button></div>
      {preview ? <iframe className="h-[70dvh] min-h-80 w-full border-0" key={pdf.id} src={readerUrl!.href} title={`${legacy ? "历史" : delivery.status === "ready" ? "正式" : "候选稿"}论文 PDF`} /> : <p className="p-6 text-sm text-muted-foreground">此文件暂无内嵌预览，请下载阅读。</p>}
    </div> : legacy && legacyPaper ? legacyPaper : <div className="empty-state rounded-lg border border-dashed p-12 text-center text-muted-foreground">当前还没有可预览的 PDF</div>}
    {sources.length > 0 && <details className="paper-sources min-w-0 rounded-md border p-4"><summary className="cursor-pointer text-sm font-medium">论文源码与参考文献</summary><div className="mt-4"><OutputLinks artifacts={sources} /></div></details>}
  </section>;
}

export function PublicationState({ run, unavailableLabel = publicationLabels.unavailable }: { run: RunSnapshot; unavailableLabel?: string }) {
  const delivery = run.deliverables;
  return <div className={cn(`publication-state publication-${delivery.status} space-y-3 text-sm`, delivery.status === "blocked" ? "text-red-700" : "text-muted-foreground")}><span>{delivery.status === "unavailable" ? unavailableLabel : publicationLabels[delivery.status]}</span>{delivery.unresolved_issues.length > 0 && <ul className="list-disc space-y-1 pl-5 [overflow-wrap:anywhere]">{delivery.unresolved_issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>}</div>;
}

export function ExportButton({ run }: { run: RunSnapshot }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const locked = useRef(false);
  const legacy = run.workflow_version === "legacy-8-v1";
  const download = async () => {
    if (locked.current || (!legacy && run.deliverables.status !== "ready")) return;
    locked.current = true;
    setBusy(true); setError(null);
    try {
      const blob = await api.exportRun(run.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = `researchpilot-${run.id}.zip`; anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "成果包下载失败。"); }
    finally { locked.current = false; setBusy(false); }
  };
  return <div className="export-control space-y-2"><Button disabled={busy || (!legacy && run.deliverables.status !== "ready")} onClick={() => void download()}>{busy ? <LoaderCircle className="animate-spin" /> : <ArrowDownToLine />}{legacy ? "下载历史成果包" : "下载完整成果包"}</Button>{error && <p className="text-sm text-destructive" role="alert">{error}</p>}</div>;
}

export function FinalDeliverables({ run, onPaper, onHistory }: { run: RunSnapshot; onPaper: () => void; onHistory: () => void }) {
  const delivery = run.deliverables;
  return <section className="content-section artifacts-section mx-auto w-full min-w-0 max-w-5xl space-y-6 p-4 md:p-6">
    <div className="content-heading flex flex-wrap items-center justify-between gap-3"><h2 className="text-xl font-semibold">成果文件</h2><ExportButton run={run} /></div>
    <PublicationState run={run} />
    {delivery.primary_pdf && <div className="primary-paper-row flex flex-wrap items-center gap-3 rounded-lg border p-4"><FileText className="size-5 text-muted-foreground" /><h3 className="mr-auto font-medium">论文 PDF</h3><Button variant="outline" onClick={onPaper}>阅读论文</Button><Button variant="outline" asChild><a href={resolveApiUrl(delivery.primary_pdf.download_url)} download><ArrowDownToLine />下载 PDF</a></Button></div>}
    <div className="deliverable-groups space-y-3">{delivery.groups.map((group) => {
      const files = group.artifacts.filter((artifact) => artifact.id !== delivery.primary_pdf?.id);
      return <details className="deliverable-group min-w-0 rounded-md border p-4" key={group.key}><summary className="cursor-pointer text-sm font-medium"><span className="inline-flex items-center gap-2 align-middle"><FolderOpen className="size-4" />{group.key === "paper" ? "论文源码与参考文献" : group.title}<span className="font-normal text-muted-foreground">{files.length}</span></span></summary><div className="mt-4">{files.length ? <OutputLinks artifacts={files} /> : <p className="text-sm text-muted-foreground">暂无文件</p>}</div></details>;
    })}</div>
    {!delivery.groups.length && !delivery.primary_pdf && <div className="empty-state rounded-lg border border-dashed p-12 text-center text-muted-foreground">暂无成果文件</div>}
    {delivery.checks.length > 0 && <details className="publication-checks rounded-md border p-4"><summary className="cursor-pointer text-sm font-medium">检查记录</summary><div className="mt-4"><CheckList checks={delivery.checks} /></div></details>}
    <Button variant="outline" className="history-link" onClick={onHistory}>过程文件与历史版本 <ArrowUpRight /></Button>
  </section>;
}
