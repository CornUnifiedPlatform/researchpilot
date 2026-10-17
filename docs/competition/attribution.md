# 技术生态与来源说明

## 实际依赖

ResearchPilot 直接使用 `openjiuwen==0.1.19` 中发布的 Swarmflow 运行时执行智能体工作流。JiuwenSwarm 以 `workswarm` 名称发布并使用该版本的 openJiuwen；本项目集成的是底层 Swarmflow 能力，不包含 JiuwenSwarm/WorkSwarm 独立桌面端、IM 连接器或整套产品。

## 设计参考

- [AutoResearchClaw](https://github.com/aiming-lab/AutoResearchClaw)：参考阶段产物、引用/数字核验和成果打包的设计思路。
- [AI-Scientist-v3](https://github.com/SakanaAI/AI-Scientist-v3)：参考基线对照、实验评估与研究结果复核的流程思路。
- [Dr. Claw](https://github.com/OpenLAIR/dr-claw)：参考可查看、可编辑研究计划和人工介入的产品交互思路。

以上为产品与流程层面的参考。ResearchPilot 的前端和运行管线独立实现，没有复制或分发上述仓库的源代码。

## 许可证说明

openJiuwen Swarmflow 发布版本为 Apache-2.0；若发行包包含其代码或二进制，应随包保留相应 LICENSE 与 NOTICE。AutoResearchClaw 声明 MIT，AI-Scientist-v3 声明 Apache-2.0。Dr. Claw 声明包含 GPL-3.0-only 与 AGPL-3.0-only 许可的组合；本项目只参考交互，不复制其代码。以上为仓库自述和本次源码核查结果，分发前仍应以锁定的实际依赖和文件来源复核许可证。

## 成果展示归属

演示文稿中的运行指标、参考文献与截图来自 ResearchPilot 对应的本地运行；其来源不是上述参考项目的样例数据。实验题目、数据集、模型和结果应以 PPT 输入的 RunSnapshot 为准。
