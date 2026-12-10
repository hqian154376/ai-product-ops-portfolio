# AI 产品运营与项目管理作品集

这两个 Web 作品分别演示如何用竞品证据判断产品优先级，以及如何在多项目交付中跟进需求、确认工期和核对发布版本。两者均为离职后基于实习场景的复刻，业务样例使用虚构数据。竞品研究也使用真实的官方公开文档。

## 竞品研究工作台

设计师要把同一张画布导出为透明 PNG。GIMP 的手册写明可以选择是否包含透明通道，Krita 的格式说明则确认 PNG 支持透明。研究报告把“界面上能选什么”和“导出后实际保留了什么”分开，后者进入走查计划。

[![竞品研究工作台操作预览，点击播放完整演示](media/competitor-workbench-v2.gif)](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/competitor-workbench-v2.mp4)

[▶ 播放完整实录 · 1 分 34 秒 · 中文讲解](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/competitor-workbench-v2.mp4) · [下载 MP4](https://github.com/hqian154376/ai-product-ops-portfolio/raw/refs/heads/main/media/competitor-workbench-v2.mp4)

视频从圈定 Krita、GIMP 开始，展示研究者如何对比官方原文、安排 **70 分钟**的走查计划，并调用 DeepSeek 生成修订报告。**00:57** 可以看到报告中的判断如何点回原文。该次运行读取 **2 份去重来源、3 条原文，最终引用 3 条依据**。

[启动与操作指南](competitor-insights-demo/) · [工作台架构](competitor-insights-demo/WORKBENCH.md)

## 项目交付台账

节假日预约为什么卡住了？昨晚发布失败，用户现在用的是哪个版本？项目运营从同一个看板进入需求、任务和发布回执，可以把答案追到具体负责人和记录。

[![项目交付台账实录预览，点击观看完整演示](media/project-tracker-preview.gif)](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/project-tracker-demo.mp4)

[▶ 播放完整实录 · 1 分 32 秒 · 中文讲解](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/project-tracker-demo.mp4) · [下载 MP4](https://github.com/hqian154376/ai-product-ops-portfolio/raw/refs/heads/main/media/project-tracker-demo.mp4)

**00:16** 看运营把最后一项联调任务勾为完成，提交业务验收。**00:36** 看飞书确认的变更如何体现在交付日期上。**00:56** 看发布接口先后回传成功和失败，最近尝试为 **1.4.1**，当前正式版本仍为 **1.4.0**。

复刻使用 **6 个虚构项目、11 项需求、18 项任务**。运营在 Web 跟进，负责人在飞书协作，发布流水线通过 API 回写环境、版本、结果和关联需求。[启动与体验](project-tracker-demo/) · [跟着视频操作](project-tracker-demo/DEMO.md) · [架构与数据流](project-tracker-demo/ARCHITECTURE.md)
