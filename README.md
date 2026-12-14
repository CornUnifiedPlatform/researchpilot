# ResearchPilot

ResearchPilot 是一个面向研究生和小型科研团队的科研智能体工作台。基于 **openJiuwen 0.1.19 Swarmflow** 执行多角色智能体协作，覆盖从课题立项、文献调研、研究假设、实验设计、隔离执行、数据分析、论文写作到同行评审与复现包交付的 23 个研究阶段，并支持研究者在关键节点随时介入审核与修改。

- **在线体验**：[https://researchpilot.us-sanjose2.xsms.eu.org/](https://researchpilot.us-sanjose2.xsms.eu.org/)
- **开源仓库**：[https://github.com/CornUnifiedPlatform/researchpilot](https://github.com/CornUnifiedPlatform/researchpilot)
- **参赛团队**：潮玉米的团队（首届 openJiuwen 智能体创新大赛）

## 核心特性

1. **端到端 23 阶段科研闭环**：将一次研究划分为研究范围、文献与知识、综合与假设、实验设计、实验执行、分析与决策、论文写作与评审、质量核验与交付 8 大环节、23 个阶段，自动保存每个阶段的报告、中间产物与运行日志。
2. **基于 openJiuwen Swarmflow 的多角色协同**：利用 `openjiuwen==0.1.19` 的 `run_swarmflow`、`DeepAgentSpec`、`WorkflowObserver`、`BudgetLedger`、`AbortSignal`、`InProcessMessager` 及 `Runner` 回调框架，统一调度文献分析、代码编写、数据分析、论文撰写与评审角色，实时同步进度、模型用量和重试诊断。
3. **自动 / 手动混合运行与人工修订**：支持自动推进并在指定审核节点（如研究假设、实验设计、论文初稿）暂停确认，也支持全手动逐阶段审批；提出修改意见时可指定回退阶段，保留历史修订记录方便对比。
4. **混合隔离执行（Docker CPU + 可选 Colab GPU）**：常规统计与机器学习实验以及 LaTeX 论文编译在无网络、无密钥、资源受限的本地 Docker 容器中运行；配置 `RESEARCHPILOT_COLAB_GPU` 后，深度神经网络训练可自动路由至 Google Colab NVIDIA L4 / T4 GPU 隔离运行时，采用无状态轮询与 SHA-256 产物校验确保运行记录和实验图表完全可溯源。
5. **结构化成果与一键复现包**：最终交付完整论文 PDF 以及配套源码、实验代码、原始数据、图表与清单（在线工作台已完整跑通 **LENS：CIFAR-10 ResNet-8 标签平滑与校准 GPU 深度研究** 与 **HARP：重尾数据稳健回归 CPU 研究** 两个 23 阶段全流程示例）：
   ```text
   paper.pdf
   paper-source/
   code/
   data/
   figures/
   README.md
   manifest.json
   ```

## 快速启动

### 环境要求

- Linux，Python 3.12+，[uv](https://docs.astral.sh/uv/)
- Node.js 20+ 与 npm
- Docker（用于运行受限实验与 LaTeX 编译镜像 `researchpilot-cpu:1`）
- Poppler（`pdfinfo`、`pdftotext`）

### 方式一：一键启动脚本

```bash
cp .env.example .env
# 编辑 .env，填写你的模型服务地址 OPENAI_API 与密钥 API_KEY
bash scripts/start_local.sh
```

### 方式二：分步手动启动

1. 配置环境变量（复制 `.env.example` 为 `.env`）：

```dotenv
OPENAI_API=https://your-provider.example/v1
API_KEY=your-secret
RESEARCHPILOT_MODEL=gpt-6.3-astra
RESEARCHPILOT_REASONING_EFFORT=medium
RESEARCHPILOT_DATA_DIR=./data
RESEARCHPILOT_EXECUTION_IMAGE=researchpilot-cpu:1
# 可选：启用 Google Colab GPU 远端训练（按优先级依次尝试，如 L4,T4）
# RESEARCHPILOT_COLAB_GPU=L4,T4
```

2. 安装依赖、构建执行镜像并启动后端：

```bash
uv sync --python /usr/bin/python3 --extra dev
docker build -t researchpilot-cpu:1 deploy/containers
uv run researchpilot serve
```

3. 启动前端工作台：

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

启动后访问 `http://127.0.0.1:5173`（后端 API 默认 `http://127.0.0.1:8000`，健康检查 `GET /api/health`）。点击右上角「新建任务」即可直接选择内置的 3 个预设示例课题体验，或输入自定义研究问题与 CSV 数据。

独立部署前端时可通过 `VITE_API_ORIGIN` 指定后端地址，后端通过 `RESEARCHPILOT_CORS_ORIGINS` 配置允许的跨域来源；使用 Vite 同源代理时设置 `RESEARCHPILOT_API_ORIGIN`。

## openJiuwen 生态资产

项目沉淀了两个可独立复用、符合 openJiuwen Agentic Hub 规范的通用生态资产，位于 [ecosystem_assets/](ecosystem_assets/)：

- **Swarm Skill — [research-peer-review-swarm](ecosystem_assets/swarm-skills/research-peer-review-swarm/)**：多角色科研论文与实验证据对抗评审蜂群技能（方法评审员 + 证据与复现审计员 + 修订主席），附带可独立运行的数值/引用核验脚本。
- **Skill — [reproducible-experiment-runner](ecosystem_assets/skills/reproducible-experiment-runner/)**：受限环境可复现实验执行与结构化指标核验技能，支持容器/隔离进程执行、超时控制、指标采集与 SHA-256 产物凭证生成。

## 项目文档

- [使用指南](docs/usage.md)：任务启动、阶段审核、修改重做、暂停恢复与成果下载
- [API 契约](docs/api.md)：REST 与 SSE 接口说明
- [架构说明](docs/architecture.md)：前后端分层、openJiuwen Swarmflow 运行机制与容器隔离边界
- [前端界面说明](docs/frontend-ui.md)：工作台组件与交互设计
- [部署说明](deploy/README.md) 与 [执行镜像说明](deploy/containers/README.md)
- [第三方归属与许可](THIRD_PARTY_NOTICES.md)：开源依赖与上游许可证声明
