import { useEffect, useRef, useState } from "react";
import { LoaderCircle, X } from "lucide-react";
import { api } from "../api/client";
import type { PublicConfig, RunSnapshot, WorkflowCatalog } from "../api/types";
import { parseSettings, SettingsFields, settingsValues } from "./SettingsFields";

export function NewTaskDialog({ config, catalog, onClose, onCreated }: {
  config: PublicConfig;
  catalog: WorkflowCatalog | null;
  onClose: () => void;
  onCreated: (run: RunSnapshot) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const topicInput = useRef<HTMLTextAreaElement>(null);
  const [topic, setTopic] = useState("");
  const [dataset, setDataset] = useState(config.datasets.find((item) => item.id !== "upload")?.id ?? "auto");
  const [language, setLanguage] = useState<"en" | "zh">("en");
  const [model, setModel] = useState(config.default_model);
  const [values, setValues] = useState(() => settingsValues("auto", [], config.default_budgets));
  const [file, setFile] = useState<File | null>(null);
  const [target, setTarget] = useState("");
  const [uploaded, setUploaded] = useState<{ id: string; file: File; target: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    const returnFocus = document.activeElement as HTMLElement | null;
    dialog.current?.showModal();
    topicInput.current?.focus();
    return () => { dialog.current?.close(); returnFocus?.focus(); };
  }, []);
  const close = () => { if (!lock.current) onClose(); };
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(null);
    try {
      const settings = parseSettings(values, config);
      let datasetId = dataset;
      if (dataset === "upload") {
        if (!file || !target.trim()) throw new Error("请选择 CSV 文件并填写目标列名。");
        if (uploaded?.file === file && uploaded.target === target.trim()) datasetId = `upload:${uploaded.id}`;
        else {
          const result = await api.uploadDataset(file, target.trim());
          setUploaded({ id: result.id, file, target: target.trim() });
          datasetId = `upload:${result.id}`;
        }
      }
      const run = await api.createRun({ topic: topic.trim(), dataset: datasetId, language, model: model.trim() || config.default_model, ...settings });
      onCreated(run);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "创建任务失败。"); }
    finally { lock.current = false; setBusy(false); }
  };
  return <dialog ref={dialog} className="new-task-dialog" aria-labelledby="new-task-heading" onCancel={(event) => { event.preventDefault(); close(); }}>
    <form onSubmit={(event) => void submit(event)} className="new-task-form">
      <header className="dialog-header"><h2 id="new-task-heading">新建任务</h2><button type="button" className="icon-button" onClick={close} disabled={busy} aria-label="关闭新建任务"><X size={20} /></button></header>
      <div className="dialog-body">
        <fieldset disabled={busy} className="task-info-fields">
          <label>研究主题<textarea id="topic-input" ref={topicInput} rows={3} minLength={8} maxLength={600} required value={topic} onChange={(event) => setTopic(event.target.value)} /></label>
          <div className="form-grid">
            <label>数据集<select value={dataset} onChange={(event) => setDataset(event.target.value)}>{config.datasets.filter((item) => item.id !== "upload").map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}<option value="upload">上传 CSV</option></select></label>
            <label>论文语言<select value={language} onChange={(event) => setLanguage(event.target.value as "en" | "zh")}><option value="en">英文</option><option value="zh">中文</option></select></label>
            <label className="field-wide">模型<input value={model} onChange={(event) => setModel(event.target.value)} /></label>
            {dataset === "upload" && <><label>CSV 文件<input type="file" accept=".csv,text/csv" required onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label><label>目标列名<input value={target} required onChange={(event) => setTarget(event.target.value)} /></label></>}
          </div>
        </fieldset>
        <SettingsFields values={values} onChange={setValues} catalog={catalog} config={config} disabled={busy} />
        {error && <p className="inline-error" role="alert">{error}</p>}
      </div>
      <footer className="dialog-footer"><button type="button" className="secondary-button" onClick={close} disabled={busy}>取消</button><button type="submit" className="primary-button" disabled={busy || topic.trim().length < 8 || !config.configured || !catalog}>{busy && <LoaderCircle size={16} className="spin" />}{busy ? "正在创建…" : "创建任务"}</button></footer>
    </form>
  </dialog>;
}
