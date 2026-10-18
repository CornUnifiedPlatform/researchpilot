import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ListTodo, LoaderCircle, Menu, Plus, RefreshCw, Search, X } from "lucide-react";
import { api } from "./api/client";
import type { PublicConfig, RunSnapshot, RunStatus, WorkflowCatalog } from "./api/types";
import { acceptSnapshot } from "./hooks/useResearchRun";
import { NewTaskDialog } from "./components/NewTaskDialog";
import { RunPage } from "./components/RunPage";
import { displayRunTitle, formatLongDate, stageTitle, StatusBadge, statusLabel } from "./components/ResearchViews";

function readRunId() { return new URLSearchParams(window.location.search).get("run"); }
const statuses: RunStatus[] = ["running", "waiting_for_user", "paused", "queued", "pausing", "completed", "failed", "cancelled"];

export default function App() {
  const [runId, setRunId] = useState(readRunId);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [catalog, setCatalog] = useState<WorkflowCatalog | null>(null);
  const [runs, setRuns] = useState<RunSnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [creating, setCreating] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const drawer = useRef<HTMLDialogElement>(null);
  const loadVersion = useRef(0);
  const load = useCallback(async () => {
    const generation = ++loadVersion.current;
    setLoading(true);
    try {
      const [configuration, workflow, result] = await Promise.all([api.config(), api.workflow(), api.listRuns(), api.health()]);
      if (generation !== loadVersion.current) return;
      setConfig(configuration); setCatalog(workflow);
      setRuns((previous) => result.runs.map((incoming) => acceptSnapshot(previous.find((item) => item.id === incoming.id) ?? null, incoming, incoming.id)!));
      setConnected(true); setError(null);
    } catch (reason) { if (generation === loadVersion.current) { setConnected(false); setError(reason instanceof Error ? reason.message : "无法读取任务。"); } }
    finally { if (generation === loadVersion.current) setLoading(false); }
  }, []);
  useEffect(() => {
    void load();
    const navigate = () => { setRunId(readRunId()); setMenuOpen(false); };
    window.addEventListener("popstate", navigate);
    return () => window.removeEventListener("popstate", navigate);
  }, [load]);
  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(null), 5000);
    return () => window.clearTimeout(timeout);
  }, [notice]);
  useEffect(() => {
    const returnFocus = document.activeElement as HTMLElement | null;
    if (menuOpen) drawer.current?.showModal(); else drawer.current?.close();
    return () => { if (menuOpen) { drawer.current?.close(); returnFocus?.focus(); } };
  }, [menuOpen]);
  const navigate = (id: string | null) => {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("run", id); else url.searchParams.delete("run");
    window.history.pushState({}, "", `${url.pathname}${url.search}${url.hash}`);
    setRunId(id); setMenuOpen(false);
  };
  const updateRun = useCallback((run: RunSnapshot) => setRuns((previous) => {
    const current = previous.find((item) => item.id === run.id) ?? null;
    const accepted = acceptSnapshot(current, run, run.id)!;
    return [accepted, ...previous.filter((item) => item.id !== run.id)].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }), []);
  const created = (run: RunSnapshot) => { updateRun(run); setCreating(false); navigate(run.id); setNotice("任务已创建。"); };
  const filtered = runs.filter((run) => (status === "all" || status === run.status) && `${run.topic} ${displayRunTitle(run)}`.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  const sidebar = <>
    <div className="sidebar-header"><button className="brand-name" onClick={() => navigate(null)}>ResearchPilot</button><button className="icon-button drawer-close" aria-label="关闭导航" onClick={() => setMenuOpen(false)}><X size={20} /></button></div>
    <div className="sidebar-body">
      <button className={`nav-item ${!runId ? "active" : ""}`} onClick={() => navigate(null)}><ListTodo size={18} />任务<span className="nav-count">{runs.length}</span></button>
      <nav className="sidebar-runs" aria-label="任务列表">{runs.map((run) => <button className={`sidebar-run ${runId === run.id ? "active" : ""}`} key={run.id} onClick={() => navigate(run.id)} title={run.topic}><span className={`status-dot status-${run.status}`} /><span>{displayRunTitle(run)}</span></button>)}</nav>
    </div>
    <div className="sidebar-bottom"><span className={`connection-dot ${connected ? "online" : "offline"}`} /><span>{connected ? "已连接" : "未连接"}</span><button className="icon-button" aria-label="刷新服务状态" disabled={loading} onClick={() => void load()}><RefreshCw size={16} className={loading ? "spin" : undefined} /></button></div>
  </>;
  return <div className="app-shell">
    <aside className="sidebar">{sidebar}</aside>
    <dialog ref={drawer} className="navigation-drawer" aria-label="导航" onCancel={(event) => { event.preventDefault(); setMenuOpen(false); }}>{menuOpen && sidebar}</dialog>
    <main className="main-shell">
      <div className="mobile-header"><button className="icon-button" aria-label="打开导航" onClick={() => setMenuOpen(true)}><Menu size={21} /></button><button onClick={() => navigate(null)}>ResearchPilot</button></div>
      {runId ? <RunPage key={runId} runId={runId} catalog={catalog} config={config} onBack={() => navigate(null)} onCreated={created} onSnapshot={updateRun} onNotice={setNotice} /> : <div className="home-page">
        <header className="page-header"><h1>任务</h1><button className="primary-button" disabled={!config || !catalog || !config.configured} onClick={() => setCreating(true)}><Plus size={17} />新建任务</button></header>
        <div className="task-toolbar"><label className="search-field"><Search size={18} /><input type="search" aria-label="搜索任务" placeholder="搜索任务" value={search} onChange={(event) => setSearch(event.target.value)} /></label><label className="status-filter">状态<select aria-label="状态" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">全部</option>{statuses.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}</select></label><button className="icon-button" aria-label="刷新任务" onClick={() => void load()} disabled={loading}><RefreshCw size={17} className={loading ? "spin" : undefined} /></button></div>
        <div className="home-content">
          {error ? <div className="empty-state"><p role="alert">{error}</p><button className="secondary-button" onClick={() => void load()}>重试</button></div> : loading && !runs.length ? <div className="empty-state"><LoaderCircle className="spin" size={22} />正在读取任务…</div> : <>
            {!config?.configured && config && <p className="inline-error" role="alert">研究服务尚未配置模型 API。</p>}
            {filtered.length ? <table className="task-table"><thead><tr><th>名称</th><th>状态</th><th>当前阶段</th><th>更新于</th></tr></thead><tbody>{filtered.map((run) => <tr key={run.id}><td><button className="task-title" onClick={() => navigate(run.id)}>{displayRunTitle(run)}</button></td><td><StatusBadge status={run.status} /></td><td>{run.current_stage ? stageTitle(run.current_stage, run) : "—"}</td><td><time dateTime={run.updated_at}>{formatLongDate(run.updated_at)}</time></td></tr>)}</tbody></table> : <div className="empty-state"><p>{search || status !== "all" ? "没有匹配的任务" : "暂无任务"}</p>{!search && status === "all" && <button className="secondary-button" disabled={!config?.configured} onClick={() => setCreating(true)}>新建任务</button>}</div>}
          </>}
        </div>
      </div>}
    </main>
    {creating && config && <NewTaskDialog config={config} catalog={catalog} onClose={() => setCreating(false)} onCreated={created} />}
    {notice && <div className="toast" role="status"><Check size={18} />{notice}<button className="icon-button" onClick={() => setNotice(null)} aria-label="关闭通知"><X size={16} /></button></div>}
  </div>;
}
