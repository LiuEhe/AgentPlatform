# 项目架构目录

更新日期：2026-11-05。本文集中维护当前目录，省略缓存、依赖、运行数据和任务过程材料；其他文档只链接，不重复维护目录树。

## 当前目录

```text
AgentPlatform/
├── AGENTS.md                         # 协作规则与阅读入口
├── README.md                         # 功能、启动与文档导航
├── backend/
│   ├── app/
│   │   ├── api/                      # HTTP、身份依赖与上传接收
│   │   │   └── admin/                # 管理端路由和权限依赖
│   │   ├── core/                     # 配置、错误、日志、中立观测接口
│   │   ├── services/                 # 应用用例，文件名 *_service.py
│   │   │   └── admin/                # 角色、智能体运营、调用查询、同步
│   │   ├── runtime/                  # 通用 Agent 注册与执行
│   │   ├── schemas/                  # 共享记录与接口契约
│   │   ├── agents/
│   │   │   ├── conversation_assistant/ # 会话图、节点、提示与审核调用
│   │   │   ├── institution_review/   # 审核图、条款子图、节点与提示
│   │   │   ├── due_diligence/        # 尽调会话、补参、材料核验与底稿
│   │   │   └── anti_money_laundering/ # 流水勾稽、证据研判与人工复核
│   │   ├── nodes/
│   │   │   ├── document/             # DOCX、PDF、XLSX、PPTX 解析
│   │   │   └── llm/                  # 公共预算、摘要与 Prompt 契约
│   │   ├── infrastructure/
│   │   │   ├── database.py           # 连接池、运行权、查询与事务
│   │   │   ├── agent_operations_store.py # 智能体配置和调用元数据
│   │   │   ├── conversation/         # 历史仓储、官方检查点、活动资源
│   │   │   ├── identity/             # 账号、密码、尝试计数与头像
│   │   │   ├── documents/            # 原件、解析正文与删除凭据
│   │   │   ├── llm/                  # 模型客户端适配
│   │   │   ├── ragflow/              # 知识库适配
│   │   │   ├── langfuse/             # 追踪与 Prompt 适配
│   │   │   └── pandoc.py             # 文档转换进程
│   │   └── main.py                   # 资源装配与生命周期
│   ├── database/
│   │   ├── create_databases.sql      # 创建应用库与专用测试库
│   │   ├── schema_v4.sql             # 原始结构，供恢复和升级演练
│   │   ├── schema_v5.sql             # 当前新环境初始化结构
│   │   └── upgrade_v4_to_v5.sql      # 显式升级事务内使用
│   ├── scripts/                      # 初始化、密码恢复、Prompt 与实验
│   ├── tests/                        # pytest、受控模型、隔离数据库
│   ├── documents/                    # 运行时附件，不纳入 Git
│   ├── avatars/                      # 运行时头像，不纳入 Git
│   └── README.md                     # 后端配置、启动与接口
├── frontend/
│   ├── src/
│   │   ├── api/                      # HTTP/SSE 客户端
│   │   ├── features/
│   │   │   ├── admin/                 # 后台导航、管理用例及样式
│   │   │   ├── agent-directory/      # 目录卡片、网格、轮播交互及 CSS
│   │   │   ├── auth/                 # 认证、资料、头像及对应 CSS
│   │   │   ├── conversation-assistant/ # 会话协调、快照、删除恢复、组件及 CSS
│   │   │   └── institution-review/    # 审核上传、报告、Word 下载及 CSS
│   │   ├── components/               # 品牌、通用确认框与共享工作台组件
│   │   ├── views/                    # 页面组合与公共页面 CSS
│   │   │   └── admin/                # 后台布局与页面组合
│   │   ├── router/                   # 路由与守卫
│   │   ├── App.vue                   # 公共外壳与助手 KeepAlive
│   │   ├── main.ts                   # 启动入口与固定顺序的样式加载
│   │   └── style.css                 # 主题、基础、公共样式与无障碍
│   ├── tests/                        # Vitest 测试及测试辅助代码
│   └── README.md                     # 页面、开发与交互
├── docs/
│   ├── database.md                   # 数据库操作与字段字典
│   ├── errors.md                     # 错误与恢复方式
│   └── ai-coding/
│       ├── project-structure.md      # 当前目录（本文）
│       ├── architecture-rules.md     # 职责与依赖边界
│       ├── governance.md             # 优先级与变更确认
│       ├── development-workflow.md   # 开发与交付
│       ├── context-management.md     # 长期文档与任务恢复
│       ├── quality-gates.md          # 检查与验收边界
│       └── risk-management.md        # 数据、安全与外部操作
└── .github/workflows/ci.yml           # 后端检查、前端全量回归与构建
```

## 关键实现位置

以下均为当前实现，职责边界以[架构规则](architecture-rules.md)为准。

