# ResearchPilot

ResearchPilot 是一个本机运行、可以人工介入的科研工作台。输入研究 Topic 后，系统会组织文献调研、研究设计、CPU 实验、结果分析、论文撰写和证据核查，并把过程与成果保存为可追溯的项目记录。

首版聚焦公开或用户提供的表格分类数据。演示题目研究训练样本量和特征缺失对轻量分类模型表现及计算成本的影响；实验使用 scikit-learn 自带数据集，不需要 GPU 或实验数据下载。系统不会保证得到正向结果或新颖发现，实际结论以运行保存的测量数据为准。

本次已用 `gpt-6-astra` 完成真实演示：72 次 CPU 测量、24 组结果汇总，以及可追溯的 KNN 基线介入。中文参赛 PPT、示例论文、实验成果包和验收记录见 [交付文件索引](deliverables/README.md)。自动证据评审通过数字一致性与引用身份检查，论文仍作为待人工审阅的草稿交付。

## 本地启动

需要 Linux、Python 3.12、uv、Node.js 20+ 和 npm。首次运行前，在项目根目录创建 `.env`，仅填写本机使用的 OpenAI 兼容 API 地址和密钥：

```dotenv
OPENAI_API=https://your-provider.example/v1
API_KEY=your-secret
RESEARCHPILOT_MODEL=gpt-6-astra
RESEARCHPILOT_DATA_DIR=./data
```

`OPENAI_API` 是服务端使用的 API 基地址，`API_KEY` 是服务端密钥；两者不会发送给浏览器或写入研究成果。密钥字段和值不要放进终端截图、PPT、日志或问题报告。

安装后端依赖并启动 API：

```bash
uv sync --python /usr/bin/python3 --extra dev
uv run researchpilot serve
```

另开终端启动中文工作台：

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

打开终端显示的本地 Vite 地址，通常是 `http://127.0.0.1:5173`。后端默认监听 `http://127.0.0.1:8000`。研究记录和文件保存在 `RESEARCHPILOT_DATA_DIR` 下；默认目录为项目根目录的 `data/`。

如果本机的 8000 端口已被占用，可让后端和前端代理都使用 8765：

```bash
uv run researchpilot serve --port 8765
RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765 npm --prefix frontend run dev
```

使用这个端口运行演示脚本时，也需指定 API 地址：

```bash
uv run python scripts/run_demo.py --base-url http://127.0.0.1:8765 --model gpt-6-astra --cpu-only
```

在当前 Linux 主机上长期运行后端时，使用 [systemd 服务配置](deploy/README.md) 设置自动重启和开机启动，避免终端会话结束后 API 停止、工作台请求返回 500。

## 运行完整演示

先启动后端。下面的命令会创建真实的模型驱动研究任务、执行本机 CPU 实验、等待完成并下载快照、单项产物和成果 ZIP：

```bash
uv run python scripts/run_demo.py --model gpt-6-astra --cpu-only
```

默认 Topic 是小样本和特征缺失对轻量分类的影响。`--output` 默认是 `deliverables/demo/`，每次运行会新建以 run ID 命名的子目录；其中包括 `run.json`、`artifact_manifest.json`、逐项下载的 `artifacts/`、`bundle.zip`，失败时还会保存脱敏后的 `diagnostics.json`。这条命令不会用固定样例或伪造结果替代真实运行。

如果运行已由工作台或 API 创建，可用同一脚本跟进并导出，不会创建新运行：

```bash
uv run python scripts/run_demo.py --base-url http://127.0.0.1:8765 --run-id <run-id>
```

若之前留有 `diagnostics.json`，脚本会将其归档到 `diagnostics-history/`，保留旧失败记录。

要在计划完成后提交一次有版本记录的研究方向修改，可使用：

```bash
uv run python scripts/run_demo.py \
  --model gpt-6-astra \
  --intervene "请保留当前数据和比较方法，在讨论中明确说明结果是描述性比较，不作显著性推断。"
```

计划阶段完成后，脚本会保存介入前快照，把这条意见作为新修订提交，并从研究计划重跑后续阶段。只有最终快照记录了实际生效的介入，脚本才报告成功。人工检查点的答复是另一种工作台操作。若修改未生效、模型、检索服务或研究流程失败，脚本会退出非零，并保留当前快照和诊断信息。

运行交付核验：

```bash
uv run python scripts/verify_deliverables.py deliverables/demo/<run-id>
```

核验器会检查运行状态、阶段、文件校验和、ZIP 结构、论文引用与书目元数据、JSON/CSV 指标一致性、论文中是否出现实测结果、PDF 文件头尾及凭据泄露。没有成功编译 PDF 时会报告警告；存在但损坏的 PDF 属于错误。

## 研究边界

- 实验执行器只接受经过验证的分类实验配置，当前支持 wine、digits 和符合约束的用户 CSV；它不会执行模型生成的任意 shell 或 Python 代码。
- 样本缺失通过可复现的合成 MCAR 掩码模拟。训练与测试划分、随机种子、预处理范围和结果摘要都会保存；重复使用测试集选择方案时必须在产物中披露。
- 论文引用来自 OpenAlex 和 Crossref 等公开书目服务。元数据可验证论文身份，不等于系统读完全文，也不自动证明某个论断受到该论文支持。
- PDF 取决于本机可用的排版工具链。即使 PDF 编译失败，Markdown、LaTeX、参考文献、实验代码和测量数据仍保留；失败原因会记录在运行产物中。
- 研究 API 需要网络访问模型服务和公开书目服务；数据集和实验本身在本机运行。CPU、调用次数和 token 预算用于限制任务规模，不构成精确费用报价。

## 架构与生态

ResearchPilot 通过 `openjiuwen==0.1.19` 调用官方 Swarmflow 工作流运行时，以 JiuwenSwarm/WorkSwarm 使用的底层 openJiuwen 能力组织研究角色。ResearchPilot 自己负责持久运行状态、人工修改、事件、产物版本、科学实验工具和中文工作台；它没有启动或捆绑独立 WorkSwarm 桌面端和 IM 连接器。

AutoResearchClaw、AI-Scientist-v3 和 Dr. Claw 的相关功能作为产品与流程设计参考。当前发行内容没有复制或分发这三个仓库的代码或界面资源。具体依赖与来源见 [第三方归属说明](THIRD_PARTY_NOTICES.md) 和 [架构说明](docs/architecture.md)。

## 文档

- [使用指南](docs/usage.md)：启动、运行、介入和查看成果
- [架构说明](docs/architecture.md)：数据流、状态归属和边界
- [竞赛材料](docs/competition/README.md)：项目介绍、归属和中文演示 PPT 生成
