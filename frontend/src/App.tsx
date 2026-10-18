import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleHelp,
  Clock3,
  FileCode2,
  FileText,
  FlaskConical,
  FolderOpen,
  LibraryBig,
  LoaderCircle,
  MessageSquareText,
  Pause,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Search,
  Send,
  Settings2,
  Sparkles,
  Square,
  Upload,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, resolveApiUrl } from "./api/client";
import type {
  ArtifactRecord,
  DatasetOption,
  HealthResponse,
  PublicConfig,
  ResearchEvent,
  RunSnapshot,
  StageKey,
  StageStatus,
  WorkflowCatalog,
} from "./api/types";
import { ApprovalPanel } from "./components/ApprovalPanel";
import { StageReportView } from "./components/StageReport";
import { FinalDeliverables, PaperDelivery, ExportButton } from "./components/Deliverables";
import { useResearchRun } from "./hooks/useResearchRun";

type RunTab = "overview" | "sources" | "experiment" | "paper" | "artifacts" | "history";
type RestartFrom = string;

const MAX_TOKEN_BUDGET = 10_000_000;

function readRunId() {
  return new URLSearchParams(window.location.search).get("run");
}

function setRunLocation(runId: string | null) {
  const url = new URL(window.location.href);
  if (runId) url.searchParams.set("run", runId);
  else url.searchParams.delete("run");
  window.history.pushState({}, "", `${url.pathname}${url.search}${url.hash}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function App() {
  const [runId, setRunId] = useState<string | null>(readRunId);
  const [catalog, setCatalog] = useState<WorkflowCatalog | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [runs, setRuns] = useState<RunSnapshot[]>([]);
  const [serviceError, setServiceError] = useState<string | null>(null);
  const [loadingHome, setLoadingHome] = useState(true);
  const [search, setSearch] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadHome = useCallback(async () => {
    setLoadingHome(true);
    try {
      const [publicConfig, serviceHealth, runResponse, workflow] = await Promise.all([
        api.config(),
        api.health(),
        api.listRuns(),
        api.workflow(),
      ]);
      setCatalog(workflow);
      setConfig(publicConfig);
      setHealth(serviceHealth);
      setRuns(runResponse.runs);
      setServiceError(null);
    } catch (reason) {
      setServiceError(reason instanceof Error ? reason.message : "无法读取本地研究服务。 ");
    } finally {
      setLoadingHome(false);
    }
  }, []);

  useEffect(() => {
    void loadHome();
    const handlePopState = () => setRunId(readRunId());
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [loadHome]);

  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(null), 4600);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  const filteredRuns = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) return runs;
    return runs.filter((run) => `${displayRunTitle(run)} ${run.topic}`.toLocaleLowerCase().includes(query));
  }, [runs, search]);

  const openRun = (id: string) => {
    setRunLocation(id);
    setMobileMenuOpen(false);
  };

  const goHome = () => {
    setRunLocation(null);
    setMobileMenuOpen(false);
  };

  const onCreated = (run: RunSnapshot) => {
    setRuns((current) => [run, ...current.filter((item) => item.id !== run.id)]);
    openRun(run.id);
  };

  const onActionDone = useCallback((run: RunSnapshot) => {
    setRuns((current) => [run, ...current.filter((item) => item.id !== run.id)]);
  }, []);

  return (
    <div className="app-shell">
      <button
        aria-label={mobileMenuOpen ? "关闭导航" : "打开导航"}
        className="mobile-menu-toggle icon-button"
        onClick={() => setMobileMenuOpen((value) => !value)}
        title={mobileMenuOpen ? "关闭导航" : "打开导航"}
      >
        {mobileMenuOpen ? <X size={19} /> : <LibraryBig size={19} />}
      </button>
      {mobileMenuOpen && <button className="mobile-scrim" aria-label="关闭导航" onClick={() => setMobileMenuOpen(false)} />}
      <aside className={`sidebar ${mobileMenuOpen ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true"><span /><span /><span /></div>
          <div>
            <div className="brand-name">ResearchPilot</div>
            <div className="brand-caption">本地科研工作空间</div>
          </div>
        </div>

        <div className="sidebar-section-label">工作空间</div>
        <button className={`nav-item ${!runId ? "nav-item-active" : ""}`} onClick={goHome}>
          <FlaskConical size={17} strokeWidth={1.8} />
          <span>研究工作台</span>
          <span className="nav-count">{runs.length}</span>
        </button>

        <div className="sidebar-list-heading">
          <span>最近研究</span>
          <button className="sidebar-add icon-button" onClick={goHome} title="新建研究" aria-label="新建研究"><Plus size={16} /></button>
        </div>
        <div className="sidebar-runs">
          {runs.length ? runs.slice(0, 6).map((run) => (
            <button
              className={`sidebar-run ${runId === run.id ? "sidebar-run-active" : ""}`}
              key={run.id}
              onClick={() => openRun(run.id)}
              title={run.topic}
            >
              <span className={`mini-status mini-status-${run.status}`} />
              <span className="sidebar-run-title">{displayRunTitle(run)}</span>
            </button>
          )) : <p className="sidebar-empty">研究记录会显示在这里</p>}
        </div>

        <div className="sidebar-bottom">
          <div className="local-status-card">
            <span className={`status-indicator ${health ? "is-online" : "is-offline"}`} />
            <div className="local-status-copy">
              <strong>{health ? "本机服务已连接" : "等待本机服务"}</strong>
              <span>{health ? `Swarmflow · ${health.version}` : "API 连接状态"}</span>
            </div>
            <button className="icon-button small-icon" onClick={() => void loadHome()} aria-label="刷新服务状态" title="刷新服务状态"><RefreshCw size={14} /></button>
          </div>
          <div className="sidebar-footer">ResearchPilot <span>·</span> 本地科研助手</div>
        </div>
      </aside>

      <main className="main-shell">
        <header className="topbar">
          <div className="breadcrumbs">
            <button onClick={goHome}>研究工作台</button>
            {runId && <><span className="breadcrumb-divider">/</span><span className="breadcrumb-current">研究详情</span></>}
          </div>
          <div className="topbar-right">
            <div className="local-only-label"><span className="local-dot" />本机运行</div>
            <button className="avatar-button" title="当前工作空间" aria-label="当前工作空间">R</button>
          </div>
        </header>

        {runId ? (
          <RunPage
            key={runId}
            runId={runId}
            catalog={catalog}
            onCreated={onCreated}
            config={config}
            onBack={goHome}
            onActionDone={onActionDone}
            onNotice={setNotice}
          />
        ) : (
          <HomePage
            config={config}
            health={health}
            runs={filteredRuns}
            search={search}
            setSearch={setSearch}
            loading={loadingHome}
            serviceError={serviceError}
            onRetry={() => void loadHome()}
            onCreated={onCreated}
            onOpenRun={openRun}
            onNotice={setNotice}
          />
        )}
      </main>
      {notice && <div className="toast" role="status"><CheckCircle2 size={17} />{notice}</div>}
    </div>
  );
}

interface HomePageProps {
  config: PublicConfig | null;
  health: HealthResponse | null;
  runs: RunSnapshot[];
  search: string;
  setSearch: (value: string) => void;
  loading: boolean;
  serviceError: string | null;
  onRetry: () => void;
  onCreated: (run: RunSnapshot) => void;
  onOpenRun: (id: string) => void;
  onNotice: (message: string) => void;
}

function HomePage(props: HomePageProps) {
  const { config, runs, search, setSearch, loading, serviceError, onRetry, onCreated, onOpenRun, onNotice } = props;
  return (
    <div className="page-content home-page">
      <div className="page-heading home-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-rule" />研究工作台</div>
          <h1>从研究问题开始</h1>
          <p className="page-lede">把想法变成可追溯的实验、分析与论文。</p>
        </div>
        <div className="heading-meta"><span className="meta-dot" />端到端科研流程</div>
      </div>

      <div className="home-grid">
        <NewResearchForm config={config} serviceError={serviceError} onRetry={onRetry} disabled={!config?.configured} onCreated={onCreated} onNotice={onNotice} />
        <section className="runs-section" aria-labelledby="runs-heading">
          <div className="section-heading-row">
            <div>
              <div className="section-kicker">研究历史</div>
              <h2 id="runs-heading">最近研究</h2>
            </div>
            <div className="run-count"><span>{runs.length}</span> 项</div>
          </div>
          <div className="runs-toolbar">
            <label className="search-field">
              <Search size={16} />
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索研究主题" aria-label="搜索研究主题" />
              {search && <button className="icon-button" onClick={() => setSearch("")} aria-label="清除搜索"><X size={14} /></button>}
            </label>
            <button className="quiet-button" onClick={onRetry} title="刷新研究列表"><RefreshCw size={15} />刷新</button>
          </div>
          {serviceError ? (
            <div className="service-message error-message">
              <div className="message-icon"><Radio size={18} /></div>
              <div><strong>本机研究服务暂不可用</strong><p>{serviceError}</p><button className="text-action" onClick={onRetry}>重新连接 <ArrowRight size={14} /></button></div>
            </div>
          ) : loading ? (
            <div className="loading-line"><LoaderCircle className="spin" size={18} />正在读取研究记录…</div>
          ) : runs.length ? (
            <div className="run-list">
              {runs.map((run) => <RunListRow key={run.id} run={run} onOpen={() => onOpenRun(run.id)} />)}
            </div>
          ) : (
            <div className="empty-runs">
              <div className="empty-illustration" aria-hidden="true">
                <span className="empty-axis empty-axis-x" /><span className="empty-axis empty-axis-y" />
                <span className="empty-point point-one" /><span className="empty-point point-two" /><span className="empty-point point-three" />
                <span className="empty-line" />
              </div>
              <h3>{search ? "没有匹配的研究" : "这里还没有研究记录"}</h3>
              <p>{search ? "试试其他主题关键词。" : "新建课题后，阶段产物和实验记录会保存在这里。"}</p>
            </div>
          )}
          <div className="runs-footnote"><span className="tiny-lock" />研究记录与产物保存在本机</div>
        </section>
      </div>

      <footer className="home-footer">
        <div className="footer-note"><span className="footer-mark">RP</span><span>让每一步研究都有据可查。</span></div>
        <div className="footer-tags"><span>本地 CPU 实验</span><i /> <span>来源可追溯</span><i /> <span>允许人工介入</span></div>
      </footer>
    </div>
  );
}

interface NewResearchFormProps {
  config: PublicConfig | null;
  serviceError: string | null;
  onRetry: () => void;
  disabled: boolean;
  onCreated: (run: RunSnapshot) => void;
  onNotice: (message: string) => void;
}

function NewResearchForm({ config, serviceError, onRetry, disabled, onCreated, onNotice }: NewResearchFormProps) {
  const [topic, setTopic] = useState("");
  const [dataset, setDataset] = useState("auto");
  const [mode, setMode] = useState<"auto" | "manual">("auto");
  const [language, setLanguage] = useState<"en" | "zh">("en");
  const [model, setModel] = useState("");
  const [budgets, setBudgets] = useState({ max_calls: 128, max_tokens: 800000, cpu_seconds: 3600 });
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [targetColumn, setTargetColumn] = useState("");
  const [uploadInfo, setUploadInfo] = useState<{ id: string; name: string; rows: number; columns: string[] } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const settingsInitialized = useRef(false);

  useEffect(() => {
    if (!config || settingsInitialized.current) return;
    settingsInitialized.current = true;
    setModel(config.default_model);
    setBudgets(config.default_budgets);
    const firstDataset = config.datasets[0];
    if (firstDataset && !config.datasets.some((item) => item.id === dataset)) setDataset(firstDataset.id);
  }, [config]);

  const selectDataset = (value: string) => {
    setDataset(value);
    if (!value.startsWith("upload:")) {
      setUploadFile(null);
      setUploadInfo(null);
      setTargetColumn("");
    }
  };

  const handleFile = (file: File | null) => {
    setUploadFile(file);
    setUploadInfo(null);
    setError(null);
  };

  const updateBudget = (key: keyof typeof budgets, value: string) => {
    const parsed = Number.parseInt(value, 10);
    setBudgets((current) => ({ ...current, [key]: Number.isFinite(parsed) ? Math.max(1, parsed) : 1 }));
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!topic.trim() || !config || disabled) return;
    setSubmitting(true);
    setError(null);
    try {
      let datasetId = dataset;
      if (dataset === "upload:new") {
        if (!uploadFile) throw new Error("请先选择 CSV 文件。 ");
        if (!targetColumn.trim()) throw new Error("请填写分类目标列名。 ");
        const uploaded = await api.uploadDataset(uploadFile, targetColumn.trim());
        datasetId = `upload:${uploaded.id}`;
        setUploadInfo(uploaded);
      }
      const run = await api.createRun({
        topic: topic.trim(),
        dataset: datasetId,
        mode,
        language,
        model: model.trim() || config.default_model,
        budgets,
      });
      onCreated(run);
      onNotice("研究任务已创建，工作流正在启动。 ");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建研究任务失败。 ");
    } finally {
      setSubmitting(false);
    }
  };

  const datasets: DatasetOption[] = config?.datasets ?? [];
  return (
    <section className="create-section" aria-labelledby="create-heading">
      <div className="create-topline">
        <div className="create-icon"><Plus size={19} /></div>
        <div className="create-title-block">
          <div className="section-kicker">创建课题</div>
          <h2 id="create-heading">新建研究</h2>
        </div>
        <span className="create-number">01 <i>/</i> 01</span>
      </div>
      <p className="create-intro">描述你想回答的问题，ResearchPilot 会完成文献研究、实验迭代、论文评审与 PDF 整理。</p>

      {!config && serviceError ? (
        <div className="config-unavailable"><p>{serviceError}</p><button className="secondary-button" type="button" onClick={onRetry}><RefreshCw size={14} />重新连接</button></div>
      ) : !config ? (
        <div className="config-waiting"><LoaderCircle className="spin" size={17} />读取可用模型与数据集…</div>
      ) : !config.configured ? (
        <div className="config-notice"><CircleHelp size={18} /><span>研究服务尚未配置模型 API。请完成后端环境设置，再创建研究。</span></div>
      ) : (
        <form className="create-form" onSubmit={(event) => void submit(event)}>
          <label className="field-label" htmlFor="topic-input">研究主题 <span>必填</span></label>
          <textarea
            id="topic-input"
            className="topic-input"
            value={topic}
            onChange={(event) => setTopic(event.target.value)}
            placeholder="例如：在有限 CPU 预算下，哪些优化策略能提高稀疏线性系统的求解效率？"
            rows={3}
            required
            maxLength={600}
          />
          <div className="field-hint"><span>一个清晰、可由数据验证的问题会带来更可靠的研究计划。至少 8 个字符。</span><span>{topic.length}/600</span></div>

          <div className="form-divider" />
          <div className="field-row-label"><span>研究数据</span><span className="optional-tag">选择一项</span></div>
          <div className="dataset-select-wrap">
            <select value={dataset} onChange={(event) => selectDataset(event.target.value)} aria-label="选择研究数据集">
              {datasets.filter((item) => item.id !== "upload").map((item) => <option key={item.id} value={item.id}>{item.name} · {item.description}</option>)}
              <option value="upload:new">上传自己的 CSV…</option>
              {uploadInfo && <option value={`upload:${uploadInfo.id}`}>{uploadInfo.name} · {uploadInfo.rows.toLocaleString()} 行，{uploadInfo.columns.length} 列已验证</option>}
            </select>
            <ChevronDown size={16} />
          </div>
          {dataset === "auto" && <p className="dataset-help">根据课题设计数据与实验，使用可获得的数据或可复现的生成过程。实验使用本机 CPU，超出资源能力的课题会明确说明。</p>}
          {dataset === "upload:new" && (
            <div className="upload-fields">
              <label className="file-drop" htmlFor="csv-file" role="button" tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); document.getElementById("csv-file")?.click(); } }}>
                <Upload size={17} />
                <span>{uploadFile ? uploadFile.name : "选择 CSV 文件"}</span>
                <span className="file-drop-meta">最大文件大小由本地服务限制</span>
              </label>
              <input id="csv-file" type="file" accept=".csv,text/csv" onChange={(event) => handleFile(event.target.files?.[0] ?? null)} />
              <label className="compact-field">
                <span>目标列名</span>
                <input value={targetColumn} onChange={(event) => setTargetColumn(event.target.value)} placeholder="例如 label" />
              </label>
            </div>
          )}

          <div className="form-divider" />
          <div className="field-row-label"><span>运行方式</span></div>
          <div className="segmented-control" role="radiogroup" aria-label="研究运行方式" onKeyDown={(event) => { if (["ArrowLeft", "ArrowRight"].includes(event.key)) { event.preventDefault(); const nextMode = mode === "auto" ? "manual" : "auto"; setMode(nextMode); event.currentTarget.querySelectorAll<HTMLButtonElement>("button")[nextMode === "auto" ? 0 : 1]?.focus(); } }}>
            <button type="button" role="radio" tabIndex={mode === "auto" ? 0 : -1} aria-checked={mode === "auto"} className={mode === "auto" ? "segment-active" : ""} onClick={() => setMode("auto")}>
              <Sparkles size={15} /><span>自动研究</span><small>自动研究、评审与修订</small>
            </button>
            <button type="button" role="radio" tabIndex={mode === "manual" ? 0 : -1} aria-checked={mode === "manual"} className={mode === "manual" ? "segment-active" : ""} onClick={() => setMode("manual")}>
              <MessageSquareText size={15} /><span>手动研究</span><small>每个环节汇报并等待确认</small>
            </button>
          </div>

          <p className="budget-summary">本次上限：{budgets.max_calls} 次模型调用 · {budgets.max_tokens.toLocaleString()} Token · {formatDuration(budgets.cpu_seconds)} CPU 时间。达到上限会停止并保留已完成工作，可在高级设置中调整。</p>
          <details className="advanced-settings">
            <summary><Settings2 size={15} />高级设置 <ChevronDown size={14} /></summary>
            <div className="advanced-grid">
              <label className="compact-field field-wide"><span>模型</span><input value={model} onChange={(event) => setModel(event.target.value)} /></label>
              <label className="compact-field"><span>论文语言</span><select value={language} onChange={(event) => setLanguage(event.target.value as "en" | "zh")}><option value="en">英文</option><option value="zh">中文</option></select></label>
              <label className="compact-field"><span>模型调用上限</span><input type="number" min="4" max="1024" step="1" value={budgets.max_calls} onChange={(event) => updateBudget("max_calls", event.target.value)} /></label>
              <label className="compact-field"><span>Token 上限</span><input type="number" min="1000" max="10000000" step="1" value={budgets.max_tokens} onChange={(event) => updateBudget("max_tokens", event.target.value)} /></label>
              <label className="compact-field"><span>CPU 时间上限（秒）</span><input type="number" min="30" max="28800" step="1" value={budgets.cpu_seconds} onChange={(event) => updateBudget("cpu_seconds", event.target.value)} /></label>
            </div>
          </details>

          {error && <div className="inline-error" role="alert">{error}</div>}
          <button className="primary-button create-submit" type="submit" disabled={submitting || topic.trim().length < 8}>
            {submitting ? <LoaderCircle className="spin" size={17} /> : <span className="submit-spark"><Sparkles size={16} /></span>}
            <span>{submitting ? "正在创建…" : "开始研究"}</span><ArrowRight size={16} className="submit-arrow" />
          </button>
          <div className="form-trust-line"><span className="tiny-lock" />实验在本机运行 <i /> API 密钥不会进入研究产物</div>
        </form>
      )}
    </section>
  );
}

