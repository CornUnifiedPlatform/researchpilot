import { useId, useRef, useState } from "react";
import { LoaderCircle, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "../api/client";
import type { PublicConfig, RunSnapshot, WorkflowCatalog } from "../api/types";
import { parseSettings, SettingsFields, settingsValues } from "./SettingsFields";

interface PresetTopic {
  label: string;
  topic: string;
  dataset: string;
  language: "en" | "zh";
  reviewStages: string[];
}

const PRESET_TOPICS: PresetTopic[] = [
  {
    label: "神经网络标签平滑与校准（GPU）",
    topic: "Compare label smoothing, focal loss, and temperature scaling on compact ResNet-style CNNs trained on CIFAR-10 under clean and 15% symmetric label noise across multiple random seeds, evaluating test accuracy, Expected Calibration Error (ECE), and Brier score.",
    dataset: "auto",
    language: "en",
    reviewStages: ["hypothesis_gen", "experiment_design", "paper_draft"],
  },
  {
    label: "异常值回归对比",
    topic: "Compare Huber regression, ordinary least squares, and ridge regression under Gaussian and heavy-tailed noise with 0%, 5%, and 15% response contamination across multiple seeds.",
    dataset: "auto",
    language: "en",
    reviewStages: ["hypothesis_gen", "experiment_design", "paper_draft"],
  },
  {
    label: "Digits 降维分类",
    topic: "比较主成分分析（PCA）不同保留维度对 Digits 手写数字识别任务中线性分类器与核方法精度及耗时的影响。",
    dataset: "digits",
    language: "zh",
    reviewStages: ["experiment_design", "paper_draft"],
  },
];

export function NewTaskDialog({ config, catalog, onClose, onCreated }: {
  config: PublicConfig;
  catalog: WorkflowCatalog | null;
  onClose: () => void;
  onCreated: (run: RunSnapshot) => void;
}) {
  const id = useId();
  const returnFocus = useRef(document.activeElement as HTMLElement | null);
  const topicInput = useRef<HTMLTextAreaElement>(null);
  const [topic, setTopic] = useState("");
  const [dataset, setDataset] = useState(config.datasets.find((item) => item.id !== "upload")?.id ?? "auto");
  const [language, setLanguage] = useState<"en" | "zh">("en");
  const [openSelect, setOpenSelect] = useState<"dataset" | "language" | null>(null);
  const [model, setModel] = useState(config.default_model);
  const [values, setValues] = useState(() => settingsValues("auto", [], config.default_budgets));
  const [file, setFile] = useState<File | null>(null);
  const [target, setTarget] = useState("");
  const [uploaded, setUploaded] = useState<{ id: string; file: File; target: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const close = () => { if (!lock.current) onClose(); };
  const applyPreset = (preset: PresetTopic) => {
    setTopic(preset.topic);
    const hasDataset = config.datasets.some((item) => item.id === preset.dataset);
    setDataset(hasDataset ? preset.dataset : (config.datasets.find((item) => item.id !== "upload")?.id ?? "auto"));
    setLanguage(preset.language);
    setValues((current) => ({ ...current, mode: "auto", review_stages: preset.reviewStages }));
    setError(null);
  };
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
  return <Dialog open onOpenChange={(open) => { if (!open) close(); }}>
    <DialogContent
      className="new-task-dialog flex max-h-[90dvh] w-[calc(100%_-_2rem)] max-w-3xl flex-col gap-0 overflow-hidden p-0 [&>button]:hidden"
      aria-labelledby="new-task-heading"
      aria-describedby={undefined}
      onOpenAutoFocus={(event) => { event.preventDefault(); topicInput.current?.focus(); }}
      onCloseAutoFocus={(event) => {
        event.preventDefault();
        // The mobile drawer's opener disappears when it launches this dialog.
        const target = returnFocus.current?.isConnected ? returnFocus.current : document.querySelector<HTMLButtonElement>('[data-sidebar="trigger"]');
        target?.focus();
      }}
      onEscapeKeyDown={(event) => {
        if (lock.current || openSelect) event.preventDefault();
        // A fast Escape can reach the dialog before Radix registers the nested
        // layer. Close the open field first, preserving the form and its focus.
        if (openSelect) setOpenSelect(null);
      }}
      onInteractOutside={(event) => { if (lock.current) event.preventDefault(); }}
    >
      <form onSubmit={(event) => void submit(event)} className="new-task-form flex min-h-0 flex-col overflow-hidden">
        <DialogHeader className="dialog-header shrink-0 flex-row items-center justify-between border-b px-6 py-4 text-left">
          <DialogTitle id="new-task-heading" className="text-lg">新建任务</DialogTitle>
          <Button type="button" variant="ghost" size="icon" onClick={close} disabled={busy} aria-label="关闭新建任务"><X className="size-4" /></Button>
        </DialogHeader>
        <div className="dialog-body min-h-0 space-y-8 overflow-y-auto overscroll-contain px-6 py-6">
          <fieldset disabled={busy} className="task-info-fields min-w-0 space-y-5">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label htmlFor="topic-input">研究主题</Label>
                <div className="flex flex-wrap items-center gap-1.5" aria-label="预设示例课题">
                  <span className="text-xs text-muted-foreground">快速填入示例：</span>
                  {PRESET_TOPICS.map((preset) => (
                    <Button
                      key={preset.label}
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-7 px-2.5 text-xs font-normal"
                      onClick={() => applyPreset(preset)}
                      disabled={busy}
                    >
                      {preset.label}
                    </Button>
                  ))}
                </div>
              </div>
              <Textarea id="topic-input" ref={topicInput} rows={3} minLength={8} maxLength={600} required placeholder="输入想要研究的科学或工程问题，或点击上方示例快速体验" value={topic} onChange={(event) => setTopic(event.target.value)} disabled={busy} />
            </div>
            <div className="form-grid grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor={`${id}-dataset`}>数据集</Label>
                <Select value={dataset} onValueChange={setDataset} open={openSelect === "dataset"} onOpenChange={(open) => setOpenSelect(open ? "dataset" : null)} disabled={busy}>
                  <SelectTrigger id={`${id}-dataset`} disabled={busy}><SelectValue /></SelectTrigger>
                  <SelectContent>{config.datasets.filter((item) => item.id !== "upload").map((item) => <SelectItem key={item.id} value={item.id}>{item.name}</SelectItem>)}<SelectItem value="upload">上传 CSV</SelectItem></SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor={`${id}-language`}>论文语言</Label>
                <Select value={language} onValueChange={(value) => setLanguage(value as "en" | "zh")} open={openSelect === "language"} onOpenChange={(open) => setOpenSelect(open ? "language" : null)} disabled={busy}>
                  <SelectTrigger id={`${id}-language`} disabled={busy}><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="en">英文</SelectItem><SelectItem value="zh">中文</SelectItem></SelectContent>
                </Select>
              </div>
              <div className="field-wide space-y-2 sm:col-span-2">
                <Label htmlFor={`${id}-model`}>模型</Label>
                <Input id={`${id}-model`} value={model} onChange={(event) => setModel(event.target.value)} disabled={busy} />
              </div>
              {dataset === "upload" && <>
                <div className="space-y-2"><Label htmlFor={`${id}-file`}>CSV 文件</Label><Input id={`${id}-file`} type="file" accept=".csv,text/csv" required onChange={(event) => setFile(event.target.files?.[0] ?? null)} disabled={busy} /></div>
                <div className="space-y-2"><Label htmlFor={`${id}-target`}>目标列名</Label><Input id={`${id}-target`} value={target} required onChange={(event) => setTarget(event.target.value)} disabled={busy} /></div>
              </>}
            </div>
          </fieldset>
          <SettingsFields values={values} onChange={setValues} catalog={catalog} config={config} disabled={busy} />
          {error && <p className="inline-error rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{error}</p>}
        </div>
        <DialogFooter className="dialog-footer shrink-0 flex-row justify-end gap-2 border-t bg-muted/20 px-6 py-4">
          <Button type="button" variant="outline" onClick={close} disabled={busy}>取消</Button>
          <Button type="submit" disabled={busy || topic.trim().length < 8 || !config.configured || !catalog}>{busy && <LoaderCircle className="size-4 animate-spin" />}{busy ? "正在创建…" : "创建任务"}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>;
}
