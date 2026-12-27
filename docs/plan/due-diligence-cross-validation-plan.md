# 授信尽调助手 · 交叉校验子智能体建设计划

> **实施进度**　2026-12-26 已接入本地工作区。下文保留原计划与 Penpot 交互说明。实际目录、查询和动作以 [后端说明](../../backend/README.md) 及 [项目结构](../ai-coding/project-structure.md) 为准。

已完成基础图、交叉校验图和两页签联调。共用复核组件放在 `review/`，共用后端复核服务为 `due_diligence_review.py`。合成用例集中在 `test_basic_diligence.py`、`test_cross_validation.py`、`test_due_diligence_api.py`、`test_due_diligence_full_workflow.py` 和 `DiligenceReview.test.mjs`。“更新 AI 分析”共用一次问题排序请求，AI 仅选择已有核实建议。真实扫描件、在线模型、逐条业务验收与历史数据盘点仍待验证。

**调查人的问题**　报表收入、纳税申报、开票及银行回款对不上，哪些金额可以直接比较，差异需要补什么依据，最后哪些说明能进入报告？交叉校验提供同一事项的对照表、来源、计算和调查意见。每个专业模块继续负责自身明细。

## 1. 案件流程和责任边界

```mermaid
flowchart TD
 B[基础尽调 · 主体与申请] --> I[收集可用事实和证据]
 F[财务 · 选定报表口径] --> I
 T[税务 · 有效申报及更正] --> I
 W[流水 · 已核实经营收付] --> I
 O[经营 · 合同与去重发票] --> I
 C[征信 · 有效授权下的核验结果] --> I
 I --> P{主体与期间等口径是否对齐}
 P -->|可比| R[按规则计算差额或趋势]
 P -->|缺件或不可比| N[并列展示并列出原因]
 R --> Q[形成校验事项及调查建议]
 N --> Q
 Q --> D{调查人复核}
 D -->|补件或纠正来源| I
 D -->|确认采用| A[写入对应草稿章节]
 A --> X[同修订 Word]
```

主图在六个专业模块完成可用结果归集后调用 `cross_validation`。先计算已核实台账、指标和征信可见范围，再建立对照清单，最后生成可采用的章节。无材料主类分派，不重新解析原件。专业子图只读最小必要结构化事实、来源引用和授权状态。批量识别及“更新 AI 分析”可生成建议，案件读取、保存和下载使用同一确定性复算入口，不调用模型。

| 当前出处 | 调整后职责 |
| --- | --- |
| 主流程 analysis、business_checks | 将重复的收入、成本及票款对照归并成唯一校验项。经营面板跳转到同一事项 |
| 财务与税务 | 分别负责表内勾稽、申报更正与年度口径。已有可比性检查作为输入 |
| 流水与经营 | 保持账户授权、互转消除、退款、逐票去重、红冲及合同分配。交叉层仅引用已核实部分 |
| 征信 | 保留借款余额还原及授权复核。交叉层引用其结果，撤权立即排除 |
| 基础尽调 | 处理基础材料内部冲突。已核实企业、人员和申请字段参与跨模块对照 |
| 案件综合分析 | 保留单一专业风险和原件核对。已有水电用量等辅助提示继续按原证据显示，不重复计入本期 30 项 |

## 2. 规则目录

规则编号在案件内可按主体、期间、对手方或合同重复产生明细。概览分别标明规则数和事项数，筛选统计以去重后的事项为准。清单中的“提示”只生成调查线索。