function RunListRow({ run, onOpen }: { run: RunSnapshot; onOpen: () => void }) {
  const completedStages = run.stages.filter((stage) => stage.status === "completed").length;
  const progress = Math.round((completedStages / Math.max(1, run.stages.length)) * 100);
  return (
    <button className="run-row" onClick={onOpen}>
      <span className={`run-row-icon status-icon-${run.status}`}>
        {run.status === "completed" ? <Check size={16} /> : run.status === "running" ? <Activity size={16} /> : run.status === "failed" ? <X size={16} /> : <Clock3 size={16} />}
      </span>
      <span className="run-row-content">
        <span className="run-row-title">{displayRunTitle(run)}</span>
        <span className="run-row-meta"><span>{statusLabel(run.status)}</span><i />{run.current_stage ? stageTitle(run.current_stage, run) : "等待开始"}<i />{formatShortDate(run.updated_at)}</span>
      </span>
      <span className="run-progress"><span style={{ width: `${progress}%` }} /></span>
      <ArrowRight size={16} className="run-row-arrow" />
    </button>
  );
}

interface RunPageProps {
  runId: string;
  catalog: WorkflowCatalog | null;
  onCreated: (run: RunSnapshot) => void;
  config: PublicConfig | null;
  onBack: () => void;
  onActionDone: (run: RunSnapshot) => void;
  onNotice: (message: string) => void;
}

