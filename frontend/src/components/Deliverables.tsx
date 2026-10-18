import { useState } from "react";
import { ArrowDownToLine, ArrowUpRight, FileText, FolderOpen, LoaderCircle } from "lucide-react";
import { api, resolveApiUrl } from "../api/client";
import type { RunSnapshot } from "../api/types";
import { CheckList, OutputLinks } from "./StageReport";

const publicationLabels = { unavailable: "尚未生成论文", draft: "候选稿 · 待最终确认", blocked: "检查未通过 · 待修订", ready: "正式成果" };

export function PaperDelivery({ run, legacyPaper }: { run: RunSnapshot; legacyPaper?: React.ReactNode }) {
  const delivery = run.deliverables;
  const pdf = delivery.primary_pdf;
  const preview = pdf?.preview_url;
  const readerUrl = preview ? new URL(resolveApiUrl(preview)) : null;
  if (readerUrl && !readerUrl.hash) readerUrl.hash = "view=FitH&navpanes=0";
  const legacy = run.workflow_version === "legacy-8-v1";
  return <section className="content-section paper-section">
    <div className="section-heading-row content-heading"><div><div className="section-kicker">论文</div><h2>{legacy ? "历史论文" : "论文预览"}</h2><p>{legacy ? "保留原流程生成的版本与检查记录。" : "论文 PDF 包含排版后的正文、引用、图表和参考文献。"}</p></div>{pdf && <a className="primary-button small-primary" href={resolveApiUrl(pdf.download_url)} download><ArrowDownToLine size={16} />下载{delivery.status === "ready" ? "论文" : "候选稿"} PDF</a>}</div>
    <PublicationState run={run} />
    {pdf ? <div className="pdf-viewer">
      <div className="pdf-toolbar"><span><FileText size={16} />{pdf.name}</span><a href={resolveApiUrl(preview || pdf.download_url)} target="_blank" rel="noreferrer">单独打开 PDF <ArrowUpRight size={15} /></a></div>
      {preview ? <iframe key={pdf.id} src={readerUrl!.href} title={`${legacy ? "历史" : delivery.status === "ready" ? "正式" : "候选稿"}论文 PDF`} /> : <p className="pdf-fallback">此文件尚未提供内嵌预览，请使用上方下载按钮阅读。</p>}
      <p className="pdf-fallback">若浏览器未显示 PDF，可单独打开或下载阅读。</p>
    </div> : legacy && legacyPaper ? legacyPaper : <div className="large-empty"><div className="large-empty-icon"><FileText size={23} /></div><h3>当前还没有可预览的 PDF</h3><p>完成论文撰写、评审、修订与排版检查后，PDF 会显示在这里。已保存的阶段文件可在过程与历史中查看。</p></div>}
    {delivery.groups.find((group) => group.key === "paper")?.artifacts.some((artifact) => artifact.id !== pdf?.id) && <details className="paper-sources"><summary>论文源码与参考文献</summary><OutputLinks artifacts={delivery.groups.find((group) => group.key === "paper")!.artifacts.filter((artifact) => artifact.id !== pdf?.id)} /></details>}
  </section>;
}

export function PublicationState({ run }: { run: RunSnapshot }) {
  const delivery = run.deliverables;
  return <div className={`publication-state publication-${delivery.status}`}><strong>{publicationLabels[delivery.status]}</strong>
    {delivery.status === "draft" && <p>这份 PDF 可供审阅；最终检查与所需确认完成后，才会成为正式成果。</p>}
    {delivery.status === "blocked" && <p>当前成果仍有未解决的检查问题，不能作为最终论文导出。</p>}
    {delivery.unresolved_issues.length > 0 && <ul>{delivery.unresolved_issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>}
  </div>;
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
  return <div className="export-control"><button className="primary-button small-primary" disabled={busy || (!legacy && run.deliverables.status !== "ready")} onClick={() => void download()}>{busy ? <LoaderCircle className="spin" size={15} /> : <ArrowDownToLine size={15} />}{legacy ? "下载历史成果包" : "下载完整成果包"}</button>{error && <p className="inline-error" role="alert">{error}</p>}</div>;
}

export function FinalDeliverables({ run, onPaper, onHistory }: { run: RunSnapshot; onPaper: () => void; onHistory: () => void }) {
  const delivery = run.deliverables;
  return <section className="content-section artifacts-section">
    <div className="section-heading-row content-heading"><div><div className="section-kicker">研究成果</div><h2>论文与复现材料</h2><p>正式论文、论文源码、实验代码、数据与图表集中在这里。</p></div><ExportButton run={run} /></div>
    <PublicationState run={run} />
    {delivery.primary_pdf && <div className="primary-paper-card"><FileText size={30} /><div><h3>论文 PDF</h3><p>{publicationLabels[delivery.status]}</p></div><button className="secondary-button" onClick={onPaper}>阅读论文</button><a className="primary-button small-primary" href={resolveApiUrl(delivery.primary_pdf.download_url)} download><ArrowDownToLine size={15} />下载 PDF</a></div>}
    <div className="deliverable-groups">{delivery.groups.map((group) => {
      const files = group.artifacts.filter((artifact) => artifact.id !== delivery.primary_pdf?.id);
      return <details className="deliverable-group" key={group.key}><summary><FolderOpen size={19} /><span>{group.key === "paper" ? "论文源码与参考文献" : group.title}</span><small>{files.length} 个文件</small></summary>{files.length ? <OutputLinks artifacts={files} /> : <p>尚未生成。</p>}</details>;
    })}</div>
    {!delivery.groups.length && !delivery.primary_pdf && <div className="large-empty"><FolderOpen size={23} /><h3>最终成果尚未整理</h3><p>已完成阶段的汇报与文件仍可在研究进度、过程与历史中查看。</p></div>}
    {delivery.checks.length > 0 && <details className="publication-checks"><summary>成果检查记录</summary><CheckList checks={delivery.checks} /></details>}
    <button className="text-action history-link" onClick={onHistory}>查看过程文件与历史版本 <ArrowUpRight size={15} /></button>
  </section>;
}