| 编号 | 核对对象 | 执行规则与人工核实点 |
| --- | --- | --- |
| A01 | 企业名称 | 核对执照、报表、申报、征信、流水户名。历史更名无证明时不自动合并 |
| A02 | 统一社会信用代码 | 比对执照、税表及获准征信的完整代码。冲突来源隔离 |
| A03 | 法定代表人 | 对比同一有效期的执照、章程、申请书，提示变更日期 |
| A04 | 实控人与关联人 | 依据已核实角色、证件和有权使用的征信主体核对，不按同名或尾号合并 |
| A05 | 结算账户归属 | 对照企业、已核实个人账户及账户授权。未核实收付不纳入合计 |
| B01 | 营业收入与申报销售额 | 财务收入减同期有效申报销售额，先核实范围、确认时点及未开票收入 |
| B02 | 营业收入与销项发票 | 财务收入减销项不含税净额，提示红冲及跨期确认 |
| B03 | 申报销售额与销项发票 | 按申报所属期选取发票，排除已被更正的版本，核实票据覆盖 |
| B04 | 营业收入与经营回款 | 核对账期、税额和账户覆盖。权责发生与收付时点不同时仅并列 |
| B05 | 销项与经营回款 | 从已分配票款核实收款进度，区分预收款、退款、个人代收 |
| B06 | 收入、应收及回款趋势 | 对比各自同比，提示增收而回款下降或应收增速较高 |
| C01 | 营业成本与进项发票 | 对照进项不含税净额，核对资本性采购、存货和尚未结转部分 |
| C02 | 营业成本与经营支出 | 核实账期、预付款及费用范围，口径不同不强减 |
| C03 | 采购合同、发票及付款 | 引用经营模块分配结果，检查未分配、超额与撤销，不以付款推定验收 |
| C04 | 采购与存货 | 同期列示期初、采购、成本、期末存货，缺少其他出入库依据时只提示 |
| D01 | 报表与征信借款余额 | 引用征信模块还原到财报日的余额与差额，范围不齐沿用停止原因 |
| D02 | 放款与入账 | 核对机构、账户、金额及时间。多笔候选由调查人选择 |
| D03 | 还款与支出 | 复用已核实本息拆分，排除内部互转和重复抵扣 |
| D04 | 利息支出 | 对照已核实利息支付、计提期及费用。未拆分本息禁止直接比较 |
| D05 | 担保披露 | 分开对外担保与本次申请担保，仅对同一义务、角色和期限核实 |
| E01 | 登记与实际经营 | 对照营业范围与合同、发票商品描述，语义差异转人工 |
| E02 | 主要客户与回款方 | 检查销售对手和已核实付款人，提示代付或名称差异 |
| E03 | 主要供应商与收款方 | 检查采购对手和实际收款人，提示第三方收款 |
| E04 | 关联方往来 | 已核实股东、实控人与交易对手匹配，重名只列候选 |
| E05 | 合同、票据及资金 | 汇总已确认关联及未覆盖环节，采购异常引用 C03，不重复建单 |
| F01 | 申请与建档金额 | 建档万元换算为元后与客户申请金额比较，排除审批额度 |
| F02 | 用途与经营 | 申请用途对应产品、采购合同及经营活动，缺合同提示补件 |
| F03 | 申请与经营规模 | 列示申请额、期间收入和已核实经营收支，不推算批准额度 |
| F04 | 还款来源 | 对照申报还款来源、经营回款及经营现金流量净额，提示覆盖期限 |
| F05 | 新增需求与融资负担 | 展示现有融资、到期偿付与新增需求，区分存量余额和本次增量 |

## 3. 计算口径与示例

1. 按申请企业及已批准的关联范围隔离证据。未经授权、已撤权、主体冲突、部分读取及明确排除的来源不得参与金额计算。税务按有效申报所属期，发票按开票日期，流水按交易日期，财报按报表期间，余额按同一时点还原。
2. 先对齐合并或单体、完整期间、账户覆盖、币种、含税口径及业务定义。金额用 Python Decimal 转为元，保留原始单位。仅在可靠税额依据下换算。部分覆盖不年化，缺月和未知值不补零。
3. 同口径差额为左值减右值。需要差异比例时以右侧对照值为基准，(左值 − 右值) ÷ 右值 × 100%。同比使用同一指标上年同期为分母。基期缺失、为零或非正时不显示比例。原始精度参与计算，金额和百分比最终展示两位小数。不设置未经确认的统一风险阈值。
4. 先判断资料是否充足，再判断是否可比。可比数值按精确结果或专业模块已有的明确容差标为一致或存在差异。趋势、主体候选及业务语义提示标为待核实。不可比项并列来源、缺口和补件建议，不生成误导性的差额。
5. 模型只接收可引用事项、脱敏标签和已算指标，输出可能原因、影响、调查问题与建议。校验引用归属和数字，禁止模型另算金额、编造事实、输出审批结论或新增风险评级。模型失败时保留规则结果。

