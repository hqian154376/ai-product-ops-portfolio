# AI 产品运营与项目管理作品集

两个独立的本地 Web 项目，分别展示竞品研究中的产品取舍，以及研发交付中的版本核对。均为离职后根据过往项目场景重新实现，业务样例使用虚构数据；网页采集另使用真实公开官方文档。

## 竞品研究：下一轮迭代应该先改什么？

**最新版：竞品研究工作台 V2。** 研究任务 → 三类竞品发现与范围确认 → 多来源采集、原文确认与动态对比 CSV → 预算内的走查推荐 → 人工操作记录 → 带引用的研究报告 → 判断监测与版本复验。六个导航固定保留，研究结果持久化，旧报告保存独立证据快照。

已用 Krita、GIMP 官方文档与真实 DeepSeek 服务跑通采集、提取和报告；界面可查看材料读取计数、模型工具调用和引用原文。[启动与体验](competitor-insights-demo/) · [V2 架构与交互流程](competitor-insights-demo/WORKBENCH.md) · [本轮实测记录](competitor-insights-demo/reports/20261210-workbench-v2.md)

<details>
<summary>此前版本的演示视频与验证记录（界面与 V2 不同）</summary>



**从真实网页开始。** 少量人工设定来源 → 采集 Agent 调用抓取工具 → Trafilatura 提取正文、去重与保存快照 → 人工确认摘录或补充失败来源 → 统一 CSV → 研究 Agent 查证并输出带引用的建议。[采集流程、架构与实习讲法](competitor-insights-demo/COLLECTION.md)。现已跑通 Krita、GIMP 真实文档采集与 DeepSeek 分析，原有虚构 AI 产品案例继续展示版本复验与反馈跟进。

[![采集 Agent 到研究 Agent 的真实操作录屏](media/collection-to-research.gif)](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/collection-to-research.mp4)

[播放采集与研究实录（MP4）](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/collection-to-research.mp4)

[![新版真实运行：反馈雷达、DeepSeek 取证、报告引用与项目台账](media/research-live-preview.gif)](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/research-live-demo.mp4)

[播放新版本机实录（MP4）](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/research-live-demo.mp4) · [本轮完整报告与原文](competitor-insights-demo/reports/20261124-live-review.md)

本次录屏使用真实 DeepSeek 服务：模型完成 **7 次调用、4 类工具、11 份去重材料、13 条已读原文、12 条引用**。可以看到前后版本走查取证、点击引用、报告导出与重开；台账页面同时保留 75% 人工进度和失败发布后的 1.4.0 正式版本。下方分镜用于快速了解反馈登记与复核流程。

[![反馈雷达、复核和 DeepSeek 研究报告的浏览器操作分镜](media/feedback-to-decision.gif)](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/feedback-to-decision.mp4)

[播放反馈与 DeepSeek 研究分镜（MP4）](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/feedback-to-decision.mp4) · [用户流程与架构图](competitor-insights-demo/ARCHITECTURE.md) · [模型实测记录](competitor-insights-demo/MODEL-RUN.md) · [启动项目](competitor-insights-demo/)

先从反馈发现问题，再把问题带入产品研究。样例里，溪屿透明背景导出从上期 3 份来源中的 1 份提及，变为本期 7 份中的 4 份。打开失败和成功的原文，看看渠道构成，登记跟进，再导入虚构 PNG 检查记录并关联复核结论，演示从异常发现到证据验证的完整流程。PNG 的 alpha 检查结果由走查 CSV 提供，当前程序负责导入、关联和追溯。另一条研究线展示墨汀的编辑断点如何随版本变化，以及选区边界是否还值得优先验证。

DeepSeek 在用户提出研究问题后主动查询统计与原文，给出下一步实验。窗口、独立来源数、能力状态、可引用范围和报告快照由本地程序维护。首次体验可直接打开竞品源码包中的 `static/model-replay.html`，在同一页查看真实模型的 5 次调用并点到原文。要比较另一组材料，启动研究台即可在本地复算，也可以接自己的模型重新提问。[七项能力与版本复验分镜（MP4）](https://raw.githubusercontent.com/hqian154376/ai-product-ops-portfolio/main/media/research-workbench.mp4) · [竞品研究操作示例](competitor-insights-demo/DEMO.md)


</details>

## 项目台账：这次发布以后，哪个版本仍然有效？

[项目管理台账与运行说明](project-tracker-demo/) · [项目进度与发布回执操作示例](project-tracker-demo/DEMO.md)

新版“项目交付台账”提供九个工作页面：六个虚构项目下管理需求、任务、依赖、风险问题、多里程碑、变更与发布，自动汇总人员安排和状态报告。Web 支持进展跟进与申请；负责人确认记录从飞书协作表同步。失败发布保留最近成功的正式版本，关联需求可追溯。新增持久化队列、两端冲突提示与规则校验；新版八表已完成真实账号双向读写：6 个项目、11 项需求、18 项任务；20 项后端测试通过。[架构与实现](project-tracker-demo/ARCHITECTURE.md)

[此前旧版界面的双项目演示实录（MP4）](media/portfolio-demo.mp4) 展示原始走查页面上的 DeepSeek 工具调用，以及台账的发布与飞书同步。两个项目首次安装依赖后均可离线演示。
