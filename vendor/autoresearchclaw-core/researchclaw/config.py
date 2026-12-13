"""Upstream config data types; construction is owned by the stage facade."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
import sys
import yaml
DEFAULT_PYTHON_PATH = '.venv/Scripts/python.exe' if sys.platform == 'win32' else '.venv/bin/python3'
CONFIG_SEARCH_ORDER: tuple[str, ...] = ('config.arc.yaml', 'config.yaml')
_VALID_NETWORK_POLICIES = {'none', 'setup_only', 'pip_only', 'full'}
EXAMPLE_CONFIG = 'config.researchclaw.example.yaml'
REQUIRED_FIELDS = ('project.name', 'research.topic', 'runtime.timezone', 'notifications.channel', 'knowledge_base.root', 'llm.base_url', 'llm.api_key_env')
KB_SUBDIRS = ('questions', 'literature', 'experiments', 'findings', 'decisions', 'reviews')
PROJECT_MODES = {'docs-first', 'semi-auto', 'full-auto'}
KB_BACKENDS = {'markdown', 'obsidian'}
EXPERIMENT_MODES = {'simulated', 'sandbox', 'docker', 'ssh_remote', 'colab_drive', 'agentic', 'collider_agent', 'biology_agent', 'stat_agent'}
CLI_AGENT_PROVIDERS = {'llm', 'claude_code', 'codex'}

@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

@dataclass(frozen=True)
class ProjectConfig:
    name: str
    mode: str = 'docs-first'
    profile: str = ''

@dataclass(frozen=True)
class ResearchConfig:
    topic: str
    domains: tuple[str, ...] = ()
    daily_paper_count: int = 0
    quality_threshold: float = 0.0
    graceful_degradation: bool = True

@dataclass(frozen=True)
class RuntimeConfig:
    timezone: str
    max_parallel_tasks: int = 1
    approval_timeout_hours: int = 12
    retry_limit: int = 0

@dataclass(frozen=True)
class NotificationsConfig:
    channel: str
    target: str = ''
    on_stage_start: bool = False
    on_stage_fail: bool = False
    on_gate_required: bool = True

@dataclass(frozen=True)
class KnowledgeBaseConfig:
    backend: str
    root: str
    obsidian_vault: str = ''

@dataclass(frozen=True)
class OpenClawBridgeConfig:
    use_cron: bool = False
    use_message: bool = False
    use_memory: bool = False
    use_sessions_spawn: bool = False
    use_web_fetch: bool = False
    use_browser: bool = False

@dataclass(frozen=True)
class AcpConfig:
    """ACP (Agent Client Protocol) settings."""
    agent: str = 'claude'
    cwd: str = '.'
    acpx_command: str = ''
    session_name: str = 'researchclaw'
    timeout_sec: int = 1800
    max_turns: int = 1

@dataclass(frozen=True)
class LlmConfig:
    provider: str
    base_url: str = ''
    wire_api: str = 'chat_completions'
    api_key_env: str = ''
    api_key: str = ''
    primary_model: str = ''
    fallback_models: tuple[str, ...] = ()
    s2_api_key: str = ''
    notes: str = ''
    timeout_sec: int = 600
    reviewer_model: str = ''
    reviewer_provider: str = ''
    reviewer_base_url: str = ''
    reviewer_api_key: str = ''
    reviewer_api_key_env: str = ''
    debate_enabled: bool = False
    debate_rounds: int = 1
    tournament_enabled: bool = False
    tournament_candidates: int = 3
    acp: AcpConfig = field(default_factory=AcpConfig)

@dataclass(frozen=True)
class LiteratureSearchConfig:
    """Configuration for Stage 4 academic literature search backends."""
    sources: tuple[str, ...] = ('openalex', 'semantic_scholar', 'arxiv')
    max_results_per_query: int = 40
    inter_query_delay_sec: float = 1.5
    openalex_email: str = 'researchclaw@users.noreply.github.com'
    openalex_api_key: str = ''
    openalex_api_key_env: str = 'OPENALEX_API_KEY'
    s2_api_key: str = ''
    s2_api_key_env: str = 'S2_API_KEY'

@dataclass(frozen=True)
class SecurityConfig:
    hitl_required_stages: tuple[int, ...] = (5, 9, 20)
    allow_publish_without_approval: bool = False
    redact_sensitive_logs: bool = True

@dataclass(frozen=True)
class SandboxConfig:
    python_path: str = DEFAULT_PYTHON_PATH
    gpu_required: bool = False
    allowed_imports: tuple[str, ...] = ('math', 'random', 'json', 'csv', 'numpy', 'torch', 'sklearn')
    max_memory_mb: int = 4096

@dataclass(frozen=True)
class SshRemoteConfig:
    host: str = ''
    user: str = ''
    port: int = 22
    key_path: str = ''
    gpu_ids: tuple[int, ...] = ()
    remote_workdir: str = '/tmp/researchclaw_experiments'
    remote_python: str = 'python3'
    setup_commands: tuple[str, ...] = ()
    use_docker: bool = False
    docker_image: str = 'researchclaw/experiment:latest'
    docker_network_policy: str = 'none'
    docker_memory_limit_mb: int = 8192
    docker_shm_size_mb: int = 2048
    timeout_sec: int = 600
    scp_timeout_sec: int = 300
    setup_timeout_sec: int = 300

@dataclass(frozen=True)
class ColabDriveConfig:
    """Configuration for Google Drive-based async Colab execution."""
    drive_root: str = ''
    poll_interval_sec: int = 30
    timeout_sec: int = 3600
    setup_script: str = ''

@dataclass(frozen=True)
class DockerSandboxConfig:
    """Configuration for Docker-based experiment sandbox."""
    image: str = 'researchclaw/experiment:latest'
    gpu_enabled: bool = True
    gpu_device_ids: tuple[int, ...] = ()
    memory_limit_mb: int = 8192
    network_policy: str = 'setup_only'
    pip_pre_install: tuple[str, ...] = ()
    auto_install_deps: bool = True
    shm_size_mb: int = 2048
    container_python: str = '/usr/bin/python3'
    keep_containers: bool = False

@dataclass(frozen=True)
class AgenticConfig:
    """Configuration for the agentic experiment mode.

    Launches a coding agent (e.g. Claude Code) inside a Docker container
    with full shell access so it can run arbitrary CLI commands, write code,
    and iteratively complete the experiment.
    """
    image: str = 'researchclaw/experiment:latest'
    agent_cli: str = 'claude'
    agent_install_cmd: str = 'npm install -g @anthropic-ai/claude-code'
    network_policy: str = 'full'
    timeout_sec: int = 1800
    memory_limit_mb: int = 8192
    gpu_enabled: bool = False
    mount_skills: bool = True
    allow_shell_commands: bool = True
    max_turns: int = 50

@dataclass(frozen=True)
class ColliderAgentConfig:
    """Configuration for ColliderAgent physics experiment mode.

    Uses Claude Code CLI together with ColliderAgent skills (FeynRules,
    MadGraph5, MadAnalysis5 via Magnus cloud) to run end-to-end collider
    physics simulations from a natural-language Lagrangian description.

    Workflow:
    1. Stage 10 generates a detailed physics prompt (collider_plan.md)
    2. Stage 12 invokes ``claude -p`` with ColliderAgent skills mounted
    3. Claude Code orchestrates the pheno-pipeline (model → events → analysis)
    4. Figures and data files are collected as experiment artifacts
    """
    collider_agent_dir: str = 'external/agents/ColliderAgent'
    working_dir: str = 'collider_workspace'
    timeout_sec: int = 7200
    claude_binary: str = ''
    extra_args: tuple[str, ...] = ('--dangerously-skip-permissions',)
    install_skills: bool = True
    max_turns: int = 150
    magnus_address: str = ''
    magnus_token: str = ''
    incremental: bool = False

@dataclass(frozen=True)
class BiologyAgentConfig:
    """Configuration for Biology-Agent (constraint-based metabolic modelling).

    Uses Claude Code CLI together with Biology-Agent skills (gsmm-builder,
    fba-simulator, flux-analyzer, etc.) to run end-to-end FBA / pFBA / FVA /
    knockout pipelines from a natural-language biology prompt. Mirrors the
    ColliderAgent integration but targets COBRApy + BIGG genome-scale
    metabolic modelling instead of HEP Monte-Carlo simulation.

    Workflow:
    1. Stage 10 generates a biology execution prompt (biology_plan.md).
    2. Stage 12 invokes ``claude -p`` with Biology-Agent skills mounted.
    3. Claude Code orchestrates the metabolic pipeline (model -> medium ->
       FBA -> pFBA -> FVA -> knockout screen -> figures).
    4. Figures, CSV flux tables, and JSON results are collected as
       experiment artifacts.
    """
    biology_agent_dir: str = 'external/agents/Biology-Agent'
    working_dir: str = 'biology_workspace'
    timeout_sec: int = 3600
    claude_binary: str = ''
    extra_args: tuple[str, ...] = ('--dangerously-skip-permissions',)
    install_skills: bool = True
    max_turns: int = 100
    magnus_address: str = ''
    magnus_token: str = ''

@dataclass(frozen=True)
class StatAgentConfig:
    """Configuration for stat_research_agent (statistical research domain).

    Mirrors :class:`BiologyAgentConfig` / :class:`ColliderAgentConfig` but
    targets simulation-study / inference research via Claude Code +
    stat_research_agent skills (stat-problem-formulator,
    stat-method-proposer, stat-experiment-designer, ...).

    The agent is plain CPU Python (numpy/scipy/pandas/sklearn/statsmodels)
    so there is no Magnus dependency — fields are kept for symmetry.
    """
    stat_agent_dir: str = 'external/agents/stat_research_agent'
    working_dir: str = 'stat_workspace'
    timeout_sec: int = 1800
    claude_binary: str = ''
    extra_args: tuple[str, ...] = ('--dangerously-skip-permissions',)
    install_skills: bool = True
    max_turns: int = 100
    magnus_address: str = ''
    magnus_token: str = ''

@dataclass(frozen=True)
class CodeAgentConfig:
    """Configuration for the advanced multi-phase code generation agent."""
    enabled: bool = True
    architecture_planning: bool = True
    sequential_generation: bool = True
    hard_validation: bool = True
    hard_validation_max_repairs: int = 4
    exec_fix_max_iterations: int = 3
    exec_fix_timeout_sec: int = 60
    tree_search_enabled: bool = False
    tree_search_candidates: int = 3
    tree_search_max_depth: int = 2
    tree_search_eval_timeout_sec: int = 120
    review_max_rounds: int = 2

@dataclass(frozen=True)
class OpenCodeConfig:
    """OpenCode 'Beast Mode' — external AI coding agent for complex experiments.

    Requires: npm i -g opencode-ai@latest
    """
    enabled: bool = True
    auto: bool = True
    complexity_threshold: float = 0.2
    model: str = ''
    timeout_sec: int = 600
    max_retries: int = 1
    workspace_cleanup: bool = True

@dataclass(frozen=True)
class BenchmarkAgentConfig:
    """Configuration for the BenchmarkAgent multi-agent system."""
    enabled: bool = True
    enable_hf_search: bool = True
    max_hf_results: int = 10
    enable_web_search: bool = True
    max_web_results: int = 5
    web_search_min_local: int = 3
    tier_limit: int = 2
    min_benchmarks: int = 1
    min_baselines: int = 2
    prefer_cached: bool = True
    max_iterations: int = 2

@dataclass(frozen=True)
class FigureAgentConfig:
    """Configuration for the FigureAgent multi-agent system."""
    enabled: bool = True
    min_figures: int = 3
    max_figures: int = 8
    max_iterations: int = 3
    render_timeout_sec: int = 30
    use_docker: bool | None = None
    docker_image: str = 'researchclaw/experiment:latest'
    output_format: str = 'python'
    gemini_api_key: str = ''
    gemini_model: str = 'gemini-2.5-flash-image'
    nano_banana_enabled: bool = True
    strict_mode: bool = False
    dpi: int = 300

@dataclass(frozen=True)
class ExperimentRepairConfig:
    """Experiment repair loop — diagnose and fix failed experiments before paper writing.

    When enabled, after Stage 14 (result_analysis) the pipeline:
    1. Diagnoses experiment failures (missing deps, crashes, OOM, time guard, etc.)
    2. Assesses experiment quality (full_paper / preliminary_study / technical_report)
    3. If quality is insufficient, generates targeted repair prompts
    4. Re-runs experiment with fixes, up to ``max_cycles`` times
    5. Selects best results across all cycles for paper writing
    """
    enabled: bool = True
    max_cycles: int = 3
    min_completion_rate: float = 0.5
    min_conditions: int = 2
    use_opencode: bool = True
    timeout_sec_per_cycle: int = 600

@dataclass(frozen=True)
class CliAgentConfig:
    """CLI-based code generation backend for Stages 10 & 13.

    provider: "llm"          — use existing LLM chat API (default, backward-compatible)
              "claude_code"  — Claude Code CLI (``claude -p``)
              "codex"        — OpenAI Codex CLI (``codex exec``)

    Auth for claude_code: ANTHROPIC_AUTH_TOKEN + ANTHROPIC_BASE_URL env vars.
    Auth for codex:       OPENAI_API_KEY env var.
    """
    provider: str = 'llm'
    binary_path: str = ''
    model: str = ''
    max_budget_usd: float = 5.0
    timeout_sec: int = 600
    extra_args: tuple[str, ...] = ()

@dataclass(frozen=True)
class ExperimentConfig:
    mode: str = 'simulated'
    time_budget_sec: int = 300
    max_iterations: int = 10
    max_refine_duration_sec: int = 0
    metric_key: str = 'primary_metric'
    metric_direction: str = 'minimize'
    keep_threshold: float = 0.0
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)
    docker: DockerSandboxConfig = field(default_factory=DockerSandboxConfig)
    agentic: AgenticConfig = field(default_factory=AgenticConfig)
    collider_agent: ColliderAgentConfig = field(default_factory=ColliderAgentConfig)
    biology_agent: BiologyAgentConfig = field(default_factory=BiologyAgentConfig)
    stat_agent: StatAgentConfig = field(default_factory=StatAgentConfig)
    ssh_remote: SshRemoteConfig = field(default_factory=SshRemoteConfig)
    colab_drive: ColabDriveConfig = field(default_factory=ColabDriveConfig)
    code_agent: CodeAgentConfig = field(default_factory=CodeAgentConfig)
    opencode: OpenCodeConfig = field(default_factory=OpenCodeConfig)
    benchmark_agent: BenchmarkAgentConfig = field(default_factory=BenchmarkAgentConfig)
    figure_agent: FigureAgentConfig = field(default_factory=FigureAgentConfig)
    repair: ExperimentRepairConfig = field(default_factory=ExperimentRepairConfig)
    cli_agent: CliAgentConfig = field(default_factory=CliAgentConfig)

@dataclass(frozen=True)
class MetaClawPRMConfig:
    """PRM quality gate settings for MetaClaw bridge."""
    enabled: bool = False
    api_base: str = ''
    api_key_env: str = ''
    api_key: str = ''
    model: str = 'gpt-5.4'
    votes: int = 3
    temperature: float = 0.6
    gate_stages: tuple[int, ...] = (5, 9, 15, 20)

@dataclass(frozen=True)
class MetaClawLessonToSkillConfig:
    """Settings for converting lessons into MetaClaw skills."""
    enabled: bool = True
    min_severity: str = 'warning'
    max_skills_per_run: int = 3

@dataclass(frozen=True)
class MetaClawBridgeConfig:
    """MetaClaw integration bridge configuration."""
    enabled: bool = False
    proxy_url: str = 'http://localhost:30000'
    skills_dir: str = '~/.metaclaw/skills'
    fallback_url: str = ''
    fallback_api_key: str = ''
    prm: MetaClawPRMConfig = field(default_factory=MetaClawPRMConfig)
    lesson_to_skill: MetaClawLessonToSkillConfig = field(default_factory=MetaClawLessonToSkillConfig)

@dataclass(frozen=True)
class WebSearchConfig:
    """Configuration for web search and crawling capabilities."""
    enabled: bool = True
    tavily_api_key: str = ''
    tavily_api_key_env: str = 'TAVILY_API_KEY'
    enable_scholar: bool = True
    enable_crawling: bool = True
    enable_pdf_extraction: bool = True
    max_web_results: int = 10
    max_scholar_results: int = 10
    max_crawl_urls: int = 5

@dataclass(frozen=True)
class ExportConfig:
    """Configuration for paper export and LaTeX generation."""
    target_conference: str = 'neurips_2025'
    authors: str = 'Anonymous'
    bib_file: str = 'references'

@dataclass(frozen=True)
class PromptsConfig:
    """Configuration for prompt externalization.

    ``custom_file`` points at a YAML that can override whole stage templates.
    ``extra_prompts`` maps ``stage_name -> path|inline`` and is appended to
    the user prompt of that stage at render time (alongside evolution-overlay
    memory). Values are treated as file paths when the path exists on disk,
    otherwise as inline text. Useful for domain hints that don't warrant a
    full template override — e.g. extra physics-specific guidance for
    ``synthesis`` or ``paper_draft`` in an HEP run.
    """
    custom_file: str = ''
    extra_prompts: tuple[tuple[str, str], ...] = ()

@dataclass(frozen=True)
class MemoryConfig:
    """Configuration for the persistent evolutionary memory system."""
    enabled: bool = True
    store_dir: str = '.researchclaw/memory'
    embedding_model: str = 'text-embedding-3-small'
    max_entries_per_category: int = 500
    decay_half_life_days: int = 90
    confidence_threshold: float = 0.3
    inject_at_stages: tuple[int, ...] = (1, 9, 10, 17)

@dataclass(frozen=True)
class SkillsConfig:
    """Configuration for the dynamic skills library."""
    enabled: bool = True
    builtin_dir: str = ''
    custom_dirs: tuple[str, ...] = ()
    external_dirs: tuple[str, ...] = ()
    auto_match: bool = True
    max_skills_per_stage: int = 3
    fallback_matching: bool = True

@dataclass(frozen=True)
class KnowledgeGraphConfig:
    """Configuration for the research knowledge graph."""
    enabled: bool = False
    store_path: str = '.researchclaw/knowledge_graph'
    max_entities: int = 10000
    auto_update: bool = True

@dataclass(frozen=True)
class ServerConfig:
    """Web server configuration."""
    enabled: bool = False
    host: str = '0.0.0.0'
    port: int = 8080
    cors_origins: tuple[str, ...] = ('*',)
    auth_token: str = ''
    voice_enabled: bool = False
    whisper_model: str = 'whisper-1'
    whisper_api_url: str = ''

@dataclass(frozen=True)
class DashboardConfig:
    """Dashboard configuration."""
    enabled: bool = True
    refresh_interval_sec: int = 5
    max_log_lines: int = 1000
    browser_notifications: bool = True

@dataclass(frozen=True)
class MultiProjectConfig:
    """C1: Multi-project parallel management."""
    enabled: bool = False
    projects_dir: str = '.researchclaw/projects'
    max_concurrent: int = 2
    shared_knowledge: bool = True

@dataclass(frozen=True)
class ServerEntryConfig:
    """Single compute server entry for C2."""
    name: str = ''
    host: str = ''
    server_type: str = 'ssh'
    gpu: str = ''
    vram_gb: int = 0
    priority: int = 1
    cost_per_hour: float = 0.0
    scheduler: str = ''
    cloud_provider: str = ''

@dataclass(frozen=True)
class ServersConfig:
    """C2: Multi-server resource scheduling."""
    enabled: bool = False
    servers: tuple[ServerEntryConfig, ...] = ()
    prefer_free: bool = True
    failover: bool = True
    monitor_interval_sec: int = 60

@dataclass(frozen=True)
class MCPIntegrationConfig:
    """C3: MCP standardized integration."""
    server_enabled: bool = False
    server_port: int = 3000
    server_transport: str = 'stdio'
    external_servers: tuple[dict, ...] = ()

@dataclass(frozen=True)
class OverleafConfig:
    """C4: Overleaf bidirectional sync."""
    enabled: bool = False
    git_url: str = ''
    branch: str = 'main'
    auto_push: bool = True
    auto_pull: bool = False
    poll_interval_sec: int = 300
COPILOT_MODES = ('co-pilot', 'auto-pilot', 'zero-touch')

@dataclass(frozen=True)
class TrendsConfig:
    """D1: Research trend tracking."""
    enabled: bool = False
    domains: tuple[str, ...] = ()
    daily_digest: bool = True
    digest_time: str = '08:00'
    max_papers_per_day: int = 20
    trend_window_days: int = 30
    sources: tuple[str, ...] = ('arxiv', 'semantic_scholar')

@dataclass(frozen=True)
class CoPilotConfig:
    """D2: Interactive co-pilot mode."""
    mode: str = 'auto-pilot'
    pause_at_gates: bool = True
    pause_at_every_stage: bool = False
    feedback_timeout_sec: int = 3600
    allow_branching: bool = True
    max_branches: int = 3

@dataclass(frozen=True)
class QualityAssessorConfig:
    """D3: Paper quality assessor."""
    enabled: bool = True
    dimensions: tuple[str, ...] = ('novelty', 'rigor', 'clarity', 'impact', 'experiments')
    venue_recommendation: bool = True
    score_history: bool = True

@dataclass(frozen=True)
class CalendarConfig:
    """D4: Conference deadline calendar."""
    enabled: bool = False
    target_venues: tuple[str, ...] = ()
    reminder_days_before: tuple[int, ...] = (30, 14, 7, 3, 1)
    auto_plan: bool = True

@dataclass(frozen=True)
class RCConfig:
    project: ProjectConfig
    research: ResearchConfig
    runtime: RuntimeConfig
    notifications: NotificationsConfig
    knowledge_base: KnowledgeBaseConfig
    openclaw_bridge: OpenClawBridgeConfig
    llm: LlmConfig
    literature_search: LiteratureSearchConfig = field(default_factory=LiteratureSearchConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    experiment: ExperimentConfig = field(default_factory=ExperimentConfig)
    export: ExportConfig = field(default_factory=ExportConfig)
    prompts: PromptsConfig = field(default_factory=PromptsConfig)
    web_search: WebSearchConfig = field(default_factory=WebSearchConfig)
    metaclaw_bridge: MetaClawBridgeConfig = field(default_factory=MetaClawBridgeConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    skills: SkillsConfig = field(default_factory=SkillsConfig)
    knowledge_graph: KnowledgeGraphConfig = field(default_factory=KnowledgeGraphConfig)
    multi_project: MultiProjectConfig = field(default_factory=MultiProjectConfig)
    compute_servers: ServersConfig = field(default_factory=ServersConfig)
    mcp: MCPIntegrationConfig = field(default_factory=MCPIntegrationConfig)
    overleaf: OverleafConfig = field(default_factory=OverleafConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    dashboard: DashboardConfig = field(default_factory=DashboardConfig)
    trends: TrendsConfig = field(default_factory=TrendsConfig)
    copilot: CoPilotConfig = field(default_factory=CoPilotConfig)
    quality_assessor: QualityAssessorConfig = field(default_factory=QualityAssessorConfig)
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    hitl: object = field(default=None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
