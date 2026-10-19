# ResearchPilot

ResearchPilot 是前后端分离的科研工作台：采用固定版本 AutoResearchClaw 的 23 阶段研究核心，通过真实的 openJiuwen 0.1.19 Swarmflow 执行模型角色，支持自动研究和每阶段人工审核。

任务内可切换自动和手动模式。自动模式执行文献检索、研究设计、CPU 实验、分析、写作、评审和修订，并在用户选定的阶段完成后等待审核；手动模式每阶段保存报告并等待批准。也可提出修改后重做，重新连接或恢复运行不会自动批准。

论文以 **PDF** 为主要成果，并提供排版源码、可复现程序、数据和图表。最终成果与过程/历史分开。引用、证据、编译、排版和评审问题未通过时，保存草稿并阻止最终发布。

## 本地启动

需要 Linux、Python 3.12、uv、Node.js 20+、Docker 和 Poppler（`pdfinfo`、`pdftotext`）。复制 `.env.example` 为本机 `.env`，设置模型提供方：

```dotenv
OPENAI_API=https://your-provider.example/v1
API_KEY=your-secret
RESEARCHPILOT_MODEL=gpt-5.6-terra
RESEARCHPILOT_REASONING_EFFORT=xhigh
RESEARCHPILOT_DATA_DIR=./data
RESEARCHPILOT_EXECUTION_IMAGE=researchpilot-cpu:1
```

```bash
uv sync --python /usr/bin/python3 --extra dev
docker build -t researchpilot-cpu:1 deploy/containers
uv run researchpilot serve
```

另开终端运行前端：

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

默认工作台 `http://127.0.0.1:5173`，API `http://127.0.0.1:8000`。密钥只由后端读取。生成代码和 LaTeX 在受限容器执行，无网络、无密钥；容器不可用时不会回退到宿主机执行。

独立部署前端时设置 `VITE_API_ORIGIN`，后端以 `RESEARCHPILOT_CORS_ORIGINS` 配置允许的 origin。使用 Vite 同源代理时，以 `RESEARCHPILOT_API_ORIGIN` 指定代理后端。REST、SSE 和成果下载共用同一 API origin。

## 研究与成果

新课题默认按研究问题选择数据和 CPU 实验，不再限定为固定的分类矩阵。Wine、Digits 和受约束的数值分类 CSV 仍可选择。默认预算是 128 次模型请求、800,000 tokens 和 3,600 秒实验/编译时间；三项上限均可从网页任务“设置”调整，系统不会自行提高预算。

模型等待上限独立于这些累计预算，默认每次角色调用 15 分钟，可在新建任务或任务“设置”中改为 1–30 分钟，保存后用于下一次调用。报错显示已达到本地等待上限时，可提高此项后恢复；若提供方提前超时，应检查提供方服务或网络。提高 CPU、Token 或调用总数不会延长模型等待时间。恢复失败阶段会重新执行该阶段的角色调用，并保留已有用量及历史文件。

最终复现包入口明确：

```text
paper.pdf
paper-source/
code/
data/
figures/
README.md
manifest.json
```

旧八阶段记录保留为 `legacy-8-v1` 历史成果，需要继续时显式克隆到新工作流。旧示例见 [历史交付索引](deliverables/README.md)，不应当作为新版论文质量的验收证明。

系统不保证正向结果、新颖发现或期刊录用。文献身份核验不等于论断获得支持，实际科学结论必须基于保存的来源和测量证据。

## 文档

- [使用指南](docs/usage.md)：启动、阶段审核、修改、恢复和成果下载
- [API 契约](docs/api.md)：可供独立前端和命令行客户端使用的 REST/SSE 接口
- [架构说明](docs/architecture.md)：状态、模型运行、隔离执行和出版边界
- [部署说明](deploy/README.md)与[执行镜像](deploy/containers/README.md)
- [第三方归属](THIRD_PARTY_NOTICES.md)：固定版本上游代码、补丁与许可证

任务控制与界面重构的验收记录见 [集成验证](.trellis/tasks/archive/2026-10/10-18-task-controls-ui-redesign/research/integration-validation.md)。代码与界面测试、真实研究论文、复现和上游对照分别验收；功能列表本身不证明论文质量与上游相当。
