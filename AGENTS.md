# AgentPlatform 协作规则

开始任务先读本文和 [README](README.md)，再按下表阅读相关文档。用户当前任务和更高优先级指令优先；发现冲突时说明原因，暂停受影响操作。

## 按任务阅读

| 任务涉及 | 先读 |
| --- | --- |
| 后端接口、Agent、模型或运行时 | [后端说明](backend/README.md) |
| 前端页面、交互、请求、代理或构建 | [前端说明](frontend/README.md) |
| 数据库结构、初始化、持久化、附件路径或数据库测试 | [数据库说明](docs/database.md) |
| 错误响应、HTTP 状态或前端恢复 | [错误码](docs/errors.md)，区分已有与拟新增 |
| 新增或迁移模块、调用关系、职责边界 | [项目目录](docs/ai-coding/project-structure.md)、[架构规则](docs/ai-coding/architecture-rules.md) |
| 架构、依赖、公共契约或规则冲突 | [治理流程](docs/ai-coding/governance.md) |
| 实施与交付 | [开发工作流](docs/ai-coding/development-workflow.md)、[质量门禁](docs/ai-coding/quality-gates.md) |
| 跨会话恢复或长期文档 | [上下文管理](docs/ai-coding/context-management.md) |
| 依赖、数据、删除、外部环境或敏感配置 | [风险管理](docs/ai-coding/risk-management.md) |

按需阅读。不确定时先查架构与风险规则。

## 必须遵守

- 默认将改动留在工作区，由用户评审和提交。未经明确要求，不执行 `git add`、`git commit`、`git push`。计划中的提交步骤不算授权。
- 前端页面和原型的校验、提示、确认及日期或选项弹层必须使用项目组件。禁止浏览器默认校验气泡、原生 `alert`、`confirm`、`prompt` 及浏览器自带选择弹层。标准 HTML 语义可用于承载项目组件，文件选择和系统权限沿用平台接口。
- 按[治理流程](docs/ai-coding/governance.md)确认范围，按[风险管理](docs/ai-coding/risk-management.md)处理敏感操作，按[开发工作流](docs/ai-coding/development-workflow.md)实现和交付。

## 官方能力与依赖复用

- 实现前查标准库、已有依赖和框架官方 API，核对锁定或实际安装版本的文档、类型或源码，不凭印象认定“不支持”。专用 API 优先于手工拼底层机制，协议分帧、序列化、心跳、重连均须核查。
- 选型记录版本、官方文档或源码位置、所用 API、自定义部分的具体缺口、替代方案和验证方式。测试通过或最新文档不能替代本地版本核查。成熟库满足需求时直接复用，只写必要策略与适配；新增库须说明用途、维护状况、兼容性与总体复杂度，按依赖规则审批，不为一次性小逻辑引入大依赖。
- 用官方方式替换旧实现前，检查输入输出、异常、取消和资源约束是否等价。批准范围内直接移除旧实现、冗余入口、别名、回退和开关，同步调用方、测试及文档；不长期保留两套方式，不借机清理无关代码或用户数据，文件删除仍按批准清单。
