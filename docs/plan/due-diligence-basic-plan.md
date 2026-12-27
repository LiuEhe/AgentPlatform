# 授信尽调助手 · 基础尽调子智能体建设计划

> **实施进度**　2026-12-26 已接入本地工作区。下文保留原计划与 Penpot 交互说明。实际目录、查询和动作以 [后端说明](../../backend/README.md) 及 [项目结构](../ai-coding/project-structure.md) 为准。

已完成基础图、交叉校验图和两页签联调。共用复核组件放在 `review/`，共用后端复核服务为 `due_diligence_review.py`。合成用例集中在 `test_basic_diligence.py`、`test_cross_validation.py`、`test_due_diligence_api.py`、`test_due_diligence_full_workflow.py` 和 `DiligenceReview.test.mjs`。“更新 AI 分析”共用一次问题排序请求，AI 仅选择已有核实建议。真实扫描件、在线模型、逐条业务验收与历史数据盘点仍待验证。

**调查人要解决的问题**　谁在申请、谁控制企业、申请条件是什么、有哪些公开风险、每条结论能否回到原件。基础尽调先给出一份可核实的档案，供财务、税务、流水、经营、征信使用。第七个子智能体负责[跨专业交叉校验](due-diligence-cross-validation-plan.md)。

## 1. 从建档到报告

沿用“建档与材料 → 材料识别 → 草稿复核 → 报告下载”。进入草稿复核后，在报告草稿右侧新增“基础尽调”，最右侧新增“交叉校验”。首期面向企业流动资金贷款。

```mermaid
flowchart TD
 A[建档并上传原件] --> B[并发解析与分类]
 B --> C[五类基础材料提取]
 B --> D[其他专业材料提取]
 C --> E[企业和人员归属核实]
 E --> F[企业档案与缺件清单]
 F --> G[按依赖计算五个专业模块]
 D --> G
 G --> H[交叉校验与报告草稿]
 H --> I{调查人复核}
 I -->|补件或改类| B
 I -->|核实或更正| E
 I -->|下载| J[同修订 Word 报告]
```

**运行顺序。** 主图保留 `load → recognize → review → investigate`。识别阶段按最终材料主类逐件分派。专业图只处理传入证据，不重复读取文件。复核阶段先过滤已移出、主体错配和不完整来源。调查阶段建立基础档案，按财务 → 税务、流水 → 经营、财务及流水 → 征信的现有依赖汇总，最后交叉校验。缺少执照时可按建档企业处理能够独立核实的报表，不据此确认人员关系。只有一份材料也可以开始识别。

**基础子图。** 单件入口执行“提取 → 标准化 → 绑定原文”。整案入口执行“归属核验 → 股权与身份 → 申请与司法 → 完整性 → 档案汇总 → 可选 AI 评价”。两条路径共用证据格式。模型调用复用本轮模型和并发额度，读取、保存、下载只执行确定性复算。取消或失败不发布半份案件结果，单件错误沿用材料页重试。

## 2. 五类材料与取值规则

| 主类 | 提取内容 | 采用条件与异常处理 |
| --- | --- | --- |
| M03 营业执照 | 名称、统一社会信用代码、法定代表人、注册资本、成立日、营业期限、企业性质、住所、经营范围 | 以建档名称定位借款企业，代码冲突留待核实。住所、经营地址分别保留。长期有效单独标注 |
| M04 公司章程 | 标题、修订日、股东、认缴、实缴、比例、出资期限、控制条款 | 排除查验页眉、决议和夹带财报。按条款或表格行绑定股东，版本不明时并列展示，不拼接不同版本 |
| M05 实控人身份证 | 姓名、证件号码、出生日期、签发机关、有效期 | 证件证明身份，角色另需章程、申请材料等依据。重名、过期、号码不一致均待核实 |
| M31 授信申请与审批材料 | 申请人、产品、日期、金额及币种、期限、利率、用途、还款方式和来源、担保、审批条件 | 区分申请、目标定价、审批三类值。仅明确的客户申请值进入申请字段，建档与原件不同交 F01 |
| M49 司法及公共风险查询 | 查询主体、平台、日期、范围、状态、案号、法院、角色、事由、金额、处理结果 | 区分查询失败、范围不全、错主体、存在记录、查询范围内无记录。空结果不能认定无涉诉 |