function RunPage({ runId, catalog, onCreated, config, onBack, onActionDone, onNotice }: RunPageProps) {
  const { run, loading, error, connected, refresh, applySnapshot } = useResearchRun(runId);
  const [tab, setTab] = useState<RunTab>("overview");
  const [selectedStage, setSelectedStage] = useState<StageKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const initialViewSelected = useRef(false);
  useEffect(() => {
    if (!run || initialViewSelected.current) return;
    initialViewSelected.current = true;
    if (run.status === "completed" && run.deliverables.primary_pdf) setTab("paper");
  }, [run]);

  useEffect(() => {
    if (run) onActionDone(run);
  }, [run, onActionDone]);

  const perform = async (action: () => Promise<RunSnapshot>, message: string) => {
    setBusy(true);
    setActionError(null);
    try {
      const snapshot = await action();
      applySnapshot(snapshot);
      onActionDone(snapshot);
      onNotice(message);
      return true;
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "操作未完成。 ");
      try {
        await refresh();
      } catch {
        // Keep the original action error visible if the follow-up refresh also fails.
      }
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleIntervention = (instruction: string, restartFrom?: RestartFrom, maxTokens?: number) => {
    const requeuesRevision = ["completed", "failed", "paused", "queued"].includes(run?.status ?? "");
    return perform(async () => {
      if (run?.status === "failed" && maxTokens !== undefined) {
        await api.updateTokenBudget(runId, maxTokens);
      }
      return api.intervene(runId, instruction, restartFrom);
    }, requeuesRevision ? "已创建新修订，研究已重新排队。" : "研究意见已提交，将在安全节点应用。");
  };

  return (
    <div className="page-content run-page">
      {loading && !run ? <div className="page-loading"><LoaderCircle className="spin" size={21} />正在载入研究记录…</div> : error && !run ? (
        <div className="run-load-error"><div className="error-symbol"><Radio size={22} /></div><h2>无法打开这项研究</h2><p>{error}</p><button className="secondary-button" onClick={onBack}><ArrowLeft size={15} />返回工作台</button></div>
      ) : run ? (
        <>
          <div className="run-heading">
            <div className="run-heading-main">
              <button className="back-link" onClick={onBack}><ArrowLeft size={15} />全部研究</button>
              <div className="run-title-row">
                <h1>{displayRunTitle(run)}</h1>
                <StatusBadge status={run.status} />
              </div>
              {run.topic !== displayRunTitle(run) && (
                <details className="run-topic-details">
                  <summary>查看完整研究主题 <ChevronDown size={14} /></summary>
                  <p>{run.topic}</p>
                </details>
              )}
              <div className="run-submeta">
                <span><Clock3 size={14} />创建于 {formatLongDate(run.created_at)}</span>
                <span className="submeta-separator" />
                <span><FlaskConical size={14} />{datasetName(config, run.dataset)}</span>
                <span className="submeta-separator" />
                <span className={`live-indicator ${connected ? "live-connected" : ""}`}><span />{connected ? "实时更新" : ["completed", "failed", "cancelled"].includes(run.status) ? "进度已同步" : "重新连接中"}</span>
              </div>
            </div>
            <RunActions run={run} busy={busy} onPause={() => void perform(() => api.pause(run.id), "已提交暂停请求，状态将同步更新。")} onResume={() => void perform(() => api.resume(run.id), "研究已恢复；待确认的阶段仍需单独认可。")} onCancel={() => void perform(() => api.cancel(run.id), "研究已取消。 ")} />
          </div>

          {error && <div className="inline-error page-inline-error" role="status">{error}</div>}
          {run.error && <div className={`run-error-banner ${run.error.recoverable ? "" : "nonrecoverable"}`}><CircleHelp size={17} /><div><strong>研究暂未完成</strong><span>{run.error.message}</span></div></div>}
          {run.workflow_version === "legacy-8-v1" && <div className="legacy-notice"><div><strong>历史研究 · 原有 8 阶段流程</strong><p>已有论文和文件可以继续阅读、下载。继续研究会复制课题与设置，创建新的完整流程；历史记录保持原样。</p></div><button className="secondary-button" disabled={busy} onClick={() => void perform(async () => { const next = await api.clone(run.id); onCreated(next); return next; }, "已创建完整流程研究。")}>使用完整流程重新研究 <ArrowRight size={15} /></button></div>}
          {run.pending_approval && <ApprovalPanel key={run.pending_approval.id} run={run} onSnapshot={applySnapshot} onRefresh={refresh} onNotice={onNotice} />}

          <RunMetrics run={run} />
          <div className="run-tabs" role="tablist" aria-label="研究视图">
            <RunTabButton tab="overview" selected={tab} set={setTab} icon={<Activity size={16} />} label="研究进度" />
            <RunTabButton tab="sources" selected={tab} set={setTab} icon={<BookOpen size={16} />} label="文献来源" count={run.workflow_version === "legacy-8-v1" ? run.sources.length : undefined} />
            <RunTabButton tab="experiment" selected={tab} set={setTab} icon={<FlaskConical size={16} />} label="实验结果" />
            <RunTabButton tab="paper" selected={tab} set={setTab} icon={<FileText size={16} />} label="论文预览" />
            <RunTabButton tab="artifacts" selected={tab} set={setTab} icon={<FolderOpen size={16} />} label="最终成果" />
            <RunTabButton tab="history" selected={tab} set={setTab} icon={<Clock3 size={16} />} label="过程与历史" />
          </div>

          {tab === "overview" && <OverviewPanel run={run} catalog={catalog} selectedStage={selectedStage} onSelectStage={setSelectedStage} onIntervene={handleIntervention} busy={busy} />}
          {tab === "sources" && <SourcesPanel run={run} />}
          {tab === "experiment" && <ExperimentPanel run={run} />}
          {tab === "paper" && <PaperPanel run={run} />}
          {tab === "artifacts" && <FinalDeliverables run={run} onPaper={() => setTab("paper")} onHistory={() => setTab("history")} />}
          {tab === "history" && <ArtifactsPanel run={run} />}
          {actionError && <div className="inline-error action-error" role="alert">{actionError}</div>}
        </>
      ) : null}
    </div>
  );
}

function RunActions({ run, busy, onPause, onResume, onCancel }: { run: RunSnapshot; busy: boolean; onPause: () => void; onResume: () => void; onCancel: () => void }) {
  return <div className="run-actions">
    {run.available_actions.includes("pause") && <button className="secondary-button" onClick={onPause} disabled={busy || run.status === "pausing"}><Pause size={15} />{run.status === "pausing" ? "正在暂停…" : "暂停"}</button>}
    {run.available_actions.includes("resume") && <button className="primary-button small-primary" onClick={onResume} disabled={busy}><Play size={15} />恢复研究</button>}
    {run.available_actions.includes("cancel") && <button className="danger-quiet-button" onClick={() => { if (window.confirm("取消后会保留已有记录。确认取消研究吗？")) onCancel(); }} disabled={busy}><Square size={13} />取消</button>}
    <span className="revision-label">{run.mode === "auto" ? "自动模式" : run.mode === "manual" ? "手动模式" : "历史协同模式"} · 修订 <strong>{run.active_revision}</strong></span>
  </div>;
}

function RunMetrics({ run }: { run: RunSnapshot }) {
  const progress = run.stages.length ? Math.round((run.stages.filter((stage) => stage.status === "completed").length / run.stages.length) * 100) : 0;
  return (
    <div className="metrics-strip">
      <div className="metric-cell progress-metric">
        <div className="metric-heading"><span>流程进度</span><strong>{progress}%</strong></div>
        <div className="metric-track"><span style={{ width: `${progress}%` }} /></div>
      </div>
      <div className="metric-cell"><span className="metric-label">模型调用</span><strong>{run.usage.calls}<small> / {run.budgets.max_calls}</small></strong><span className="metric-context">tokens {run.usage.tokens.toLocaleString()} / {run.budgets.max_tokens.toLocaleString()}</span></div>
      <div className="metric-cell"><span className="metric-label">CPU 用时</span><strong>{formatDuration(run.usage.cpu_seconds)}<small> / {formatDuration(run.budgets.cpu_seconds)}</small></strong><span className="metric-context">本地实验预算</span></div>
      <div className="metric-cell"><span className="metric-label">当前模型</span><strong className="model-metric">{run.actual_models.at(-1) ?? run.requested_model}</strong><span className="metric-context">{run.actual_models.length > 1 ? `${run.actual_models.length} 个模型参与` : "记录于本次研究"}</span></div>
    </div>
  );
}

function RunTabButton({ tab, selected, set, icon, label, count }: { tab: RunTab; selected: RunTab; set: (tab: RunTab) => void; icon: React.ReactNode; label: string; count?: number }) {
  return <button role="tab" aria-selected={selected === tab} className={`run-tab ${selected === tab ? "run-tab-active" : ""}`} onClick={() => set(tab)}>{icon}<span>{label}</span>{count !== undefined && count > 0 && <small>{count}</small>}</button>;
}

function OverviewPanel({ run, catalog, selectedStage, onSelectStage, onIntervene, busy }: { run: RunSnapshot; catalog: WorkflowCatalog | null; selectedStage: StageKey | null; onSelectStage: (key: StageKey) => void; onIntervene: (instruction: string, restartFrom?: RestartFrom, maxTokens?: number) => Promise<boolean>; busy: boolean }) {
  const activeKey = selectedStage ?? run.pending_approval?.stage ?? run.current_stage ?? run.stages[0]?.key;
  const detailStage = run.stages.find((stage) => stage.key === activeKey) ?? run.stages[0];
  const groups = catalog?.workflow_version === run.workflow_version
    ? catalog.phases.map((phase) => ({ ...phase, stages: run.stages.filter((stage) => stage.phase === phase.key) }))
    : [{ key: "history", title: run.workflow_version === "legacy-8-v1" ? "历史研究流程" : "研究流程", stages: run.stages }];
  const index = run.stages.findIndex((stage) => stage.key === detailStage?.key);
  return <>
    <div className="overview-layout workflow-overview">
      <section className="stage-panel" aria-labelledby="stage-heading"><div className="panel-heading"><div><div className="section-kicker">研究流程</div><h2 id="stage-heading">研究阶段</h2></div><span className="stage-total">{run.stages.filter((stage) => stage.status === "completed").length}<i> / </i>{run.stages.length}</span></div>
        {groups.map((phase) => <details className="workflow-phase" key={phase.key} open={phase.stages.some((stage) => stage.key === detailStage?.key)}><summary><h3>{phase.title}</h3><span>{phase.stages.filter((stage) => stage.status === "completed").length} / {phase.stages.length}</span></summary><div className="stage-list">{phase.stages.map((stage) => <button key={stage.key} className={`stage-row stage-row-${stage.status} ${detailStage?.key === stage.key ? "stage-row-selected" : ""}`} aria-pressed={detailStage?.key === stage.key} onClick={() => onSelectStage(stage.key)}>
          <span className={`stage-node node-${stage.status}`}>{stage.status === "completed" ? <Check size={14} /> : stage.status === "running" ? <LoaderCircle size={14} className="spin" /> : <span>{stage.order ?? run.stages.indexOf(stage) + 1}</span>}</span>
          <span className="stage-row-copy"><strong>{stage.title}</strong><small>{stage.detail || catalog?.stages.find((entry) => entry.key === stage.key)?.description}</small></span><span className={`stage-state state-${stage.status}`}>{stageStatusLabel(stage.status)}</span>
        </button>)}</div></details>)}
      </section>
      <section className="stage-detail-panel" aria-live="polite"><div className="detail-panel-top"><div><div className="section-kicker">阶段 {detailStage?.order ?? index + 1} · 修订 {detailStage?.result_revision ?? run.active_revision}</div><h2>{detailStage?.title ?? "研究阶段"}</h2></div><StageStatusBadge status={detailStage?.status ?? "pending"} /></div>
        {detailStage?.report ? <StageReportView report={detailStage.report} run={run} /> : detailStage ? <StageContents run={run} stage={detailStage.key} /> : <StageEmpty text="阶段信息尚未载入。" />}
        {detailStage?.detail && <div className="stage-detail-note">{detailStage.detail}</div>}
        <div className="stage-detail-footer"><span>结果以已保存的阶段汇报为准</span>{index > 0 && <button onClick={() => onSelectStage(run.stages[index - 1]!.key)} className="inline-action"><ArrowLeft size={14} />上一阶段</button>}{index < run.stages.length - 1 && <button onClick={() => onSelectStage(run.stages[index + 1]!.key)} className="inline-action">下一阶段<ArrowRight size={14} /></button>}</div>
      </section>
    </div>
    {run.available_actions.includes("intervene") && <InterventionForm run={run} busy={busy} onSubmit={onIntervene} />}
    <InterventionHistory run={run} />
  </>;
}

function StageContents({ run, stage }: { run: RunSnapshot; stage: StageKey }) {
  switch (stage) {
    case "brief": return <StageObject value={run.brief} empty="课题梳理尚未生成。" />;
    case "literature": return run.sources.length ? <SourceCompactList sources={run.sources.slice(0, 3)} /> : <StageEmpty text="文献来源将在检索完成后显示。" />;
    case "plan": return <PlanSummary run={run} />;
    case "experiment": return <ExperimentSnapshot run={run} />;
    case "analysis": return <StageObject value={run.analysis} empty="分析结果尚未生成。" />;
    case "writing": return run.paper_markdown ? <div className="mini-paper markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{run.paper_markdown.slice(0, 1700)}</ReactMarkdown>{run.paper_markdown.length > 1700 && <span className="content-truncated">预览已截取，查看完整论文 <ArrowRight size={13} /></span>}</div> : <StageEmpty text="论文草稿将在写作阶段生成。" />;
    case "review": return <StageObject value={run.review} empty="证据核查将在论文生成后开始。" />;
    case "export": return <ArtifactPreview artifacts={run.artifacts} />;
    default: return <StageEmpty text="本阶段完成后，会显示完整汇报、检查结果与相关文件。" />;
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
  return <div className="stage-empty"><div className="empty-data-mark"><span /><span /><span /></div><p>{text}</p></div>;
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

function InterventionForm({ run, busy, onSubmit }: { run: RunSnapshot; busy: boolean; onSubmit: (instruction: string, restartFrom?: RestartFrom, maxTokens?: number) => Promise<boolean> }) {
  const [instruction, setInstruction] = useState("");
  const [restartFrom, setRestartFrom] = useState<RestartFrom>(run.current_stage ?? run.stages[0]?.key ?? "");
  const [tokenBudget, setTokenBudget] = useState("");
  const [expanded, setExpanded] = useState(run.status === "failed");
  useEffect(() => {
    setRestartFrom(run.current_stage ?? run.stages[0]?.key ?? "");
    setTokenBudget("");
    setExpanded(run.status === "failed");
  }, [run.id, run.status]);
  const unsupportedScope = run.error?.code === "unsupported_research_scope" && !run.error.recoverable;
  const canIntervene = run.available_actions.includes("intervene");
  const selectedRestart = run.stages.find((stage) => stage.key === restartFrom);
  const effectiveRestart = run.stages.find((stage) => stage.key === selectedRestart?.feedback_restart);
  const startsRevision = run.status === "completed" || run.status === "failed";
  const requeuesRevision = startsRevision || run.status === "paused" || run.status === "queued";
  const requestedTokenBudget = tokenBudget.trim() ? Number(tokenBudget) : null;
  const invalidTokenBudget = requestedTokenBudget !== null && (
    !Number.isSafeInteger(requestedTokenBudget)
    || requestedTokenBudget <= run.budgets.max_tokens
    || requestedTokenBudget > MAX_TOKEN_BUDGET
  );
  const heading = unsupportedScope ? "该主题超出当前研究范围" : run.status === "cancelled" ? "研究已取消" : run.status === "completed" ? "基于本次结果开始新修订" : run.status === "failed" ? "修改方案并恢复研究" : "调整研究方向";
  const description = run.status === "cancelled"
    ? "已取消的研究无法创建新修订。"
    : unsupportedScope
      ? "所选数据集无法验证该主题。请返回工作台，选择受支持的课题并创建新研究。"
    : run.status === "failed"
      ? "可选提高 Token 上限，再重新执行受影响的阶段。"
    : requeuesRevision
      ? "提交后会创建新修订并重新执行受影响的阶段，旧版本的成果会保留。"
      : "补充约束或修改计划，系统会记录影响范围并更新后续产物。";
  const placeholder = run.status === "cancelled"
    ? "已取消的研究不能修订。"
    : unsupportedScope
      ? "请返回工作台创建一项受支持的新研究。"
    : run.status === "failed"
      ? "例如：缩小实验范围后，从研究设计阶段重新执行…"
      : run.status === "completed"
        ? "例如：基于已完成实验调整论文结构，并重新核查证据…"
        : "例如：增加随机森林基线，并将实验预算限制在 15 分钟…";
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!instruction.trim() || invalidTokenBudget) return;
    void onSubmit(instruction.trim(), restartFrom, requestedTokenBudget ?? undefined).then((success) => { if (success) setInstruction(""); });
  };
  return (
    <section className={`intervention-panel ${expanded ? "intervention-expanded" : ""}`} aria-labelledby="intervention-heading">
      <div className="intervention-symbol"><MessageSquareText size={18} /></div>
      <form onSubmit={submit} className="intervention-form">
        <div className="intervention-form-header"><div><h2 id="intervention-heading">{heading}</h2><p>{description}</p></div><button type="button" className="intervention-expand" onClick={() => setExpanded((value) => !value)} aria-label={expanded ? "收起" : "展开"}>{expanded ? <ChevronDown size={16} /> : <ArrowRight size={16} />}</button></div>
        <div className="intervention-input-row">
          <textarea value={instruction} onChange={(event) => setInstruction(event.target.value)} onFocus={() => setExpanded(true)} placeholder={placeholder} disabled={!canIntervene || busy} rows={expanded ? 3 : 2} />
          <button className="primary-button intervention-submit" type="submit" disabled={!instruction.trim() || !canIntervene || busy || invalidTokenBudget} title="提交研究意见">{busy ? <LoaderCircle className="spin" size={16} /> : <Send size={16} />}<span>提交意见</span></button>
        </div>
        {expanded && <div className="intervention-options"><div className="intervention-option-controls"><label className="restart-select"><span>从阶段重新执行</span><select value={restartFrom} onChange={(event) => setRestartFrom(event.target.value as RestartFrom)} disabled={!canIntervene || busy}>{run.stages.map((stage) => <option key={stage.key} value={stage.key}>{stage.title}</option>)}</select><ChevronDown size={13} /></label>{run.status === "failed" && !unsupportedScope && <label className="intervention-token-budget"><span>新 Token 上限 <small>可选</small></span><input type="number" min={run.budgets.max_tokens + 1} max={MAX_TOKEN_BUDGET} step={1} value={tokenBudget} onChange={(event) => setTokenBudget(event.target.value)} placeholder="输入更高的上限" disabled={busy} aria-invalid={invalidTokenBudget} /><small className="token-budget-help">当前 {run.budgets.max_tokens.toLocaleString()}；留空则沿用当前上限，最高 {MAX_TOKEN_BUDGET.toLocaleString()}。</small>{invalidTokenBudget && <small className="token-budget-error" role="alert">新上限需高于当前预算且不超过 {MAX_TOKEN_BUDGET.toLocaleString()}。</small>}</label>}</div><span className="intervention-hint"><span className="tiny-lock" />{requeuesRevision ? "新修订会保留已生成的旧版本产物。" : "意见将在安全节点应用，不会覆盖已保存的旧修订。"}</span></div>}
        {effectiveRestart && effectiveRestart.key !== restartFrom && <p className="intervention-footnote">此环节的修改将从「{effectiveRestart.title}」重新执行，重新编译并验证论文；手动模式下需要再次确认受影响阶段。</p>}
        {!expanded && <div className="intervention-footnote"><span className="tiny-lock" />{canIntervene ? requeuesRevision ? "提交后会创建新修订并重新排队。" : "研究运行期间的意见会在安全节点应用。" : unsupportedScope ? "当前研究范围不受支持，请返回工作台创建新研究。" : "已取消的研究不能继续修订。"}</div>}
      </form>
    </section>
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
  const visible = [...events].sort((a, b) => b.seq - a.seq).slice(0, expanded ? 30 : 4);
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

function SourcesPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <WorkflowReportsPanel run={run} phases={["literature", "hypothesis"]} title="文献来源" description="检索、筛选、知识提取与证据综合的汇报和原始来源文件。引用支持范围以实际查阅的摘要或全文为准。" icon={<BookOpen size={22} />} />;
  const sources = run.sources;
  return (
    <section className="content-section source-section">
      <div className="section-heading-row content-heading"><div><div className="section-kicker">文献证据</div><h2>文献来源</h2><p>来源记录与其可用文本范围分别标注，摘要不代表全文证据。</p></div><span className="subtle-count">{sources.length} 条记录</span></div>
      {sources.length ? <div className="source-grid">{sources.map((source) => <SourceCard source={source} key={source.id} />)}</div> : <LargeEmpty icon={<BookOpen size={20} />} title="还没有文献来源" description="文献条目会在检索阶段完成后展示，未核实的候选来源会明确标注。" />}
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
  return <div className="source-compact-list">{sources.map((source) => <div className="source-compact-row" key={source.id}><span className="source-compact-mark"><BookOpen size={14} /></span><div><strong>{source.title}</strong><small>{source.year ?? "年份未核实"} · {sourceStatusLabel(source.verification_status)}</small></div></div>)}<div className="compact-more">{sources.length === 3 ? "显示最近 3 条来源" : "来源记录"}</div></div>;
}

function ExperimentPanel({ run }: { run: RunSnapshot }) {
  if (run.workflow_version !== "legacy-8-v1") return <GeneratedExperimentPanel run={run} />;
  const experiment = asRecord(run.experiments);
  const summary = objectRows(experiment?.summary);
  const figures = run.artifacts.filter((artifact) => artifact.kind === "figure" && artifact.state === "valid");
  const resultArtifact = findExperimentResultsArtifact(run.artifacts);
  const conditionFailures = objectRows(experiment?.condition_failures);
  return (
    <section className="content-section experiment-section">
      <div className="section-heading-row content-heading"><div><div className="section-kicker">实验测量</div><h2>实验结果</h2><p>表格展示按随机种子汇总的均值与标准差；完整逐次测量保留在原始实验记录中。</p></div><span className="subtle-count">{experiment ? experimentStatusLabel(experiment.status) : run.current_stage === "experiment" ? "实验进行中" : "等待实验"}</span></div>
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
      ) : <LargeEmpty icon={<FlaskConical size={20} />} title="实验尚未执行" description="实验计划获批后会在本机 CPU 上运行，结果会带有随机种子、指标和运行时间。" />}
    </section>
  );
}

function GeneratedExperimentPanel({ run }: { run: RunSnapshot }) {
  return <WorkflowReportsPanel run={run} phases={["experiment_design", "experiment_execution", "analysis"]} title="实验结果" description="实验设计、代码、资源规划、实际运行、迭代改进与分析的完整汇报。测量、协议和代码文件附在对应汇报中。" icon={<FlaskConical size={22} />} />;
}

function WorkflowReportsPanel({ run, phases, title, description, icon }: { run: RunSnapshot; phases: string[]; title: string; description: string; icon: React.ReactNode }) {
  const stages = run.stages.filter((stage) => phases.includes(stage.phase ?? ""));
  const saved = stages.filter((stage) => stage.report);
  const visible = stages.filter((stage) => stage.report || stage.status !== "pending");
  const latestReport = saved.at(-1)?.key;
  return <section className="content-section workflow-reports-section"><div className="section-heading-row content-heading"><div><div className="section-kicker">阶段汇报与研究文件</div><h2>{title}</h2><p>{description}</p></div><span className="subtle-count">{saved.length} 份已保存汇报</span></div>
    {visible.length ? visible.map((stage) => <details className="experiment-report" key={stage.key} open={stage.key === run.current_stage || stage.key === latestReport}><summary>{stage.title}<StageStatusBadge status={stage.status} /></summary>{stage.report ? <StageReportView report={stage.report} run={run} /> : <p className="report-muted">{stage.detail || "本阶段状态已更新，汇报和文件会在后端登记完成后显示。"}</p>}</details>) : <LargeEmpty icon={icon} title="相关阶段汇报尚未登记" description="这里会显示已保存的研究汇报及对应文件。当前进度可在研究进度中查看。" />}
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
        <div className="experiment-fact"><span>数据集</span><strong>{datasetLabel(dataset, datasetId)}</strong><small>{[recordCount !== null ? `${recordCount.toLocaleString()} 条记录` : null, featureCount !== null ? `${featureCount} 项特征` : null, classCount !== null ? `${classCount} 个类别` : null].filter(Boolean).join(" · ") || "数据规模未记录"}</small></div>
        <div className="experiment-fact"><span>比较模型</span><strong>{models.length ? models.map(modelLabel).join("、") : "模型未记录"}</strong><small>{imputations.length ? `预处理：${imputations.map(imputationLabel).join("、")}` : "预处理方式未记录"}</small></div>
        <div className="experiment-fact"><span>测量进度</span><strong>{requestedCount !== null ? `${completedCount} / ${requestedCount} 次拟合` : `${completedCount} 次拟合`}</strong><small>{summaries.length} 项条件 · {seeds.length || "—"} 个随机种子</small></div>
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
      <span>逐种子测量与完整实验配置保留在原始记录中。</span>
      {artifact ? <a href={safeArtifactPath(artifact)} download><ArrowDownToLine size={14} />下载完整实验记录</a> : <span>可在成果文件中查看已保存记录。</span>}
    </div>
  );
}