**示例企业 · 澄禾精工有限公司。** 以下金额均为模拟数据，单位万元。B01 假定已核实同一主体、全年、相同收入范围及不含税口径。

| 有效来源 | 2024 年 | 2025 年 | 调查含义 |
| --- | ---: | ---: | --- |
| 营业收入 | 800 | 1,000 | 同比增长 25% |
| 申报销售额 | 790 | 980 | B01 差额 20 万元，按申报额计算约 2.04% |
| 销项净开票额 | 780 | 960 | B02 若已统一口径，差额 40 万元 |
| 经营回款 | 750 | 720 | 同比下降 4%，不可直接等同营业收入 |
| 期末应收账款 | 100 | 350 | 同比增长 250%，需核实账龄和期后收款 |

核对建议为补充收入确认明细、有效申报表、主要客户账龄和期后回款依据。差异本身不能证明收入虚增。即使调查人说明了差异，20 万元的计算记录仍然保留。

## 4. 复核工作台与 Penpot

[在 Penpot 打开交叉校验交互原型](https://design.penpot.app/?screen=workspace&team-id=3db45ae8-1dfd-81ce-8009-05f4b882156e&project-id=3db45ae8-1dfd-81ce-8009-05f4b8828ebe&file-id=f432ccc7-88a4-805f-8009-22a2bfb4a8a7&page-id=fd3502f6-13d3-8076-8009-27aae425bfbc) · 11 张可编辑画板。进入预览模式从 01 开始。原型以画板跳转模拟表单和保存，使用同一虚构案件。

从 **01 校验总览** 打开 03 四方对照或 04 差异详情。查看 05 原文后返回，可走 06 → 09 确认流程，或走 07 → 11 补件流程。空白意见走 10 返回 06。

**复核失效演示。** 从 09 点击“模拟申报更正”，或在 Penpot 中选择“交叉校验 · 申报更正后重新核实”直接打开 08。模拟申报额从 980 万元更正为 990 万元，差额由 20 万元降至 10 万元，比例变为 1.01%。应从报告移除旧意见，保留新差额待复核。点击“返回原始案例”重新开始演示。

画板展示 B01 的完整交互和六类代表事项。跨专业跳转、自由输入、动态筛选以及真实数据重算属于后续开发验收范围。

![入口预览](prototypes/cross-validation/01-overview.png)

| 本地预览 | 评审重点 |
| --- | --- |
| [01 校验总览](prototypes/cross-validation/01-overview.png) | 总数、覆盖范围及优先核实项 |
| [02 六类事项](prototypes/cross-validation/02-items.png) | 每个维度展示一个代表事项 |
| [03 收入四方校验](prototypes/cross-validation/03-revenue.png) | 年度对照及回款口径 |
| [04 差异详情](prototypes/cross-validation/04-difference.png) | 差额公式、证据和操作 |
| [05 原文对照](prototypes/cross-validation/05-evidence.png) | 原文与数据来源对照 |
| [06 确认意见](prototypes/cross-validation/06-confirm.png) | 采用依据和取消路径 |
| [07 要求补件](prototypes/cross-validation/07-supplement.png) | 需要补充的材料及说明 |
| [08 依据失效](prototypes/cross-validation/08-stale.png) | 数据变化后的重新核实 |
| [09 核实成功](prototypes/cross-validation/09-confirmed.png) | 已核实后仍保留差额 |
| [10 空白校验](prototypes/cross-validation/10-error.png) | 模拟空白提交及补填 |
| [11 待补件](prototypes/cross-validation/11-pending.png) | 补件记录与返回 |

从“草稿复核 → 交叉校验”进入概览，按六个维度、期间、结果、复核状态筛选。展开一项可见各来源、公式、口径、原件页码和建议。跳到专业模块核实来源后返回原筛选。复核弹层使用项目组件，取消不提交，空意见就地报错，失败保留输入，成功后刷新当前修订。

| 属性 | 允许的状态及处理 |
| --- | --- |
| 计算结果 | 一致、存在差异、待核实、不可比、资料不足。只有重算能改变 |
| 复核状态 | 未复核、已核实、待补件、不适用、已失效。调查意见与来源结果分开 |
| 确认采用 | 对当前有依据事项保存调查意见，进入对应章节。不可比或缺件只能说明局限，不能确认数值一致 |
| 要求补件 | 记录需要的材料和原因，工作台显示清单。不会自动向客户发送信息 |
| 不适用或重开 | 必须填写不适用理由，重开后撤出旧的自动投影，保留历史记录 |

**版本与隐私。** 事项稳定标识由规则、主体、期间和相关对象组成。依据版本绑定实际采用的来源、值、口径、授权和规则版本。补件、重新识别、改类、人工修改、换报表口径时逐项比对，只有受影响的确认及 AI 文字失效。撤销征信授权或移出授权书时立即剔除关联数据、自动意见、引用和可见详情，不在汇总中复制受限原文。降级为资料不足时不可从旧缓存恢复数据。

## 5. 输出和报告写入

`modules.cross_validation` 仅含 status、overview、categories、findings、missing、warnings、evaluation、review_summary、version。明细包含规则编号、对象、期间、来源原值和标准值、公式、可比性说明、差额、状态、依据版本、来源 ID、调查意见及操作状态。`due_diligence_cases.result.validation_decisions` 按主体保存决定。逐笔数据留在原有材料及明细存储。

| kind 或 op | 约束 |
| --- | --- |
| validation_items | 按类别、期间、校验结果、复核状态分页，代替经营 cross_checks 查询 |
| validation_evidence | 按事项及权限获取原件引用，受限数据回到专业模块查看 |
| validation.confirm | 提交有效依据版本、意见及采用决定 |
| validation.request_material | 记录补件清单和原因 |
| validation.not_applicable | 保存不适用原因 |
| validation.reopen | 重开当前事项并移除其报告自动结论 |

**写入顺序。** 先生成各专业字段与基础指标，再合并当前有效且已确认的交叉意见，最后执行人工覆盖。删除主流程旧的重复差异摘要入口，防止未确认差额经旧 AI 段落进入 Word。授权、来源变化或重开后同步重建草稿和下载内容。保留原专业模块自身的披露要求。

| [模板](due-diligence-report-template.md)位置 | 内容 |
| --- | --- |
| 第一至三章 | 由基础尽调提供主体、申请及人员事实。跨专业不重复填写 |
| 第四章 · 对销售收入真实性的调查和判断 | B 组和 E 组已核实收入、客户及回款说明 |
| 第五章 · 财务经营状况整体评价 | C 组成本及 D 组借款余额核对 |
| 第六章 · 需求合理性分析、第一还款来源评价 | F 组申请依据、资金需求、经营现金流及还款来源 |
| 第七章 · 风险分析 | 仅汇总已确认风险及调查意见，按事项去重 |
| 第八、九章 | 保留人工授信结论和现场照片 |

### 5.1 接口、持久化与发布约束

统一路径前缀 `/api/v1/due-diligence/cases`。案件详情 `GET /{id}` 返回模块摘要。`POST /{id}/runs` 沿用 recognize、retry、analyze。`POST /{id}/review-items` 按 kind、revision、page、size 查询当前案明细，默认每页 25，最多 100。`PATCH /{id}/draft` 独立提交一次专业操作，`review_actions` 长度为 1，携带对象 ID 与当前依据版本，不与普通编辑混交。`POST /{id}/reports` 按已保存修订生成一份 DOCX。

- 案件服务校验归属、修订及证据版本。变更冲突返回 409 DUE_DILIGENCE_STALE，刷新后逐项核对。无效证据或缺必要意见返回 422 INVALID_CONVERSATION_INPUT。前端保留未提交输入，不静默覆盖。
- 沿用 PostgreSQL v8、案件结果格式 2。原件、文本及字段证据留在现有材料存储，决定按申请主体隔离，保存操作人、修订、理由及依据版本。重建明细时只读本案当前可用证据，不重复落库原文。缺件允许下载，已失效的自动结论不得投影。人工覆盖优先，空字符串表示清空，null 表示恢复自动值。
- 复用锁定的 LangGraph 1.2.12 StateGraph、add_conditional_edges、compile、ainvoke，Pydantic 2.13.5 和 Vue 3.5.43。沿用主图上下文、工作台及并发限制，读取、保存、下载均不触发模型请求。无新增依赖或建表计划。
- 上线前只读盘点历史证据和已存决定。需要转换时另行提交备份、迁移、演练与恢复方案，获准后执行。同步更新全部调用方，禁止旧接口别名、双写或自动推断历史授权。按[数据库说明](../database.md)、[风险管理](../ai-coding/risk-management.md)和[质量门禁](../ai-coding/quality-gates.md)执行。

## 6. 开发文件清单

`+` 新增，`~` 修改。新 Python 包均含 `__init__.py`。以下变更与基础尽调共用的入口在同一主流程整合。

```text
backend/app/agents/due_diligence/
  + subagents/cross_validation/
      schemas.py                      规则、结果与复核结构
      prompts.py                      解释、补件和禁止事项
      graph/{graph,state}.py          汇总子图和运行状态
      calculations/inputs.py          选择六模块可采用数据
      calculations/comparability.py   主体、期间、口径以及金额单位
      calculations/subject.py         A01–A05
      calculations/revenue.py         B01–B06
      calculations/cost.py            C01–C04
      calculations/debt.py            D01–D05
      calculations/operation.py       E01–E05
      calculations/financing.py       F01–F05
      nodes/analysis.py               执行规则、去重、聚合与确定性复算
      nodes/review.py                 依据版本核验、失效与撤销
      nodes/narrative.py              生成和校验调查建议
  ~ graph/credit_workflow.py          汇总阶段调用、模型配额与运行进度
  ~ credit.py / subagents/contracts.py 复算、主体及专业结果接口
  ~ nodes/analysis.py                 先形成指标，再消费统一校验结论
  ~ nodes/narrative.py                排除未确认、过时及无权引用的事项
  ~ calculations/business_checks.py   保留来源对齐函数，移出重复规则
  ~ calculations/reconciliation.py    区分内部指标及跨来源核验
  ~ subagents/business/nodes/analysis.py    合同及票款分配摘要
  ~ subagents/credit_report/nodes/analysis.py 仅返回获准的余额对照
backend/app/
  + services/client/due_diligence_cross.py     分页、筛选及复核
  ~ services/client/due_diligence_business.py  移除旧跨专业明细分支
  ~ services/client/due_diligence_service.py   复核分发及同修订模板投影
  ~ api/client/due_diligence.py / schemas/due_diligence.py  查询和动作
  ~ infrastructure/due_diligence_store.py      决定持久化、排除临时敏感内容
frontend/src/client/features/due-diligence/
  + cross-validation/
      CrossValidationPanel.vue / CrossValidationNotice.vue  入口与提醒
      ValidationOverview.vue / ValidationFilters.vue         统计和筛选
      ValidationList.vue / ValidationDetail.vue              列表和计算过程
      ComparisonTable.vue / ValidationEvidence.vue           对照表及证据
      ValidationReviewDialog.vue                             意见与补件
      useValidation.ts / types.ts                            查询取消、状态与类型
  ~ CaseReview.vue / ReviewTabs.vue / DueDiligenceWorkbench.vue  页签与跳转
  ~ CaseReportPreview.vue / workbench.css                    下载提醒和布局
  ~ api.ts / types.ts / useCases.ts                          复核及冲突恢复
  ~ business/BusinessPanel.vue / business/types.ts            移除旧查询并跳转
  ~ credit-report/CreditPanel.vue                            跳转关联项，保留授权核验
```

不增设交叉校验上传入口，保持原有文件读取、会话、Word 渲染、数据库表及五个专业模块的内部核算。前后端 README、数据库、错误码、报告模板及架构与质量文档同步更新。发布不保留 cross_checks 旧查询分支或重复统计字段。

## 7. 分批实施与验收

- [ ] 1　核实基础档案及六模块输入，评审 Penpot 页面和查询契约。
- [ ] 2　归并原有规则并验证可比性，先做 A、B，再做 C、D、E、F。每条覆盖正常、差异、不可比和缺件。
- [x] 3　联调列表、筛选、证据跳转、人工复核、失效和撤权。
- [x] 4　接入 AI 建议及报告投影，检查未确认内容不会经其他路径写入。
- [x] 5a　独立测试库合成全案回归，包含撤销授权与同章节其他意见保留。
- [ ] 5b　以获准脱敏样本复核真实扫描件和模型表现。

| 用例 | 输入或操作 | 验收结果 |
| --- | --- | --- |
| T06 | 1,000 万元收入与 980 万元同口径申报 | 差额 20 万元，2.04%，确认前不自动写入 |
| T07 | 全年财报与半年流水 | 标出缺月，不补零、不年化 |
| T08 | 合并报表与单体申报 | 不可比，提示切换口径 |
| T09 | 重复发票、冲红、退款、个人代收 | 沿用专业净额，拆分前后总额守恒 |
| T10 | 撤销征信授权 | D 组关联事项不再显示受限值，重新下载不含旧意见 |
| T11 | 确认 B01 后更正申报 | 原确认失效，未受影响事项保留，须按新版本重核 |
| T12–T14 | 模型失败、缺件、旧请求 | 确定性明细保留，允许下载有效内容，旧请求拒绝 |
| T15 | 七模块合成案件 | 同一事项在跨模块入口只出现一次，证据能反查 |
| T16 | 手动修改、清空、恢复及下载 | 草稿与 Word 值一致，保留 336 个模板位置及原照片 |

原计划的测试文件拆分如下，实际用例已归并到文首列出的测试文件。新增 backend/tests/agents/due_diligence 下 test_cross_validation.py、test_cross_revenue.py、test_cross_cost_debt.py、test_cross_review.py 和 backend/tests/test_due_diligence_full_workflow.py。更新 test_enterprise_analysis.py、test_business.py、test_credit_report.py、test_model_disclosure.py 及下列 API、契约、报告和路由用例。前端在 frontend/tests/features/due-diligence 新增 CrossValidationPanel.test.mjs、ValidationReview.test.mjs，更新工作台与征信页用例。

**两份计划共同的验证命令**（需专用测试库及固定银行模板）

```powershell
# 在 backend 目录
uv run pytest tests/agents/due_diligence tests/test_due_diligence_api.py tests/test_due_diligence_contracts.py tests/test_due_diligence_local_readers.py tests/test_due_diligence_reports.py tests/test_due_diligence_full_workflow.py tests/test_app_route_contract.py
uv run ruff check app tests

# 在 frontend 目录
pnpm test tests/features/due-diligence
pnpm lint
pnpm build
```