开放 M31、M49 手动上传及改类，保留自动分类。现有 M35 企业概况与变更、M61 诉讼仲裁及执行文书仍可提供适用证据。经营场所、配偶担保、抵质押、现场调查等条件触发的补件规则留在案件层。首期不接外部司法平台，不做多层股权穿透。

### 2.1 如何确定股权与控制关系

1. 以案件、企业和同一版章程为范围，按股东聚合。名称只做匹配标准化，显示原文。相同来源重复提取只计一次。
2. 所有明示比例齐全时求和，与 100% 对照。比例未披露或出资单位不明时标记缺项。已披露的认缴合计与同一时点注册资本对比，不能用认缴推定实缴。
3. 仅在出资期限明确且已届满时提醒核实履行情况。缺少实缴证据不判定未出资。直接持股图展示自然人和法人股东，比例、出资及控制条款均可回溯。
4. 控制人需要独立控制依据。最大股东、法人代表、证件持有人不自动等同实控人。调查人核实后保留多角色及依据，撤销角色时同步使依赖该关系的分析失效。
5. 明确分类为身份证时沿用本地文字或 OCR，禁止向视觉模型发送证件原图。列表、关系图和摘要只显示脱敏身份。征信授权和人员匹配仍由征信模块核验，基础确认不能替代授权。

### 2.2 调查人如何处理冲突

模拟企业“澄禾精工有限公司”在章程中披露 800 万元，营业执照显示 1,000 万元。先查两份原件的日期及变更依据。未确认时该冲突字段留空。若找到有效的新登记资料，选择来源并填写理由。若缺少最新章程，发起补件并保留两个原值。更正动作不改写原件。公司名称、代码、角色、授信条件或司法状态缺少支持证据时，手填报告文字不消除补件提示。

## 3. 复核工作台与 Penpot