function PaperPanel({ run }: { run: RunSnapshot }) {
  const paper = run.paper_markdown;
  return <PaperDelivery run={run} legacyPaper={paper ? <details className="legacy-manuscript" open><summary>历史文本版本</summary><article className="paper-preview markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: ({ src, alt }) => { const artifact = findFigureArtifact(src, run.artifacts); return artifact ? <img src={safeArtifactPath(artifact)} alt={alt ?? artifact.name} loading="lazy" /> : <span>该图表未关联到历史文件。</span>; } }}>{paper}</ReactMarkdown></article></details> : undefined} />;
}

function ArtifactsPanel({ run }: { run: RunSnapshot }) {
  const [filter, setFilter] = useState("all");
  const artifacts = run.artifacts.filter((artifact) => filter === "all" || artifact.stage === filter);
  return <section className="content-section artifacts-section"><div className="section-heading-row content-heading"><div><div className="section-kicker">过程与历史</div><h2>研究记录与历史文件</h2><p>包含阶段中间文件、旧修订与检查记录。正式论文请前往论文预览或最终成果。</p></div>{run.workflow_version === "legacy-8-v1" && <ExportButton run={run} />}</div>
    <label className="history-filter">按阶段查看<select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">全部阶段</option>{run.stages.map((stage) => <option key={stage.key} value={stage.key}>{stage.title}</option>)}</select></label>
    {artifacts.length ? <div className="artifact-list">{artifacts.map((artifact) => <ArtifactRow artifact={artifact} key={artifact.id} title={stageTitle(artifact.stage, run)} />)}</div> : <LargeEmpty icon={<FolderOpen size={20} />} title="暂无过程文件" description="阶段执行后，已登记的文件会显示在这里。" />}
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

function LargeEmpty({ icon, title, description }: { icon: React.ReactNode; title: string; description: string }) {
  return <div className="large-empty"><div className="large-empty-icon">{icon}</div><h3>{title}</h3><p>{description}</p></div>;
}

function StatusBadge({ status }: { status: RunSnapshot["status"] }) {
  return <span className={`status-badge status-badge-${status}`}><span />{statusLabel(status)}</span>;
}

function StageStatusBadge({ status }: { status: StageStatus }) {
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

function statusLabel(status: RunSnapshot["status"]) {
  const labels: Record<RunSnapshot["status"], string> = { queued: "排队中", running: "研究中", waiting_for_user: "等待确认", pausing: "正在暂停", paused: "已暂停", completed: "已完成", failed: "失败", cancelled: "已取消" };
  return labels[status] ?? status;
}

function stageStatusLabel(status: StageStatus) {
  const labels: Record<StageStatus, string> = { pending: "待开始", running: "进行中", completed: "已完成", failed: "失败", stale: "需更新", waiting_for_user: "待确认" };
  return labels[status] ?? status;
}

function stageTitle(stage: StageKey, run?: Pick<RunSnapshot, "stages">) {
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

function datasetName(config: PublicConfig | null, datasetId: string) {
  if (datasetId.startsWith("upload:")) return datasetId.slice("upload:".length) ? `已上传数据集 · ${datasetId.slice("upload:".length, 14)}` : "已上传数据集";
  return config?.datasets.find((item) => item.id === datasetId)?.name ?? datasetId;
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

function displayRunTitle(run: RunSnapshot) {
  const title = briefTitle(run.brief);
  if (title) return title;
  const topic = run.topic.trim();
  return topic.length > 100 ? `${topic.slice(0, 97).trimEnd()}…` : topic || "未命名研究";
}

function eventLabel(event: ResearchEvent, stages: RunSnapshot["stages"]) {
  if (event.stage) return stageTitle(event.stage, { stages });
  const labels: Record<string, string> = {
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

function formatShortDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "日期未知" : new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" }).format(date);
}

function formatLongDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "时间未知" : new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(date);
}

function formatDuration(value: number) {
  if (!Number.isFinite(value) || value <= 0) return "0 秒";
  if (value < 60) return `${Math.round(value)} 秒`;
  const minutes = Math.floor(value / 60);
  const seconds = Math.round(value % 60);
  return seconds ? `${minutes} 分 ${seconds} 秒` : `${minutes} 分钟`;
}

export default App;