| 要找什么 | 位置与调用关系 |
| --- | --- |
| 业务数据库 | `infrastructure/database.py` 提供 Database/BaseDatabase，身份与会话仓储共享池和事务；维护脚本及数据库测试也复用基类 |
| 账号与资料 | `api/auth.py、users.py` → `auth_service.py、user_service.py` → `infrastructure/identity/`；共享契约在 `schemas/identity.py` |
| 头像处理 | `identity/avatar_store.py` 接收可信用户 ID、文件名和字节，输出相对路径或图片字节；用户服务协调额度与提交，API 约束请求量 |
| 会话应用用例 | `services/conversation_service.py` 保留应用入口。上传由 `conversation_upload_service.py` 管理，删除与恢复由 `conversation_deletion_service.py` 管理，运行和 SSE 由 `conversation_run_service.py` 管理 |
| 附件接收、解析与预览 | `api/document_uploads.py` 按入口限制实际请求体。独立审核和会话共用 DOCX 解析，会话使用 `nodes/document/` 的其他格式解析器，经归属校验读取已保存正文和 PDF 页状态 |
| 模型目录与执行 | `core/config.py` 定义公开标识的名单和默认项，`api/models.py` 提供选择列表，`main.py` 创建共用网关的模型客户端，运行时通过图上下文传递模型 |
| 完整会话历史 | `conversation/postgres_store.py` 保存业务历史与归属；`conversation_service.py` 协调用例，`active_runs.py` 只管进程内活动资源 |
| 短期记忆资源 | `conversation/checkpoints.py` 接收配置/schema，提供官方 saver；应用、初始化脚本和删除用例使用，独立 Psycopg 池仅供官方 API |
| 记忆输入输出 | `schemas/conversation_turn.py` 定义当前轮、材料 reader、成功位置和 thread_id；服务与 Agent 适配器共用 |
| 摘要与图状态 | 公共 `nodes/llm/memory.py` 接收历史、策略和 Prompt，返回摘要及移除 ID；会话 Agent 的 `nodes/memory_summarize.py` 选择历史，`graph/state.py` 定义持久字段和本轮非持久字段 |
| 前端账号 | `features/auth/` 管表单和身份控制；`api/client.ts、auth.ts、users.ts` 管请求；`App.vue/router/` 处理私有页面清理与守卫 |
| 前端会话状态 | `features/conversation-assistant/useConversation.ts` 协调历史、消息和流式运行；`conversationSnapshots.ts` 保存/恢复快照并失效引用，`conversationDeletions.ts` 维护删除待重试项与请求生命周期，两者仅供会话协调入口使用 |
| 前端会话模板 | `ConversationWorkspace.vue` 组合会话部件，按 `workspaceProfiles.ts` 展示不同助手文案与附件类型。`AgentConversationView.vue` 接收路由工作区配置，按工作区创建独立缓存实例 |
| 前端尽调表单与底稿 | `DueDiligenceForm.vue` 和 `dueDiligenceScope.ts` 校验表单并生成会话指令，`DueDiligenceReport.vue` 从已归档底稿生成目录和证据预览，由 `ConversationWorkspace.vue` 调用 |
| 智能体目录 | `views/AgentPlazaView.vue` 加载目录接口；`features/agent-directory/` 将已登记智能体映射到工作入口，展示同一组卡片并管理轮播与网格切换 |
| 前端样式 | `style.css` 管公共规则；账号的 `auth.css/account.css`、会话的 `conversation.css`、审核的 `review.css`、目录的 `agent-directory.css`、首页的 `public-pages.css` 管各自样式，全部从 `main.ts` 按固定顺序加载 |
| 通用确认框 | `components/ConfirmDialog.vue` 接收打开状态、标题、说明、目标标签、按钮语气及禁用状态，输出关闭和确认事件；会话删除、退出登录、账号状态、停止等待及放弃资料修改共用，原生 dialog 负责模态，业务操作留在调用方 |
| 资料选择与离开 | `features/auth/ProfileGenderField.vue` 与 `ProfileBirthdayField.vue` 接收资料值、禁用状态与日期上限，输出值变化；`profileDates.ts` 只管日期校验和 UTC 日期运算。三者由 `ProfileForm.vue` 使用，表单负责保存与异步离开确认 |
| 头像裁剪 | `AvatarCropper.vue` 用 dialog、Canvas、Pointer Events 将 File 转成确认 PNG 或取消事件，仅供 `ProfileForm.vue` 调用；`UserAvatar.vue` 读取受保护图片 |
| 数据库维护 | `scripts/manage_users.py` 负责当前结构初始化、检查点建表和 admin 密码恢复，不是旧版数据迁移器 |

表内后端路径相对 `backend/app/`（脚本相对 `backend/`），前端路径相对 `frontend/src/`。

当前已使用 PostgreSQL、官方会话 checkpointer 和本地文件；没有 ORM、Redis、消息队列或长期 Store。活动执行仍在单进程内，应用启动不按结构版本号迁移，旧版升级入口已移除。备份、初始化与恢复限制见[数据库说明](../database.md)。

## 维护方式

实施后更新当前目录与关键调用关系。变更确认和文档维护按[治理流程](governance.md)执行。
