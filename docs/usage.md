# 使用指南

ResearchPilot 按 AutoResearchClaw 的 23 个研究阶段运行。自动模式按选定的审核节点暂停；手动模式在每个阶段完成后停下，由用户批准或提出修改。

## 安装与启动

需要 Linux、Python 3.12、uv、Node.js 20+、Docker，以及用于检查 PDF 的 Poppler 工具（`pdfinfo`、`pdftotext`）。根目录 `.env.example` 列出配置名。复制为 `.env`，填写 `OPENAI_API` 和 `API_KEY`，模型默认为 `gpt-5.6-terra`，`RESEARCHPILOT_REASONING_EFFORT` 默认为 `xhigh`。默认不自动切换备用模型。

```bash
uv sync --python /usr/bin/python3 --extra dev
docker build -t researchpilot-cpu:1 deploy/containers
uv run researchpilot serve
```

容器镜像包含科学计算依赖、XeLaTeX 和中英文字体。首次构建需要网络；研究期间生成代码的容器不联网。API 进程需要访问本机 Docker 服务。镜像不可用时执行会明确失败，不会改为在宿主机运行生成代码。详见 [执行环境](../deploy/containers/README.md)。

另开终端：

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

前端通常在 `http://127.0.0.1:5173`，API 默认在 `http://127.0.0.1:8000`。更换 API 端口时同步设置 Vite 代理：

```bash
uv run researchpilot serve --port 8765
RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765 npm --prefix frontend run dev
```

独立部署前端时设置 `VITE_API_ORIGIN`，并将前端完整 origin 加入后端 `RESEARCHPILOT_CORS_ORIGINS`。前后端共享 HTTP 契约，无需共享运行目录或模型配置。见 [API 文档](api.md)。

## 新建研究

从任务列表点击“新建任务”，输入研究问题，选择语言、模式、审核节点和预算。默认的数据选项允许研究核心设计可在 CPU 上执行的实验；也可选择 Wine、Digits 或符合上传约束的数值分类 CSV。需要 GPU、不可用数据或超出资源预算的课题会暴露限制，系统不会编造实验。

默认上限为 128 次模型请求、800,000 tokens、3,600 秒实验及编译执行时间。重试也计入模型请求；实际 token 来自提供方用量。耗尽预算会停止并保存工作，系统不会自行提高用户上限。

## 模式、审核节点和预算

任务内可以切换“自动 / 手动”。正在执行的阶段按完成时已保存的设置决定是否等待审核。自动模式在“设置”中勾选需要审核的阶段，例如“实验设计”和“论文初稿”；所选阶段完成后保存报告并等待批准，再继续执行。未勾选的阶段自动推进。手动模式每阶段都审核，同时保留自动模式的节点选择。

已有待审核结果不会因切换为自动或取消勾选而跳过，仍需批准或提出修改。重做某个选定阶段时，新结果会再次等待审核。

“设置”直接提供模型调用、Token、CPU 时间（分钟）三个上限。运行中可以提高上限；如需降低，先暂停任务，再把上限调整到已使用和预留量以上。保存不会清零使用量或自动恢复任务；失败或暂停后仍需点击恢复。已完成、已取消和历史任务的设置为只读。

模型调用允许 4–1,024 次，Token 允许 1,000–10,000,000，CPU 时间允许 0.5–480 分钟。提高 CPU 总预算影响后续执行，已经启动的实验或编译保留原来的超时设置。

如果另一页面已经更改设置，保存会提示冲突；刷新当前设置、核对自己的修改后再次保存。实时研究进度更新不会清空正在输入的表单。

## 手动逐阶段参与

每个阶段结束后查看报告、成果、检查项及局限。满意时点击批准继续；需要修改时输入具体意见，再请求修改。系统保存指令和新修订，重新执行受影响的阶段，并在每个重做阶段再次等待批准。

浏览器关闭、断线、刷新或 API 重启不会代替用户批准。暂停只中断执行；恢复只继续未完成工作。最终验证完成后，手动模式仍需最后一次明确批准，论文才成为可导出的最终成果。

## 查看和下载

论文视图优先显示 PDF。最终成果集中列出论文、源码、程序、数据和图表，可下载完整复现包。论文源文件保留 Markdown/LaTeX 作为编辑材料，PDF 是主要阅读成果。

草稿会明确标识为草稿。未通过引用、证据、编译、排版或重大评审问题检查时，不会冒充最终论文。最终成果在“文件”页查看，中间报告、调试记录及旧修订通过“记录”查看，不混入默认成果包。

最终包包含：

```text
paper.pdf
paper-source/
code/
data/
figures/
README.md
manifest.json
```

解压后依照包内 README 的实际命令复现实验。镜像、依赖和输入记录用于核对环境；计时等环境敏感结果应与数值测量分开比较。

维护者可用 [独立复现工具](../scripts/REPRODUCTION.md) 从下载的 ZIP 在新隔离目录重跑，检查环境、重新生成的结果及数值差异。该工具先移除明确标记的旧输出，避免把包内已有结果误当成复现成功。

## API 与命令行

工作台并非运行研究的必要条件。`scripts/run_demo.py` 通过公开 API 创建或跟进运行，`scripts/verify_deliverables.py` 独立检查下载成果。先查看各脚本 `--help` 了解当前参数。自动模式示例：

```bash
uv run python scripts/run_demo.py --base-url http://127.0.0.1:8000 --model gpt-5.6-terra --cpu-only
uv run python scripts/verify_deliverables.py deliverables/demo/<run-id>
```

日常手动研究由用户在工作台或 API 明确决策。`scripts/validate_manual.py` 是单独的自动验收客户端：调用它会按测试计划提交批准和修改，验证全部阶段、幂等及恢复行为。这类决策会标明来自测试客户端，不等于用户已审核论文。

## 历史研究

旧八阶段记录保留原始结果与下载，标记为历史工作流。需要继续研究时使用“克隆到新流程”，新运行从 23 个待执行阶段开始，并保留来源关联。旧结果不会被标成已通过新增的文献、评审或 PDF 检查。