[在 Penpot 打开基础尽调交互原型](https://design.penpot.app/?screen=workspace&team-id=3db45ae8-1dfd-81ce-8009-05f4b882156e&project-id=3db45ae8-1dfd-81ce-8009-05f4b8828ebe&file-id=f432ccc7-88a4-805f-8009-22a2bfb4a8a7&page-id=fd3502f6-13d3-8076-8009-276ba44b93c0) · 9 张可编辑画板。进入预览模式从 01 开始。原型以画板跳转模拟表单和保存，使用同一虚构案件。

从 **01 企业概况** 进入股权、实控人、申请或司法页。选择“处理冲突”进入 07，确认到 08。模拟空白提交到 09，填入模拟意见后可继续。原文页 06 也能发起核实。

演示聚焦注册资本冲突。选择新执照的 1,000 万元后，旧章程的 800 万元仍可追溯，股权明细仍需按最新章程核实。画板只模拟本模块内的交互，跨专业跳转、自由输入及实际保存属于开发验收范围。

![入口预览](prototypes/basic-diligence/01-company.png)

| 本地预览 | 评审重点 |
| --- | --- |
| [01 企业概况](prototypes/basic-diligence/01-company.png) | 识别状态、三项登记信息与冲突入口 |
| [02 股权结构](prototypes/basic-diligence/02-ownership.png) | 股权关系、认缴和实缴的表图一致性 |
| [03 实际控制人](prototypes/basic-diligence/03-controller.png) | 控制人证据缺失与脱敏显示 |
| [04 授信申请](prototypes/basic-diligence/04-application.png) | 建档、申请、审批三列分离 |
| [05 司法风险](prototypes/basic-diligence/05-judicial.png) | 区分无记录与未覆盖 |
| [06 原文依据](prototypes/basic-diligence/06-evidence.png) | 逐份材料回查位置 |
| [07 冲突复核](prototypes/basic-diligence/07-review.png) | 选择依据、取消与模拟空白提交 |
| [08 核实成功](prototypes/basic-diligence/08-confirmed.png) | 核实后仍可见原值 |
| [09 意见必填](prototypes/basic-diligence/09-error.png) | 字段报错与补填路径 |

| 页签 | 调查人的操作 | 结果 |
| --- | --- | --- |
| 企业概况 | 对照执照与章程，选定字段依据 | 档案和草稿同步更新，冲突项可恢复自动值 |
| 股权结构 | 查看直接持股图、出资表及原文 | 核实认缴、实缴和占比，标出缺项 |
| 实际控制人 | 核实身份、角色、证件有效期 | 仅采用同主体、有效证据支持的绑定 |
| 授信申请 | 分栏对比建档、申请和审批 | 申请与审批分开，跨来源金额由 F01 核验 |
| 司法风险 | 查看查询范围和案件状态 | 保留限定范围和人工意见 |
| 原文依据 | 返回原件页码、段落或单元格 | 保持当前复核对象，可返回继续处理 |

页面沿用项目标签、弹层、提示和错误组件。复核有取消和保存路径。必要理由为空时聚焦首个无效字段，保存期间禁用重复提交，失败保留输入。缺材料时提供返回材料页入口。窄屏保留滚动页签与表格，关系图同时提供文本明细。

## 4. 输出、复核与模板

`modules.basic_diligence` 包含 status、company、shareholders、ownership、controllers、identities、application、judicial、conflicts、missing、warnings、evaluation、version。摘要返回脱敏值、计数和定位 ID。每条事实保留来源材料、证据 ID、原文位置、原始值、标准值、单位、主体与日期。专业模块只取所需身份和关系，不接收整份证件。

| 动作或查询 | 契约 |
| --- | --- |
| basic_shareholders / basic_identities | 按企业展示股东及可核实人员，脱敏展示号码 |
| basic_judicial / basic_evidence | 按查询或字段 ID 返回事项、原文和位置 |
| basic.confirm_field / basic.correct_field | 选定证据或更正值，冲突和更正需理由 |
| basic.bind_role | 人员、角色、身份与角色依据分别核验 |
| basic.review_judicial / basic.reset | 保存受范围约束的判断或撤销指定决定 |

`basic_decisions` 绑定企业、字段或人员、证据集合与值版本。移出章程、改类、换企业或身份证更正时重算相关关系和下游校验，未受影响决定保留。AI 可概述有效事实，禁止补写实控人、实缴资本、无涉诉等无凭据结论。

[银行模板](due-diligence-report-template.md)沿用 336 个位置。第一章填主体概况，第二章只填客户申请金额、期限、用途等，第三章填企业、股东、实控人及涉诉情况。第六、七章通过交叉校验采用已确认的分析，第八章留给调查人。没有匹配位置的字段留在复核面板。征信和司法风险分别说明来源。

### 4.1 接口、持久化与发布约束

材料入口沿用案件下的 `POST /{id}/materials` 和 `PATCH /{id}/materials/{material_id}`。案件详情的 `selectable_material_types` 增加 M31 和 M49，上传和改类共用这份列表。未指定类别时继续自动识别。预览由 `GET /{id}/materials/{material_id}/preview` 提供，查看原件仍校验案件归属。

统一路径前缀 `/api/v1/due-diligence/cases`。案件详情 `GET /{id}` 返回模块摘要。`POST /{id}/runs` 沿用 recognize、retry、analyze。`POST /{id}/review-items` 按 kind、revision、page、size 查询当前案明细，默认每页 25，最多 100。`PATCH /{id}/draft` 独立提交一次专业操作，`review_actions` 长度为 1，携带对象 ID 与当前依据版本，不与普通编辑混交。`POST /{id}/reports` 按已保存修订生成一份 DOCX。

- 案件服务校验归属、修订及证据版本。变更冲突返回 409 DUE_DILIGENCE_STALE，刷新后逐项核对。无效证据或缺必要意见返回 422 INVALID_CONVERSATION_INPUT。前端保留未提交输入，不静默覆盖。
- 沿用 PostgreSQL v8、案件结果格式 2。原件、文本及字段证据留在现有材料存储，决定按申请主体隔离，保存操作人、修订、理由及依据版本。重建明细时只读本案当前可用证据，不重复落库原文。缺件允许下载，已失效的自动结论不得投影。人工覆盖优先，空字符串表示清空，null 表示恢复自动值。
- 复用锁定的 LangGraph 1.2.12 StateGraph、add_conditional_edges、compile、ainvoke，Pydantic 2.13.5 和 Vue 3.5.43。沿用主图上下文、工作台及并发限制，读取、保存、下载均不触发模型请求。无新增依赖或建表计划。
- 上线前只读盘点历史证据和已存决定。需要转换时另行提交备份、迁移、演练与恢复方案，获准后执行。同步更新全部调用方，禁止旧接口别名、双写或自动推断历史授权。按[数据库说明](../database.md)、[风险管理](../ai-coding/risk-management.md)和[质量门禁](../ai-coding/quality-gates.md)执行。

## 5. 开发文件清单

`+` 新增，`~` 修改。以下均为后续开发目录。各新 Python 包包含 `__init__.py`，只导出必要入口。

```text
backend/app/agents/due_diligence/
  + subagents/basic_diligence/
      schemas.py                   材料、档案及证据结构
      prompts.py                   按主类提取与评价约束
      graph/{graph,state}.py       单件、整案入口及状态
      extraction/documents.py      统一路由与证据定位
      extraction/license.py        登记字段、经营期限
      extraction/charter.py        条款、出资行及版本
      extraction/identity.py       身份证文字、有效期、脱敏
      extraction/application.py    申请和审批分栏
      extraction/judicial.py       查询范围、案件去重和状态
      calculations/ownership.py    持股与出资合计
      calculations/consistency.py  基础字段冲突
      calculations/completeness.py 基础缺件与可采用条件
      nodes/subjects.py            人员及企业关联
      nodes/analysis.py            档案汇总、复算与有效性
      nodes/narrative.py           有依据的调查评价
  ~ credit.py                      开放 M31、M49，接入提取与整案复算
  ~ prompts.py                     迁出章程专业提示，保留通用分类
  ~ graph/credit_workflow.py       注册基础子图、传递主体和进度
  ~ nodes/{routing,semantic_extraction}.py   主类分派与字段约束
  ~ nodes/material_catalog.json     补全营业期限、股东和司法字段
  ~ nodes/credit_review.py         分离五类基础检查，保留案件通用检查
  ~ subagents/contracts.py         共享身份、证据和摘要类型
  ~ subagents/credit_report/nodes/{subjects,analysis}.py  复用已核实角色
backend/app/
  + services/client/due_diligence_basic.py    复核、明细查询
  ~ services/client/due_diligence_service.py  动作分发及模板映射
  ~ api/client/due_diligence.py              明细查询路由
  ~ schemas/due_diligence.py                 查询及操作约束
  ~ infrastructure/due_diligence_store.py     保存决定、过滤临时及敏感明细
frontend/src/client/features/due-diligence/
  + basic-diligence/
      BasicPanel.vue / BasicNotice.vue        专业页与草稿提醒
      CompanyProfile.vue / ControllerPanel.vue 企业与人员
      OwnershipPanel.vue / OwnershipGraph.vue 股权表与 SVG 关系图
      ApplicationPanel.vue / JudicialPanel.vue 申请及司法
      BasicEvidence.vue / BasicReviewDialog.vue 证据与更正
      types.ts                                查询及动作类型
  ~ CaseReview.vue / ReviewTabs.vue           页签装配和窄屏
  ~ DueDiligenceWorkbench.vue / CaseReportPreview.vue  跳转与下载提醒
  ~ api.ts / types.ts / useCases.ts / workbench.css    请求、保存及样式
```

保留材料上传、原件预览和 Word 渲染实现。手动分类列表由后端返回。同步更新 backend/README.md、frontend/README.md、docs/database.md、docs/errors.md、docs/plan/due-diligence-report-template.md 及 docs/ai-coding 下的 project-structure、architecture-rules、quality-gates 文档。

## 6. 批次和验收

### 两个子智能体的总计划表

| 顺序 | 工作内容 | 交付及进入下一阶段的条件 |
| --- | --- | --- |
| 01 | 方案和交互评审 | 两份计划和两组可点击原型。核对业务范围、证据边界与复核流程 |
| 02 | 基础材料识别 | 五类材料可分类、提取、定位，错主体与缺页有提示 |
| 03 | 企业档案归集 | 股权、身份、司法和申请方案能够独立复算，征信重新核验授权 |
| 04 | 基础尽调工作台 | 六个区域及冲突处理可用，修改和恢复后原件不变 |
| 05 | 跨专业数据归集 | 六个模块按相同主体和当前修订提供可用证据 |
| 06 | 交叉校验执行 | [30 项规则](due-diligence-cross-validation-plan.md#2-规则目录)完成正常、差异、不可比及缺件验证 |
| 07 | 交叉校验工作台 | 问题定位、来源对照、复核、补件、重新打开及失效可追溯 |
| 08 | 报告整合 | 同一结论只进入相应章节，未确认或已撤权内容不自动写入 |
| 09 | 全流程验收 | 合成案件端到端回归，另列真实版式、模型及用户评审结果 |

### 基础尽调任务清单

- [ ] 1　评审 Penpot 主路径和冲突弹层，确认 M31、M49 入口、共享身份及与征信的边界。
- [ ] 2　五类单件提取，验证 PDF 文字层、扫描页、身份证 OCR、章程表格和申请审批混排。
- [x] 3　整案归集与复算，接入复核 API、证据定位和模板字段。
- [x] 4　前端六个区域及恢复流程，联调授权、补件和跨模块跳转。
- [x] 5a　合成全案回归及 Word 下载核验。
- [ ] 5b　用获准的脱敏样本验证真实版式与在线模型。

| 用例 | 输入或操作 | 验收结果 |
| --- | --- | --- |
| T01 | 上传五类材料，手选 M31、M49 后改类 | 分类可用，原件与字段逐项定位 |
| T02 | 两份注册资本不同，确认后移出原件 | 冲突保留两值，撤去旧依据后重新核验 |
| T03 | 60%、30%、10% 与一份只覆盖两名股东的章程 | 完整版本合计 100%，残缺版本不补齐 |
| T04 | 法人、第一股东和证件姓名不一致 | 不推定实控人，不自动授权征信 |
| T05 | 空结果、查询失败、仅执行范围无记录 | 分别提示，禁止概括为无任何风险 |
| T12–T14 | 模型失败、材料缺失、过时修订 | 本地结果可用，缺件可下载，旧提交拒绝且保留输入 |

原计划的测试文件拆分如下，实际用例已归并到文首列出的测试文件。新增 backend/tests/agents/due_diligence 下的 test_basic_diligence.py、test_basic_extraction.py、test_basic_ownership.py、test_basic_judicial.py。更新同目录 test_credit_evidence.py、test_credit_report.py、test_finance.py、test_model_disclosure.py 的身份、路由及授权断言。更新 backend/tests/test_due_diligence_api.py 中 M31 禁选断言，以未开放类别验证拒绝逻辑。新增 frontend/tests/features/due-diligence 下的 BasicPanel.test.mjs、OwnershipGraph.test.mjs，更新 DueDiligenceWorkbench.test.mjs 和 CreditPanel.test.mjs。联调命令见[交叉校验计划](due-diligence-cross-validation-plan.md)。
