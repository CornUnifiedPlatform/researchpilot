# 使用指南

## 环境配置

ResearchPilot 面向本机 Linux 环境。推荐 Python 3.12、uv 和 Node.js 20 或更新版本。项目根目录的 `.env.example` 说明配置项名称；复制为 `.env` 后，在本机编辑，不要提交真实密钥。

```dotenv
OPENAI_API=https://your-provider.example/v1
API_KEY=your-secret
RESEARCHPILOT_MODEL=gpt-6-astra
RESEARCHPILOT_DATA_DIR=./data
```

`OPENAI_API` 接收 OpenAI 兼容服务的 API 基地址，`API_KEY` 由后端私下读取。优先模型是 `gpt-6-astra`；如果它因提供方明确的模型不可用或请求失败，系统可以尝试配置的已验证回退模型 `gpt-5.6-sol`，并在运行记录中标记实际使用的模型。系统不会把密钥放入公开配置 API、浏览器或成果包。不要在 Topic 或介入指令中粘贴密钥。

## 启动应用

从项目根目录安装 Python 依赖并启动后端：

```bash
uv sync --python /usr/bin/python3 --extra dev
uv run researchpilot serve
```

在另一个终端启动工作台：

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

使用 Vite 输出的本地地址访问界面。API 默认地址为 `http://127.0.0.1:8000`；健康状态可通过 `/api/health` 查看。默认数据目录是项目根目录下的 `data/`，可用 `RESEARCHPILOT_DATA_DIR` 指向其他本机路径。

如果本机的 8000 端口已被占用，可改用 8765，并同步设置前端代理：

```bash
uv run researchpilot serve --port 8765
RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765 npm --prefix frontend run dev
```

连接这个后端运行演示脚本时，添加 `--base-url http://127.0.0.1:8765`。

## 创建和跟进研究

输入可检验的 Topic，并选择 wine 或 digits 数据集，也可以上传满足行数、列数、数值特征和类别数量约束的 CSV。描述明确的数据对象、比较因素和可测量结果，能让研究计划更可执行。

系统按阶段产出研究问题、文献、计划、实验、分析、论文、核查和打包结果。每个阶段都能查看状态和已生成的产物。元数据检索无结果、模型调用失败、预算耗尽、PDF 编译失败和 CPU 实验失败都会保留为对应的错误状态或说明；这些情况不会显示成已完成研究。

在人工检查点，提交更改后的假设、比较方法、预算或写作要求。服务记录指令、研究修订号和生效阶段；受影响的后续实验或文本会重新计算或标为过期。暂停、继续、取消和修改研究计划是不同操作，重连后可以从后端保存的快照恢复当前状态。

## 运行本机 CPU 演示

启动后端后，在项目根目录执行：

```bash
uv run python scripts/run_demo.py --model gpt-6-astra --cpu-only
```

脚本通过 HTTP API 创建实际运行，默认预算为 24 次模型调用、80,000 tokens 和 1,200 秒 CPU 时间，整体演示截止时间为 30 分钟。可用 `--topic` 提供研究问题、`--base-url` 指定本地 API 地址、`--output` 指定成果目录、`--deadline-seconds` 调整总时限。

需要演示中途介入时：

```bash
uv run python scripts/run_demo.py \
  --intervene "增加随机森林对照，并把讨论限定为描述性结论。"
```

运行保持自动模式。计划阶段完成后，脚本会保存修改前快照，通过独立的修订接口提交指令，并从计划阶段重跑后续工作；不会把检查点回复伪装成版本化修改。若计划未完成、修订没有生效或运行失败，脚本会报错并保存诊断。

如果研究已从工作台或 API 创建，可指定已有运行 ID 监控并下载结果，不会创建新的运行：

```bash
uv run python scripts/run_demo.py --base-url http://127.0.0.1:8765 --run-id <run-id>
```

运行中的任务会继续被轮询；完成后脚本下载当前有效产物和成果 ZIP。已有的 `diagnostics.json` 会移入 `diagnostics-history/` 留存，再保存新的失败诊断；已失败的任务仍以非零状态退出。`--run-id` 与 `--intervene` 不能一起使用，计划修改需通过工作台或单独的新建演示运行完成。

## 产物与验证

默认路径为 `deliverables/demo/<run-id>/`：

- `run.json` 是最后一次完整 RunSnapshot，包含状态、实际模型、文献、实验数据和事件。
- `artifact_manifest.json` 和 `artifacts/` 保存可下载产物及其 SHA-256 校验信息。
- `bundle.zip` 是服务端生成的研究成果包。
- 发生失败时，`diagnostics.json` 保存脱敏诊断和最近快照。
- 再次监控已有运行时，较早的失败诊断保存在 `diagnostics-history/`，不会被静默覆盖。

完成后执行：

```bash
uv run python scripts/verify_deliverables.py deliverables/demo/<run-id>
```

核验器检查有效阶段与状态、来源元数据、引文和 BibTeX、实验 JSON 与 CSV、论文测量值、文件校验和、ZIP 完整性与敏感信息。PDF 是可选编译产物：缺失时会提示检查编译记录；存在时必须通过 PDF 结构检查。

## 适用范围

首版针对本地 CPU 可完成的小型表格分类研究。只支持固定实验工具中的 logistic regression、random forest、median/KNN 填补和有限随机种子，不支持任意生成代码、GPU 训练、物理实验或任意领域的自主研究。公开书目元数据验证只确认书目身份；没有读到全文时，系统不得把摘要或标题表述成全文证据。所有研究结论都应对照原始结果和实验限制解读。
