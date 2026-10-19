import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ChevronRight, FileText, ListTodo, LoaderCircle, Plus, RefreshCw, Search, X } from "lucide-react";
import { api } from "./api/client";
import type { PublicConfig, RunSnapshot, RunStatus, WorkflowCatalog } from "./api/types";
import { acceptSnapshot } from "./hooks/useResearchRun";
import { NewTaskDialog } from "./components/NewTaskDialog";
import { RunPage } from "./components/RunPage";
import { displayRunTitle, formatLongDate, stageTitle, StatusBadge, statusLabel } from "./components/ResearchViews";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarHeader, SidebarInset, SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarTrigger, useSidebar } from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";

function readRunId() { return new URLSearchParams(window.location.search).get("run"); }
const statuses: RunStatus[] = ["running", "waiting_for_user", "paused", "queued", "pausing", "completed", "failed", "cancelled"];

interface NavigationProps {
  runId: string | null;
  runs: RunSnapshot[];
  connected: boolean;
  loading: boolean;
  canCreate: boolean;
  onNavigate: (id: string | null) => void;
  onCreate: () => void;
  onRefresh: () => void;
}

/** sidebar-07 composition, with the demo account/team menus replaced by real tasks. */
function ResearchSidebar({ runId, runs, connected, loading, canCreate, onNavigate, onCreate, onRefresh }: NavigationProps) {
  const { setOpenMobile, isMobile, state } = useSidebar();
  const collapsed = !isMobile && state === "collapsed";
  const navigate = (id: string | null) => { onNavigate(id); setOpenMobile(false); };
  useEffect(() => { setOpenMobile(false); }, [runId, setOpenMobile]);
  return <Sidebar collapsible="icon" variant="inset" className="sidebar">
    <SidebarHeader className="h-14 shrink-0 justify-center px-2">
      <div className="flex items-center gap-1">
        <SidebarMenu className="min-w-0">
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" onClick={() => navigate(null)} tooltip="ResearchPilot" aria-label="ResearchPilot" className="h-10 font-semibold text-foreground">
              <ListTodo className="size-5" /><span className="truncate text-base tracking-tight group-data-[collapsible=icon]:hidden">ResearchPilot</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {isMobile && <Button variant="ghost" size="icon" aria-label="关闭导航" onClick={() => setOpenMobile(false)}><X className="size-4" /></Button>}
      </div>
    </SidebarHeader>
    <SidebarContent className="min-h-0 px-1">
      <SidebarGroup className="gap-3">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton isActive={!runId} onClick={() => navigate(null)} tooltip="任务" aria-label="任务" className="h-10">
              <ListTodo /><span>任务</span><span className="ml-auto tabular-nums text-muted-foreground group-data-[collapsible=icon]:hidden">{runs.length}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
          {runId && <SidebarMenuItem>
            <SidebarMenuButton onClick={() => { setOpenMobile(false); onCreate(); }} disabled={!canCreate} tooltip="新建任务" className="h-10"><Plus /><span>新建任务</span></SidebarMenuButton>
          </SidebarMenuItem>}
        </SidebarMenu>
        <Separator className="my-1" />
        <nav aria-label="任务列表">
          <SidebarMenu className="gap-1.5">
            {runs.map((run) => <SidebarMenuItem key={run.id}>
              <SidebarMenuButton isActive={runId === run.id} onClick={() => navigate(run.id)} tooltip={displayRunTitle(run)} title={run.topic} aria-label={displayRunTitle(run)} className="sidebar-run h-10 font-normal">
                <FileText className="text-muted-foreground" /><span>{displayRunTitle(run)}</span>
              </SidebarMenuButton>
            </SidebarMenuItem>)}
          </SidebarMenu>
        </nav>
      </SidebarGroup>
    </SidebarContent>
    <SidebarFooter className="sidebar-bottom shrink-0 border-t border-sidebar-border px-3 py-3 group-data-[collapsible=icon]:px-2" data-testid="connection-status">
      <div className={cn("flex h-8 items-center gap-2", collapsed && "justify-center")} title={connected ? "已连接" : "未连接"}>
        <span className={cn("size-2 shrink-0 rounded-full", connected ? "bg-emerald-600" : "bg-rose-600")} />
        {!collapsed && <><span className="text-sm text-muted-foreground">{connected ? "已连接" : "未连接"}</span><Button className="ml-auto size-8" variant="ghost" size="icon" aria-label="刷新服务状态" disabled={loading} onClick={onRefresh}><RefreshCw className={cn("size-4", loading && "animate-spin")} /></Button></>}
        {collapsed && <span className="sr-only">{connected ? "已连接" : "未连接"}</span>}
      </div>
    </SidebarFooter>
  </Sidebar>;
}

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
  const [notice, setNotice] = useState<string | null>(null);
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
    const navigate = () => setRunId(readRunId());
    window.addEventListener("popstate", navigate);
    return () => window.removeEventListener("popstate", navigate);
  }, [load]);
  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(null), 5000);
    return () => window.clearTimeout(timeout);
  }, [notice]);
  const navigate = (id: string | null) => {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("run", id); else url.searchParams.delete("run");
    window.history.pushState({}, "", `${url.pathname}${url.search}${url.hash}`);
    setRunId(id);
  };
  const updateRun = useCallback((run: RunSnapshot) => setRuns((previous) => {
    const current = previous.find((item) => item.id === run.id) ?? null;
    const accepted = acceptSnapshot(current, run, run.id)!;
    return [accepted, ...previous.filter((item) => item.id !== run.id)].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }), []);
  const created = (run: RunSnapshot) => { updateRun(run); setCreating(false); navigate(run.id); setNotice("任务已创建。"); };
  const filtered = runs.filter((run) => (status === "all" || status === run.status) && `${run.topic} ${displayRunTitle(run)}`.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  const canCreate = !!config?.configured && !!catalog;
  return <SidebarProvider className="app-shell overflow-hidden" style={{ "--sidebar-width": "17rem", "--sidebar-width-icon": "3.5rem" } as React.CSSProperties}>
    <ResearchSidebar runId={runId} runs={runs} connected={connected} loading={loading} canCreate={canCreate} onNavigate={navigate} onCreate={() => setCreating(true)} onRefresh={() => void load()} />
    <SidebarInset className="main-shell min-h-0 min-w-0 overflow-hidden md:border md:border-border">
      <header className="shell-header flex h-14 shrink-0 items-center gap-3 border-b px-4 md:px-6">
        <SidebarTrigger className="-ml-1 size-8" />
        <Separator orientation="vertical" className="h-4" />
        <button onClick={() => navigate(null)} className="rounded-sm text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">任务</button>
        {runId && <><ChevronRight className="size-4 text-muted-foreground" /><span className="text-sm">研究详情</span></>}
      </header>
      {runId ? <RunPage key={runId} runId={runId} catalog={catalog} config={config} onBack={() => navigate(null)} onCreated={created} onSnapshot={updateRun} onNotice={setNotice} /> : <div className="home-page flex min-h-0 flex-1 flex-col">
        <header className="page-header flex shrink-0 items-center justify-between gap-4 px-5 py-6 md:px-8 md:py-7">
          <h1 className="text-2xl font-semibold tracking-tight">任务</h1>
          <Button disabled={!canCreate} onClick={() => setCreating(true)}><Plus className="size-4" />新建任务</Button>
        </header>
        <div className="task-toolbar flex shrink-0 flex-wrap items-center gap-3 px-5 pb-5 md:px-8">
          <div className="relative w-full sm:max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input type="search" aria-label="搜索任务" placeholder="搜索任务" value={search} onChange={(event) => setSearch(event.target.value)} className="pl-9" />
          </div>
          <Select value={status} onValueChange={setStatus}><SelectTrigger className="w-36 sm:ml-auto" aria-label="状态"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">全部状态</SelectItem>{statuses.map((value) => <SelectItem key={value} value={value}>{statusLabel(value)}</SelectItem>)}</SelectContent></Select>
          <Button variant="outline" size="icon" aria-label="刷新任务" onClick={() => void load()} disabled={loading}><RefreshCw className={cn("size-4", loading && "animate-spin")} /></Button>
        </div>
        <div className="home-content min-h-0 flex-1 overflow-auto px-5 pb-6 md:px-8">
          {error ? <div className="flex min-h-64 flex-col items-center justify-center gap-4 text-center"><p role="alert" className="text-destructive">{error}</p><Button variant="outline" onClick={() => void load()}>重试</Button></div> : loading && !runs.length ? <div role="status" aria-label="正在读取任务" className="space-y-4 rounded-lg border p-5"><LoaderCircle className="size-5 animate-spin text-muted-foreground" />{[0, 1, 2, 3].map((key) => <Skeleton key={key} className="h-12 w-full" />)}</div> : <>
            {!config?.configured && config && <p className="mb-4 rounded-lg border border-destructive/20 bg-destructive/5 p-4 text-destructive" role="alert">研究服务尚未配置模型 API。</p>}
            {filtered.length ? <div className="overflow-hidden rounded-lg border"><Table className="task-table table-fixed"><TableHeader><TableRow className="bg-muted/50 hover:bg-muted/50"><TableHead className="w-auto px-4">名称</TableHead><TableHead className="w-24 px-3 sm:w-28">状态</TableHead><TableHead className="hidden w-36 px-4 lg:table-cell">当前阶段</TableHead><TableHead className="hidden w-48 px-4 xl:table-cell">更新于</TableHead></TableRow></TableHeader><TableBody>{filtered.map((run) => <TableRow key={run.id}><TableCell className="px-4 py-5"><button className="task-title line-clamp-2 text-left text-sm font-medium leading-6 break-words hover:underline focus-visible:outline-2 focus-visible:outline-ring" title={run.topic} onClick={() => navigate(run.id)}>{displayRunTitle(run)}</button></TableCell><TableCell className="px-3 py-5"><StatusBadge status={run.status} /></TableCell><TableCell className="hidden px-4 py-5 text-muted-foreground lg:table-cell">{run.current_stage ? stageTitle(run.current_stage, run) : "—"}</TableCell><TableCell className="hidden px-4 py-5 text-muted-foreground xl:table-cell"><time dateTime={run.updated_at}>{formatLongDate(run.updated_at)}</time></TableCell></TableRow>)}</TableBody></Table></div> : <div className="flex min-h-64 items-center justify-center rounded-lg border text-muted-foreground"><p>{search || status !== "all" ? "没有匹配的任务" : "暂无任务"}</p></div>}
          </>}
        </div>
      </div>}
    </SidebarInset>
    {creating && config && <NewTaskDialog config={config} catalog={catalog} onClose={() => setCreating(false)} onCreated={created} />}
    {notice && <div className="toast fixed bottom-5 left-1/2 z-50 flex w-max max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-3 rounded-lg border bg-background py-2 pl-4 pr-2 text-sm shadow-lg" role="status"><Check className="size-4 text-emerald-700" /><span>{notice}</span><Button variant="ghost" size="icon" className="size-8" onClick={() => setNotice(null)} aria-label="关闭通知"><X className="size-4" /></Button></div>}
  </SidebarProvider>;
}
