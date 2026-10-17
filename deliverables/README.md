# ResearchPilot 交付索引与来源记录

- [中文参赛 PPTX](competition/ResearchPilot_参赛展示.pptx) · [PPT 的 PDF 预览](competition/ResearchPilot_参赛展示.pdf)
- [示例论文 PDF](paper/ResearchPilot_示例论文.pdf)
- [完整实验成果包](demo/805a18a8cfcd464f9d4c2b51c1f64e96/bundle.zip)
- [项目源码 ZIP](competition/ResearchPilot_源码.zip) · [启动说明](../README.md)

源码包不含密钥、依赖安装目录或历史运行数据。下载产物副本和中间稿留在本机；最终 ZIP 与清单是可以移交的完整实验记录。

## 最终研究运行

本次演示来自现有运行 `805a18a8cfcd464f9d4c2b51c1f64e96` 的 revision 5。八个工作流阶段均完成，实际调用模型为 `gpt-6-astra`。该运行累计使用 16 次模型调用、295,776 tokens 和 15 秒 CPU 实验时间，包含此前失败与恢复修订的用量，不代表一次全新运行的成本。最终论文基于 Wine 数据集上的 72 次实测、24 组条件汇总；运行使用了 KNN 与 median 两种插补、两种分类器、两档训练比例、三档模拟缺失率和三个随机种子。

最终结果由已有运行 API 导出，未创建新的运行。revision 2 引入 KNN 并执行实验；revision 3–5 是基于保存证据的写作恢复。r4 中间稿及 bundle 单独保存在 `archive/805a18a8cfcd464f9d4c2b51c1f64e96-r4-interim/`，不是最终论文。

| 交付物 | 路径 | SHA-256 |
| --- | --- | --- |
| 最终成果 ZIP | [bundle.zip](demo/805a18a8cfcd464f9d4c2b51c1f64e96/bundle.zip) | `bc465f35915a02ce7374aab280437ed5c168731de12eb70f0c3e299344ee2137` |
| RunSnapshot | [run.json](demo/805a18a8cfcd464f9d4c2b51c1f64e96/run.json) | `b3156c9bcb7b1d58247f69fb5395790422d4caac3242d467c273a6d9fa14c70e` |
| 下载产物清单 | [artifact_manifest.json](demo/805a18a8cfcd464f9d4c2b51c1f64e96/artifact_manifest.json) | `55de011c69f2ee078d48853e6fa2c55ba67588946be36c3ca9ee1e8ccc7e82b9` |
| 阅读版论文 PDF（7 页） | [ResearchPilot_示例论文.pdf](paper/ResearchPilot_示例论文.pdf) | `fd2de6f14ded1fd4644cf9a157a4b18236b38fee6c7ce1958469a67325ada6b0` |
| 论文 Markdown | [ResearchPilot_示例论文.md](paper/ResearchPilot_示例论文.md) | `d8ab5eb02fad8b267a5784b632623ff306586ad653cc1e18c87212e90c6099f7` |
| 论文 LaTeX | [ResearchPilot_示例论文.tex](paper/ResearchPilot_示例论文.tex) | `cc5553f74f2b8b1e5f3e1d53d72249a3b8c36c0419e5dbbdf3012a8637848122` |
| 参考文献 | [references.bib](paper/references.bib) | `99058e61de2074b3c558cd94fec651caeea25a04c376ccd2dabc96f33f520e18` |

论文副本及相对引用图表位于 `paper/`；复现实验代码、锁定依赖、计划、逐条件结果、汇总表、证据映射、参考文献和最终分析图均在成果 ZIP 内。原始 bundle 中保存的实验 JSON SHA-256 为 `578086628f71da2a8eee03830e1ff9c27994e58900d53857d72ecf91e4e18e53`。

## 验证证据

- [最终质量检查](validation/quality-review.md)：58 项测试、Ruff、前端类型检查与生产构建通过；PPT 与论文已实际渲染检查。

- 严格产物核验：`.venv/bin/python scripts/verify_deliverables.py deliverables/demo/805a18a8cfcd464f9d4c2b51c1f64e96`。通过；46 个有效 API 产物、47 个 ZIP 成员、72 条测量、6 条已解析文献来源，PDF 结构有效。校验器验证 ZIP CRC、成员路径、API 和 bundle 哈希、CSV 与 JSON 指标、论文实测准确率、引用/BibTeX 对应关系和凭据特征。
- bundle 独立复现记录：[reproduction-validation.md](validation/reproduction-validation.md)。使用实际下载并解压的 ZIP，在全新 CPython 3.12.3 venv 中仅按包内 `requirements-reproduce.txt` 离线安装 12 个依赖后运行 `reproduce.py`。72 条原始结果和 24 组汇总的确定性字段完全一致；比较排除了环境相关耗时和输出路径。复现结果 SHA-256 为 `357403a1a9e322abecca79054e49d99eca0ea312298a0bf01aa648507f53c2f2`。
- 本次工作台截图位于 `demo/805a18a8cfcd464f9d4c2b51c1f64e96/`，包含桌面、移动端、研究过程、结果、论文与产物视图；浏览器证据与论文缩略图索引位于 `validation/final-browser.json` 和 `validation/paper-contact-sheet.png`。
- 最终演示文稿与源码包：`competition/ResearchPilot_参赛展示.pptx`、`competition/ResearchPilot_参赛展示.pdf`、`competition/ResearchPilot_源码.zip`。项目介绍、演示脚本和生态归属说明位于 `../docs/competition/`。

## 项目与运行文档

- [项目启动与演示指南](../docs/usage.md)
- [系统架构](../docs/architecture.md)
- [竞赛项目介绍](../docs/competition/project_brief.md)
- [三分钟演示稿](../docs/competition/demo_script.md)
- [技术生态与许可证说明](../docs/competition/attribution.md)

论文与实验结果属于本地 CPU 演示研究，不构成通用结论或发表承诺。Wine 数据集规模较小，使用三个固定随机种子与重复使用的留出集；结果按描述性比较解释，不作显著性或总体推断。
