---
name: research-peer-review-swarm
description: Multi-role adversarial peer review and evidence audit swarm skill for research manuscripts, experimental results, and citations.
kind: swarm-skill
roles:
  - id: method-reviewer
    description: Evaluates experimental design, baseline fairness, statistical validity, and potential methodological flaws.
  - id: evidence-auditor
    description: Verifies that reported tables, numbers, figures, and citations strictly match executed result files and bibliography entries.
  - id: revision-chair
    description: Synthesizes conflicting review findings into a prioritized, actionable revision checklist and publish/revise decision.
---

# Research Peer Review Swarm

`research-peer-review-swarm` 是一个基于 **openJiuwen Swarmflow** 构建的多角色科研同行评审与证据核验蜂群技能。它将论文初稿、实验结果文件（`results.json`）与参考文献（`references.bib`）交给三个职责独立的智能体协作审查，避免单个模型既当作者又当审稿人时的盲区，帮助研究者在投稿或交付前快速定位方法漏洞、数据不一致和引用缺失。

## 适用场景

- 科研论文、技术报告或实验总结在投稿/答辩前的自动化预审。
- AI 辅助科研工作流中的质量门禁（如 ResearchPilot 的论文评审与修订阶段）。
- 团队内部对实验结果与图表数值的一致性复核。

## 角色分工与协作流程

1. **`method-reviewer`（方法评审员）**与 **`evidence-auditor`（证据与复现审计员）** 并行启动，分别从实验方法学与数据证据两个独立视角独立审查，互不干扰。
2. **`evidence-auditor`** 可直接调用随附的确定性脚本 `scripts/audit_evidence.py`，自动核对文稿中的关键数值与 `results.json`、正文引用键与 `references.bib` 的对应关系，生成可追溯的核验报告。
3. **`revision-chair`（修订主席）** 汇总两位评审员的意见和自动化核验报告，区分阻断性问题与一般改进建议，输出结构化的修订清单与放行结论（`approve` / `revise` / `reject`）。

## 目录结构

```text
research-peer-review-swarm/
├── SKILL.md
├── workflow.py                 # openJiuwen Swarmflow 多角色协作流程
├── scripts/
│   └── audit_evidence.py       # 确定性数值与引用核验工具
├── examples/
│   ├── manuscript.md           # 示例论文片段
│   ├── results.json            # 示例实验指标
│   └── references.bib          # 示例 BibTeX 文献库
├── tests/
│   └── test_audit_evidence.py  # 单元测试
└── icon.png                    # Agentic Hub 图标
```

## 快速使用

### 1. 运行确定性证据核验脚本（无需模型 API）

```bash
python3 scripts/audit_evidence.py \
  --manuscript examples/manuscript.md \
  --results examples/results.json \
  --bib examples/references.bib
```

脚本会输出 JSON 格式的核验报告，包含：
- `numeric_checks`：文稿中引用的关键指标是否与 `results.json` 在允许误差内一致；
- `citation_checks`：正文 `[@key]` / `\cite{key}` 是否全部存在于 `references.bib`，以及是否存在未引用条目；
- `verdict`：`pass` 或 `needs_revision`。

### 2. 通过 openJiuwen Swarmflow 运行三角色评审

在安装了 `openjiuwen>=0.1.19` 的环境中，将本目录的 `workflow.py` 传入 `openjiuwen.agent_teams.workflow.run_swarmflow`：

```python
from pathlib import Path
from openjiuwen.agent_teams.workflow import run_swarmflow

result = await run_swarmflow(
    str(Path("workflow.py").resolve()),
    args={
        "manuscript": Path("examples/manuscript.md").read_text(encoding="utf-8"),
        "evidence_audit_json": audit_json_text,
        "research_topic": "Robust regression under response contamination",
    },
    model_config=your_team_model_config,
)
```

## 输入与输出

- **输入参数**：
  - `research_topic`（str）：研究主题说明
  - `manuscript`（str）：待评审的论文 Markdown 或 LaTeX 文本
  - `evidence_audit_json`（str）：`audit_evidence.py` 生成的确定性核验报告 JSON
- **输出结果**：
  - `method_review`：方法学评审意见
  - `evidence_review`：证据与复现性审计意见
  - `decision`：修订主席汇总的最终决议与分优先级修改清单

## 依赖说明

- 证据核验脚本：仅依赖 Python 3.10+ 标准库，无第三方依赖。
- 多角色蜂群执行：`openjiuwen>=0.1.19`。
