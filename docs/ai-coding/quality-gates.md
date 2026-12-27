# 质量门禁

## 常用命令

| 范围 | 执行目录与命令 | 前提 |
| --- | --- | --- |
| 后端静态检查 | `backend/`：`uv run ruff check app scripts tests` | 已安装开发依赖 |
| 后端测试 | `backend/`：`uv run pytest` | 数据库用例须显式设置专用 `TEST_DATABASE_URL`，见[数据库测试](../database.md#测试与维护) |
| 前端回归 | `frontend/`：`pnpm test` | Vitest 自动发现 `frontend/tests/` 中的用例 |
| 前端静态检查 | `frontend/`：`pnpm lint` | Vue ESLint 检查 TypeScript 和 Vue 源码 |
| 前端类型与构建 | `frontend/`：`pnpm build` | 脚本为 `vue-tsc -b && vite build` |
| 纯文档 | 核对链接、路径、命令、规则与实现的一致性 | 无需运行无关业务测试 |

依赖锁为 `backend/uv.lock` 和 `frontend/pnpm-lock.yaml`。准备开发依赖使用 `uv sync --locked --group dev`，前端使用冻结锁文件安装；依赖变更仍需审批。当前前端回归包括组件和模块测试。

## CI 实际运行什么

[ci.yml](../../.github/workflows/ci.yml) 在 Pull Request 和推送到 main/dev 时执行：

- 后端：Python 3.12、3.13，专用 PostgreSQL 18 测试库，Ruff 和 pytest。
- 前端：冻结锁文件安装后依次运行 `pnpm test`、`pnpm lint` 和 `pnpm build`。

确认框回归覆盖取消、焦点恢复、忙碌与重复确认、删除目标、账号身份变化、过时停止提示和未保存资料的离开决策。资料表单覆盖性别、生日和跨日上限。全量测试同时覆盖用户 API、头像裁剪、头像加载和会话状态。

## 已有覆盖与验收边界

| 领域 | 现有检查 | 仍需另行验收 |
| --- | --- | --- |
| 会话与记忆 | 真实编译图、意图/补参、材料引用、摘要预算、父子调用、幂等、分页；失败不推进成功位置 | 真实模型识别和摘要质量、上下文上限、账户额度 |
| 模型选择与附件 | 并发会话模型、审核子图模型、模型幂等记录、附件授权预览、XLSX 坐标、PPTX 页号与合成混合 PDF 的实际 OCR | 实际网关各模型能力、真实扫描材料的识别质量与吞吐 |
| 制度审核 | DOCX 解析、双模式、分组顺序、共享额度、取消、报告与 HTTP 入口；模型/检索使用替身 | 真实模型准确性、RAGFlow 网络、生产吞吐 |
| 数据库与删除 | 专用库随机 schema、官方 setup/checkpointer、事务、归属、回滚、重启与清理重试；文件用临时目录 | 生产备份恢复与容量 |
| 账号与头像 | 登录/撤销、强制改密、CSRF/来源/身份上下文、资料差量、图片处理、状态未知后的恢复 | 真实多标签页、离线退出、浏览器缓存与身份切换 |
| SSE | 标准帧、分块、快照、重连不重跑、多订阅、取消唤醒、临时容量 | 真实模型分块时序与代理及时转发 |
| 前端交互 | 会话切换、草稿隔离、迟到响应、取消与删除重试；资料/头像组件用受控宿主 | 输入法、键盘与焦点、手机布局、项目提示、Canvas 和实际像素效果 |
| Word 导出 | 输入/输出限制、内容样式、并发、取消、进程回收及包内 Pandoc 集成 | 目标 Word/WPS 的分页、字体替代、复杂表格 |

发布验收必须实际运行 `tests/test_document_export_integration.py`，不能把缺依赖跳过算作通过。受控浏览器响应不代表后端、模型、知识库或 Word 转换已联调；原型截图与正式页面截图也须分开说明。

`tests/test_user_profile_sql.py` 静态检查新环境初始化 SQL 的资料字段。后台回归包含 v8 空库初始化与结构校验、授权及审计原子性、调用监控和启停、受控来源同步。部署前在隔离库验证[初始化](../database.md#初始化)。

反洗钱报告助手的后端回归覆盖流水复算、证据约束、真实会话复核与过期草稿拒绝。持有本地五套合成案例时，在 `backend/` 设置 `RUN_AML_SAMPLE_CHECKS=1` 并运行 `uv run pytest tests/agents/anti_money_laundering/test_sample_acceptance.py`。该套件走真实附件解析、OCR、应用路由及测试库，研判模型使用可控替身。

## 交付要求

新功能检查用户场景，修复问题尽可能先建立失败复现；验证可观察行为、边界和错误路径，不用测试数量替代覆盖质量。失败应调查，不删有效测试、不降断言、不改数据来凑通过。前端表单检查空值与无效输入的组件提示、焦点、内容保留及更正后的状态。

完成前检查 diff：只保留本任务必要改动，核对密钥、配置、锁文件、数据库资产和生成物，不能覆盖用户已有工作。汇报分清已实现、已运行及结果、未运行和未验收，不能将替身通过或未执行写成真实环境验收通过。

## 授信尽调验收

征信变更运行 `tests/agents/due_diligence/test_credit_report.py`、`test_model_disclosure.py`、案件 API 和 Word 测试，以及前端 `CreditPanel.test.mjs`。核对错分与未授权隔离、授权书移出、同日版本、共享额度、月度冲突、跨期缺口、本息拆分、人工修改、风险复核、过期修订、撤权后导出与历史数据保护。真实版式适配、机构配置和外部模型按[建设方案](../plan/due-diligence-credit-report-plan.md#可复现的验收矩阵)单独验收。

经营分析按[建设方案](../plan/due-diligence-tax-bank-flow-business-plan.md) C01 至 C04 验收。运行 `tests/agents/due_diligence/test_business.py`、独立测试库的 `tests/test_due_diligence_api.py -k business_case_graph` 以及前端工作台测试。覆盖跨材料逐票去重、冲红、整票与商品行勾稽、个人代收、超额及撤销、失效重核、旧修订、排名与模板落位。核实 80 万元拆分后银行总额不变，缺少履约凭证时不推定交货。

银行流水按[建设方案](../plan/due-diligence-tax-bank-flow-business-plan.md) B01 至 B04 验收。运行 `tests/agents/due_diligence/test_bank_flow.py` 和独立测试库中的 `tests/test_due_diligence_api.py -k bank_scope`，核对个人账户授权与撤销、跨页显式选择、重复提交、退款上限、失效关联、互转消除、余额连续性和 Word 同修订。补件、改类、移出材料后须检查明细与汇总一致。前端覆盖复核选中项，交付前用授权脱敏样本核对来源行及模板落位。

税务变更运行 `tests/agents/due_diligence/test_tax.py`、案件 API、报告、路由契约和工作台测试。核对发票分流、申请人与子公司分开、重复缴款、缺日期、代扣代缴、跨年退库、累计与更正、不可比财报、确认失效和人工覆盖。合成案件的 86 万元应在确认后填为 860000.00元，实际模板仍有 336 个位置，缺项说明保留。独立核验真实扫描件和不同表式，不能用合成回归替代。

财务模块变更需同时运行 `tests/agents/due_diligence/test_finance.py`、案件 API 用例和工作台测试。核对四类材料路由、跨口径引用拒收、单据去重、撤销、期间绑定、冲突和缺表。合成案件核对审计优先的 8,000 万元、改为 8,200 万元后毛利率由 25.00% 变为 26.83%、恢复自动值，以及 Word 中的 20 万元差异。切换查看口径不写入草稿，切换报告口径须先保存当前编辑。

在 backend 目录使用专用 PostgreSQL 测试库，运行 `uv run pytest tests/agents/due_diligence tests/test_due_diligence_api.py tests/test_due_diligence_contracts.py tests/test_due_diligence_local_readers.py tests/test_due_diligence_reports.py tests/test_due_diligence_full_workflow.py tests/test_app_route_contract.py`。本机需有固定银行模板才能验证统一模板的空白及完整 Word 输出。前端使用 `pnpm test tests/features/due-diligence`。

- 合成回归包含三十组不同收入规模的年度财务数据、跨期可比性、证据失效、重复发票、退款与互转、流水余额、疑点披露、图像原件确认、模型数值越界、人工清空、财务复算、AI 失效与并发修订。
- 图像调用使用替身，真实 OCR、混合 PDF 页路由和实际模型准确率分开验收。银行使用前需用获准的脱敏样本核对识别召回率、金额准确率、分析段落及原件定位，还要核验模型网关的图像接收与保留策略。
- 核对全量范围、金额单位、期间和主体。缺行、币种不明、口径冲突、未分类记录、无法唯一配对的冲正和人工覆盖均需调查人复核，不能将已提供材料等同于企业全部数据。

### 基础尽调和交叉校验

运行尽调验收命令，覆盖 `test_basic_diligence.py`、`test_cross_validation.py`、`test_basic_validation_review_and_export` 和前端 `DiligenceReview.test.mjs`。重点核实同额多股东、证件过期、审批隔离、司法查询失败、年度范围、变更失效和重开后 Word 内容。合成数据通过后，真实扫描件、生产模型和人工业务判断仍需独立验收。
