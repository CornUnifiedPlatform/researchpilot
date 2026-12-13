---
name: reproducible-experiment-runner
description: Runs generated scientific experiment scripts in an isolated environment with resource limits, validates structured JSON metrics, and emits SHA-256 artifact receipts.
---

# Reproducible Experiment Runner

`reproducible-experiment-runner` 是一个面向科研与数据科学智能体的**可复现实验执行与产物核验技能**。它封装了实验脚本的隔离执行（优先使用无网络、资源受限的 Docker 容器，也支持受超时限制的本地子进程）、结构化指标校验（JSON 数值完整性与非 NaN/Inf 检查）以及输出文件的 SHA-256 哈希凭证生成，方便不同 Agent 项目直接复用。

## 适用场景

- 科研智能体、数据分析智能体执行模型生成的 Python 实验脚本。
- 需要严格控制执行超时、隔离网络和密钥、并记录产物哈希以支持复现审计的场景。
- 替代裸 `subprocess.run`，为下游数据分析和论文写作提供可信的结构化执行凭证（`execution_receipt.json`）。

## 目录结构

```text
reproducible-experiment-runner/
├── SKILL.md
├── scripts/
│   └── run_isolated_experiment.py   # 隔离执行与 SHA-256 凭证生成器
├── examples/
│   └── sample_experiment.py         # 自包含示例实验（回归对比）
├── tests/
│   └── test_runner.py               # 单元测试
└── icon.png                         # Agentic Hub 图标
```

## 快速使用

### 本地隔离进程模式（开箱即用）

```bash
python3 scripts/run_isolated_experiment.py \
  --script examples/sample_experiment.py \
  --workdir /tmp/exp-demo \
  --timeout 60 \
  --mode subprocess
```

### Docker 受限容器模式（无网络、无宿主机密钥）

```bash
python3 scripts/run_isolated_experiment.py \
  --script examples/sample_experiment.py \
  --workdir /tmp/exp-demo \
  --mode docker \
  --image researchpilot-cpu:1 \
  --memory 2g \
  --cpus 2 \
  --timeout 180
```

## 输出说明

执行完成后，会在 `--workdir` 下生成 `execution_receipt.json`，包含：

- `status`：`ok` / `failed` / `timeout`
- `exit_code` 与 `wall_time_sec`
- `metrics_valid`：`results.json` 是否存在、可解析且不包含 `NaN`/`Inf`
- `artifacts`：工作目录下每个生成文件的相对路径、字节数与 `sha256` 校验值
- `stdout_tail` / `stderr_tail`：便于 Agent 自动诊断和修复脚本

## 依赖说明

- 仅依赖 Python 3.10+ 标准库；使用 `--mode docker` 时需本机已安装 Docker 并准备对应的 Python 镜像。
