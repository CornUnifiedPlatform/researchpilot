# ResearchPilot 竞赛材料

> 历史材料：本页的演示内容与 PPT 生成说明针对旧 `legacy-8-v1` 工作流。新版 23 阶段、逐阶段审批与 PDF 交付请以[使用指南](../usage.md)和[API 文档](../api.md)为准。旧演示不是新版质量验收。

本目录包含中文项目介绍、三分钟演示稿和生态归属说明。最终参赛 PPTX 由 `scripts/build_presentation.py` 根据一次已完成的真实运行快照、该运行的本地成果目录和工作台截图生成。

## 生成最终演示文稿

使用项目虚拟环境里的 Python：

```bash
uv run python scripts/build_presentation.py \
  --run-json deliverables/demo/<run-id>/run.json \
  --artifact-root data/runs/<run-id> \
  --screenshot-workbench deliverables/demo/<run-id>/workbench.png \
  --screenshot-intervention deliverables/demo/<run-id>/intervention.png \
  --output deliverables/competition/ResearchPilot_参赛展示.pptx
```

`--screenshot-intervention` 可省略；有实际 intervention 记录时，生成器会用快照中的指令和版本生成可编辑的介入过程示意。最终模式要求运行状态为 `completed`、有实测结果、真实分析图、有效论文产物，以及至少一张实际工作台截图。缺少必要证据时会返回非零退出码。实验数据页使用快照中的实测 `analysis` / `experiments` 汇总创建 PowerPoint 原生折线图；其数值在 PowerPoint 中可继续编辑。

`scripts/run_demo.py` 会把快照和下载文件写入 `deliverables/demo/<run-id>/`，其中 `run.json` 是 RunSnapshot。下载的单个文件位于该目录的 `artifacts/` 下，文件名带 artifact ID 前缀，并不保留快照中的相对路径。因此 `--artifact-root` 必须指向后端原始运行目录（默认 `data/runs/<run-id>`），不能把下载目录当作这个参数。生成器会根据 `analysis.figures[].preview` 在快照的有效 `figure` artifact 清单中查找其运行根相对路径（例如 `revisions/r1/analysis/figure-1-classification-performance.png`）；这样写作阶段产生新修订时，仍可使用快照保留的较早分析图产物。快照结构以 `backend/researchpilot/schemas.py` 中的 RunSnapshot 为准。缺少有效匹配产物或文件时，生成器会失败，不会从任意路径猜图。

介入页只展示快照中已记录生效阶段的介入；若同时存在多条，优先展示最近一次从文献或研究计划开始的调整。写作阶段的修订提示仍保留在运行历史中，但不会遮住本次实际的科研计划变更。

将本次真实运行的工作台截图保存为 `deliverables/demo/<run-id>/workbench.png`；如果有介入截图，也保存到同目录并传入 `--screenshot-intervention`。截图必须来自本次运行的真实界面，不应使用设计稿或合成画面代替。

生成后应使用 LibreOffice 或 PowerPoint 渲染成 PDF/图片，检查中文字体、截图裁切、图表和页面溢出。PPT 的文本和图表可在 PowerPoint 中编辑；运行界面截图保持为位图。
