# 授信尽调按专业拆分内部子图

2026-12-22 · 已接受

## 背景

一份材料能同时包含母公司和合并三表。按整个文件确定单一口径会丢失证据，按相对期间保存人工值会在补充新年度后错位。其他专业也需要复用同一案件的授权、运行和报告。

## 决定

[主流程](../../backend/app/agents/due_diligence/graph/credit_workflow.py)保留逐文件任务调度和完成进度，按分类调用[财务子图](../../backend/app/agents/due_diligence/subagents/finance/graph/graph.py)。LangGraph 1.2.12 的 `StateGraph.add_conditional_edges` 区分单件提取和归集分析，`compile(checkpointer=False)` 禁用子图持久化。主图写入完成标志后由案件事务发布。独立平台注册会引入第二套会话与材料授权，因此沿用尽调运行资源。

案件的 `modules.finance` 按口径保存分析。采用值按实际期间和科目定位。调查人只选一套填入原 Word 模板。界面查看口径独立于报告采用口径。读取、保存及报告使用相同计算函数，模型仅在运行中提取候选及依据已核实指标生成解读。

## 后果与验证

数据库沿用 v8，非空旧结果在转换前拒绝加载，详见[存量边界](../database.md)。新增专业时登记主类、约定私有输出和复核入口，避免复用三表专有结构。按[质量门禁](quality-gates.md#授信尽调验收)核对来源隔离、证据、手填、AI 失效及同修订 Word。
