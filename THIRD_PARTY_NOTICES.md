# 第三方组件与来源

ResearchPilot 的自有代码及竞赛材料没有复制 AutoResearchClaw、AI-Scientist-v3 或 Dr. Claw 的代码、界面或图像。其功能只作为产品流程参考，具体说明见 [技术生态与来源说明](docs/competition/attribution.md)。下表列出本项目直接使用的运行依赖和构建依赖；间接依赖以已锁定的 `uv.lock` 和 `frontend/package-lock.json` 为准。上游许可证随安装的发行包分发。

## 实际运行依赖

| 组件 | 用途 | 上游许可证 |
|---|---|---|
| openjiuwen 0.1.19 | Swarmflow 智能体工作流与模型运行时 | Apache-2.0 |
| FastAPI、Starlette、Uvicorn | 本机 HTTP API 服务 | MIT / BSD-3-Clause |
| Pydantic | API 与研究计划数据校验 | MIT |
| HTTPX | 书目服务请求 | BSD-3-Clause |
| python-dotenv | 后端本机环境配置读取 | BSD-3-Clause |
| python-multipart | CSV 上传解析 | Apache-2.0 |
| NumPy、pandas、scikit-learn | CPU 数据处理、分类和实验指标 | BSD-3-Clause |
| Matplotlib | 研究结果绘图 | PSF-based |
| React、React DOM | 中文工作台 | MIT |
| lucide-react | 界面图标 | ISC |
| react-markdown、remark-gfm | 论文 Markdown 预览 | MIT |
| TypeScript、Vite、@vitejs/plugin-react | 前端类型检查与构建 | Apache-2.0 / MIT |
| pytest、pytest-asyncio、ruff | Python 开发检查 | MIT / MIT / MIT |
| python-pptx、Pillow、Playwright | 中文演示文稿生成与交付检查 | MIT / HPND / Apache-2.0 |

版本范围和平台构建工具请以 `pyproject.toml`、`uv.lock`、`frontend/package.json` 和 `frontend/package-lock.json` 的解析结果为准。此表不是所有传递依赖的完整许可证文本；再分发时应保留所安装发行包附带的 LICENSE/NOTICE，并按锁文件生成面向目标平台的正式软件物料清单。

## 竞赛项目参考

- AutoResearchClaw 声明 MIT。ResearchPilot 参考了阶段产物、证据检查与成果打包的设计方向，没有复制或打包它的源代码。
- AI-Scientist-v3 声明 Apache-2.0。ResearchPilot 参考了可评估实验、基线比较和独立复核的流程方向，没有复制或打包它的源代码。
- Dr. Claw 声明 GPL-3.0-only 与 AGPL-3.0-only 的组合许可。ResearchPilot 只参考可见研究计划和人工介入的交互思路，没有复制其代码或资源。
- JiuwenSwarm 以 `workswarm` 名称发布。ResearchPilot 使用的是官方 `openjiuwen==0.1.19` Swarmflow 库，不声称内置或启动独立 JiuwenSwarm/WorkSwarm 桌面程序、IM 连接器或整套渠道服务。

ResearchPilot 使用 `openjiuwen==0.1.19`。该版本发布为 Apache-2.0；发行版再分发时应保留相应 LICENSE 和 NOTICE 文件，并核对确切安装发行包的许可元数据。
