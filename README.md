# AI 产品运营与项目管理作品集

两个独立的本地 Web 项目，分别展示竞品研究中的产品取舍，以及研发交付中的版本核对。均为离职后根据过往项目场景重新实现，业务样例使用虚构数据；网页采集另使用真实公开官方文档。

## 竞品研究工作台

设计师要把同一张画布导出为透明 PNG。GIMP 的手册写明可以选择是否包含透明通道，Krita 的格式说明则确认 PNG 支持透明。研究报告把“界面上能选什么”和“导出后实际保留了什么”分开，后者进入走查计划。

[![竞品研究工作台操作预览，点击播放完整演示](media/competitor-workbench-v2.gif)](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/competitor-workbench-v2.mp4)

[▶ 播放完整实录 · 1 分 34 秒 · 中文讲解](https://cdn.jsdelivr.net/gh/hqian154376/ai-product-ops-portfolio@main/media/competitor-workbench-v2.mp4) · [下载 MP4](https://github.com/hqian154376/ai-product-ops-portfolio/raw/refs/heads/main/media/competitor-workbench-v2.mp4)

视频从圈定 Krita、GIMP 开始，展示研究者如何对比官方原文、安排 **70 分钟**的走查计划，并调用 DeepSeek 生成修订报告。**00:57** 可以看到报告中的判断如何点回原文。该次运行读取 **2 份去重来源、3 条原文，最终引用 3 条依据**。

[启动与操作指南](competitor-insights-demo/) · [工作台架构](competitor-insights-demo/WORKBENCH.md)

## 项目台账：这次发布以后，哪个版本仍然有效？

[项目管理台账与运行说明](project-tracker-demo/) · [项目进度与发布回执操作示例](project-tracker-demo/DEMO.md)

新版“项目交付台账”提供九个工作页面：六个虚构项目下管理需求、任务、依赖、风险问题、多里程碑、变更与发布，自动汇总人员安排和状态报告。Web 支持进展跟进与申请；负责人确认记录从飞书协作表同步。失败发布保留最近成功的正式版本，关联需求可追溯。新增持久化队列、两端冲突提示与规则校验；新版八表已完成真实账号双向读写：6 个项目、11 项需求、18 项任务；20 项后端测试通过。[架构与实现](project-tracker-demo/ARCHITECTURE.md)
