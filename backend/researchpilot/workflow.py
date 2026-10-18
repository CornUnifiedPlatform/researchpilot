"""The backend-owned versioned research catalog and routing contracts."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum

WORKFLOW_VERSION = "autoresearchclaw-23-v1"
LEGACY_WORKFLOW_VERSION = "legacy-8-v1"
PHASES = (
    ("scope", "研究范围"),
    ("literature", "文献与知识"),
    ("hypothesis", "综合与假设"),
    ("experiment_design", "实验设计"),
    ("experiment_execution", "实验执行"),
    ("analysis", "分析与决策"),
    ("writing", "论文与评审"),
    ("finalization", "质量与成果交付"),
)


@dataclass(frozen=True)
class StageDefinition:
    key: str
    title: str
    phase: str
    order: int
    description: str


_STAGE_DATA = (
    ("topic_init", "研究主题", "scope", "明确研究问题、范围和可用资源。"),
    ("problem_decompose", "问题分解", "scope", "建立可检验的问题树并排列优先级。"),
    ("search_strategy", "检索策略", "literature", "制定检索式、来源和筛选计划。"),
    ("literature_collect", "文献收集", "literature", "检索并去重真实来源。"),
    ("literature_screen", "文献筛选", "literature", "记录纳入排除依据。"),
    ("knowledge_extract", "知识提取", "literature", "提取来源知识并标明实际查阅范围。"),
    ("synthesis", "证据综合", "hypothesis", "综合证据并确定研究缺口。"),
    ("hypothesis_gen", "假设生成", "hypothesis", "构造有证据依据的可检验假设。"),
    ("experiment_design", "实验设计", "experiment_design", "制定方法、基线、消融、指标和协议。"),
    ("code_generation", "实验代码", "experiment_design", "生成可执行的研究项目并验证。"),
    ("resource_planning", "资源规划", "experiment_design", "安排有限的 CPU、时间和模型预算。"),
    ("experiment_run", "实验运行", "experiment_execution", "隔离执行实验并记录真实测量。"),
    ("iterative_refine", "迭代改进", "experiment_execution", "修订代码、重做实验并记录变化。"),
    ("result_analysis", "结果分析", "analysis", "分析测量、比较、不确定性和局限。"),
    ("research_decision", "研究决策", "analysis", "依据证据继续、改进或调整假设。"),
    ("paper_outline", "论文提纲", "writing", "规划各节论证、图表和引用。"),
    ("paper_draft", "论文初稿", "writing", "逐节撰写完整论文。"),
    ("peer_review", "同行评审", "writing", "从至少两个角度评审证据和表达。"),
    ("paper_revision", "论文修订", "writing", "逐项回应并解决评审意见。"),
    ("quality_gate", "质量检查", "finalization", "检查内容、证据和重大修订问题。"),
    ("knowledge_archive", "知识归档", "finalization", "记录复现方法、来源和研究总结。"),
    ("export_publish", "PDF 与成果整理", "finalization", "编译不可变候选论文和复现包。"),
    ("citation_verify", "最终验证", "finalization", "只读验证候选成果、引用和证据。"),
)
STAGES = tuple(StageDefinition(*row[:3], i, row[3]) for i, row in enumerate(_STAGE_DATA, 1))
STAGE_KEYS = tuple(stage.key for stage in STAGES)
STAGE_BY_KEY = {stage.key: stage for stage in STAGES}


def canonical_review_stages(stages: list[str]) -> list[str]:
    if len(set(stages)) != len(stages):
        raise ValueError("review_stages cannot contain duplicates")
    if set(stages) - set(STAGE_KEYS):
        raise ValueError("review_stages must use keys from the workflow catalog")
    return [stage for stage in STAGE_KEYS if stage in stages]


class RuntimeOutcome(StrEnum):
    QUEUED = "queued"
    WAITING = "waiting"
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"


class WorkflowConflict(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def catalog() -> dict:
    return {
        "workflow_version": WORKFLOW_VERSION,
        "phases": [{"key": key, "title": title} for key, title in PHASES],
        "stages": [asdict(stage) for stage in STAGES],
        "modes": ["auto", "manual"],
    }


def initial_workflow_stages() -> list[dict]:
    return [
        {**asdict(stage), "status": "pending", "approval_status": "not_required"}
        for stage in STAGES
    ]


def downstream(stage: str) -> tuple[str, ...]:
    if stage not in STAGE_BY_KEY:
        raise WorkflowConflict("unknown_stage", "Unknown research stage.")
    return STAGE_KEYS[STAGE_KEYS.index(stage) :]


def following(stage: str) -> str | None:
    index = STAGE_KEYS.index(stage) + 1
    return STAGE_KEYS[index] if index < len(STAGE_KEYS) else None


def feedback_restart(stage: str) -> str:
    """Final-document feedback must regenerate sources before compiling/verifying."""
    downstream(stage)
    return "paper_revision" if stage in {"export_publish", "citation_verify"} else stage
