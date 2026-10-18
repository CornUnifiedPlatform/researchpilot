import { useState } from "react";
import { ArrowDownToLine, ArrowUpRight, FileText, FolderOpen, LoaderCircle } from "lucide-react";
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
  return <section className="content-section paper-section">
    <div className="content-heading"><h2>{legacy ? "历史论文" : "论文"}</h2>{pdf && <a className="secondary-button" href={resolveApiUrl(pdf.download_url)} download><ArrowDownToLine size={16} />下载 PDF</a>}</div>
    <PublicationState run={run} />
    {pdf ? <div className="pdf-viewer">
      <div className="pdf-toolbar"><span><FileText size={16} />{pdf.name}</span><a href={resolveApiUrl(preview || pdf.download_url)} target="_blank" rel="noreferrer">打开 PDF <ArrowUpRight size={15} /></a></div>
      {preview ? <iframe key={pdf.id} src={readerUrl!.href} title={`${legacy ? "历史" : delivery.status === "ready" ? "正式" : "候选稿"}论文 PDF`} /> : <p>此文件暂无内嵌预览，请下载阅读。</p>}
    </div> : legacy && legacyPaper ? legacyPaper : <div className="empty-state"><h3>当前还没有可预览的 PDF</h3></div>}
    {delivery.groups.find((group) => group.key === "paper")?.artifacts.some((artifact) => artifact.id !== pdf?.id) && <details className="paper-sources"><summary>论文源码与参考文献</summary><OutputLinks artifacts={delivery.groups.find((group) => group.key === "paper")!.artifacts.filter((artifact) => artifact.id !== pdf?.id)} /></details>}
  </section>;
}

export function PublicationState({ run }: { run: RunSnapshot }) {
  const delivery = run.deliverables;
  return <div className={`publication-state publication-${delivery.status}`}><span>{publicationLabels[delivery.status]}</span>{delivery.unresolved_issues.length > 0 && <ul>{delivery.unresolved_issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>}</div>;
}

export function ExportButton({ run }: { run: RunSnapshot }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const legacy = run.workflow_version === "legacy-8-v1";
  const download = async () => {
    setBusy(true); setError(null);
    try {
      const blob = await api.exportRun(run.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = `researchpilot-${run.id}.zip`; anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "成果包下载失败。"); }
    finally { setBusy(false); }
  };
  return <div className="export-control"><button className="primary-button" disabled={busy || (!legacy && run.deliverables.status !== "ready")} onClick={() => void download()}>{busy ? <LoaderCircle className="spin" size={15} /> : <ArrowDownToLine size={15} />}{legacy ? "下载历史成果包" : "下载完整成果包"}</button>{error && <p className="inline-error" role="alert">{error}</p>}</div>;
}

export function FinalDeliverables({ run, onPaper, onHistory }: { run: RunSnapshot; onPaper: () => void; onHistory: () => void }) {
  const delivery = run.deliverables;
  return <section className="content-section artifacts-section">
    <div className="content-heading"><h2>成果文件</h2><ExportButton run={run} /></div>
    <PublicationState run={run} />
    {delivery.primary_pdf && <div className="primary-paper-row"><FileText size={24} /><h3>论文 PDF</h3><button className="secondary-button" onClick={onPaper}>阅读论文</button><a className="secondary-button" href={resolveApiUrl(delivery.primary_pdf.download_url)} download><ArrowDownToLine size={15} />下载 PDF</a></div>}
    <div className="deliverable-groups">{delivery.groups.map((group) => {
      const files = group.artifacts.filter((artifact) => artifact.id !== delivery.primary_pdf?.id);
      return <details className="deliverable-group" key={group.key}><summary><FolderOpen size={19} /><span>{group.key === "paper" ? "论文源码与参考文献" : group.title}</span><span>{files.length}</span></summary>{files.length ? <OutputLinks artifacts={files} /> : <p>暂无文件</p>}</details>;
    })}</div>
    {!delivery.groups.length && !delivery.primary_pdf && <div className="empty-state">暂无成果文件</div>}
    {delivery.checks.length > 0 && <details className="publication-checks"><summary>检查记录</summary><CheckList checks={delivery.checks} /></details>}
    <button className="text-action history-link" onClick={onHistory}>过程文件与历史版本 <ArrowUpRight size={15} /></button>
  </section>;
}
