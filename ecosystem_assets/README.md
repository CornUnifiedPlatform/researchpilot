# ResearchPilot openJiuwen 生态资产

本目录收录了从 ResearchPilot 开发过程中抽象沉淀的通用 **openJiuwen** 生态资产，均遵循 [openJiuwen Agentic Hub](https://agentichub.openjiuwen.com/) 发布规范，可独立运行并复用到其他科研、数据分析或工程评审智能体项目中。

| 资产名称 | 类型 | 说明 | 路径 |
| --- | --- | --- | --- |
| `research-peer-review-swarm` | Swarm Skill | 多角色科研论文与实验证据对抗评审蜂群技能（方法评审员 + 证据与复现审计员 + 修订主席），基于 Swarmflow 并行编排，附确定性数值/引用核验脚本 | [swarm-skills/research-peer-review-swarm](swarm-skills/research-peer-review-swarm/) |
| `reproducible-experiment-runner` | Skill | 受限环境可复现实验执行与结构化指标核验技能，支持 Docker 隔离或超时受控子进程执行，自动校验 `results.json` 并生成带 SHA-256 校验值的 `execution_receipt.json` | [skills/reproducible-experiment-runner](skills/reproducible-experiment-runner/) |

## 本地自测

```bash
# 1. 运行多角色评审的确定性证据核验
python3 ecosystem_assets/swarm-skills/research-peer-review-swarm/scripts/audit_evidence.py \
  --manuscript ecosystem_assets/swarm-skills/research-peer-review-swarm/examples/manuscript.md \
  --results ecosystem_assets/swarm-skills/research-peer-review-swarm/examples/results.json \
  --bib ecosystem_assets/swarm-skills/research-peer-review-swarm/examples/references.bib

# 2. 运行隔离实验执行技能示例
python3 ecosystem_assets/skills/reproducible-experiment-runner/scripts/run_isolated_experiment.py \
  --script ecosystem_assets/skills/reproducible-experiment-runner/examples/sample_experiment.py \
  --workdir /tmp/reproducible-runner-demo \
  --mode subprocess

# 3. 运行单元测试
pytest ecosystem_assets/
```
