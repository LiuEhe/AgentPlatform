# 项目级日志划分调研

调研日期为 2026-11-26。检查范围包括开源项目的日志配置、可观测性规范和 AgentPlatform 的现有后端。

## 项目案例

| 项目 | 日志怎么划分 | 怎么查 |
| --- | --- | --- |
| GitLab Self-Managed | Rails 网页请求记到 `production_json.log`，REST API 请求记到 `api_json.log`，创建用户、删除项目等实例事件记到 `application_json.log`，后台任务由 Sidekiq 记录，项目配置和成员变更等审计事件可记到 `audit_json.log`。 | Linux 安装包可按文件查。Helm 部署中部分组件把多类日志发到 `stdout`，可通过 `subcomponent` 筛选。请求与跨组件活动可用 `correlation_id` 关联。[GitLab 日志目录](https://docs.gitlab.com/administration/logs/)、[GitLab 日志开发指南](https://docs.gitlab.com/development/logging/) |
| Apache Airflow | Web 服务、调度器和 worker 有组件日志。任务日志单独面向任务实例，默认按 `dag_id`、`run_id`、`task_id` 和执行尝试次数组织，动态映射任务另带 `map_index`。审计记录包含动作、操作者以及适用的任务标识，也覆盖部分系统事件。 | 任务日志可在 UI 按任务查看，默认使用 `FileTaskHandler`，可配置远程存储。审计记录可通过 UI、API 或数据库查询。[Airflow 日志架构](https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/logging-monitoring/logging-architecture.html)、[任务日志](https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/logging-monitoring/logging-tasks.html)、[审计日志](https://airflow.apache.org/docs/apache-airflow/stable/security/audit_logs.html) |
| Django 6.0 | `django.request` 对应请求处理，`django.server` 对应开发服务器收到的请求，`django.security` 对应安全事件。 | logger 表达来源和用途，handler 决定输出去向。默认配置可将 `django.server` 发到控制台，也可根据 `DEBUG` 和级别，把 `django` 层级的相应事件发到控制台或邮件。[Django 日志配置与 logger](https://docs.djangoproject.com/en/6.0/ref/logging/) |

Airflow 官方仓库主分支的默认配置将 `airflow.task` 接到任务 handler，根 logger 接到控制台 handler。审计的 `Log` 模型映射到数据库 `log` 表。GitLab 的审计事件也有独立的事件类型目录，数据库记录与对外流式传输各有适用范围。[Airflow 日志配置源码](https://github.com/apache/airflow/blob/main/airflow-core/src/airflow/config_templates/airflow_local_settings.py#L69-L102)、[Airflow 审计模型源码](https://github.com/apache/airflow/blob/main/airflow-core/src/airflow/models/log.py#L34-L49)、[GitLab 审计事件类型](https://docs.gitlab.com/user/compliance/audit_event_types/)

从案例可以归纳出三个独立的问题。

| 维度 | 要回答的问题 | 示例 |
| --- | --- | --- |
| 事件用途或来源 | 要查询哪种活动，记录来自哪里 | HTTP 请求、进程运行、任务执行、身份与管理操作 |
| 严重程度 | 这条记录需要多少关注 | `INFO`、`WARNING`、`ERROR`，可跨用途筛选 |
| 输出与保留 | 记录交到哪里，谁能查，保留多久 | `stdout`、`stderr`、滚动文件、集中检索、审计存储 |

OpenTelemetry 在记录中分别定义了事件名称 `EventName`、严重程度 `SeverityText` 和 `SeverityNumber`、关联字段 `TraceId` 和 `SpanId`。Kubernetes 则由容器运行时接管 `stdout` 与 `stderr`，集群级日志可以拥有独立于容器和节点的存储及生命周期。由此可选择在同一输出上按字段查询事件，待查阅、访问或留存要求出现差异时，再调整输出和存储。[OpenTelemetry Logs Data Model](https://opentelemetry.io/docs/specs/otel/logs/data-model/)、[Kubernetes 日志架构](https://kubernetes.io/docs/concepts/cluster-administration/logging/)

## AgentPlatform 当前实现

- 应用创建时配置 Python 根 logger，默认级别为 `INFO`，以纯文本向 `stderr` 写出到达根 handler 的记录。`app.request` 的 `request_complete` 以 `INFO` 记录请求 ID、方法、路径、状态码、耗时，以及可用时的 `trace_id`。[应用装配](../backend/app/main.py)、[日志配置与请求中间件](../backend/app/core/logging.py)、[默认级别](../backend/app/core/config.py)、[Python StreamHandler](https://docs.python.org/3.13/library/logging.handlers.html#streamhandler)
- 当前锁定的 Uvicorn 0.54.0 默认把 `uvicorn.access` 写到 `stdout`，把 `uvicorn.error` 经父 logger 写到 `stderr`。访问日志在 HTTP 响应开始时记录客户端地址、方法、带查询串的路径、协议版本和状态码。应用中间件的路径字段取自 `request.url.path`。对 SSE，应用中间件的耗时截至 `call_next` 返回响应时，后续事件发送有自己的生命周期。[锁文件](../backend/uv.lock)、[Uvicorn 日志配置](https://github.com/Kludex/uvicorn/blob/0.54.0/uvicorn/config.py#L77-L107)、[h11 访问记录](https://github.com/Kludex/uvicorn/blob/0.54.0/uvicorn/protocols/http/h11_impl.py#L424-L445)、[httptools 访问记录](https://github.com/Kludex/uvicorn/blob/0.54.0/uvicorn/protocols/http/httptools_impl.py#L431-L451)、[Starlette 中间件](https://github.com/Kludex/starlette/blob/1.7.0/starlette/middleware/base.py)
- Agent 调用已有带 `agent_id`、`invocation_id` 的成功和失败日志，会话运行已有带 `run_id` 的归档异常日志，独立审核已有完成记录。会话提交的 HTTP 202 表示任务已接收，执行结果由运行状态和 SSE 的最终事件提供。可选 Langfuse 用于调用链、Token 及 Prompt 版本追踪。[AgentRuntime](../backend/app/runtime/agent_runtime.py)、[会话运行服务](../backend/app/services/conversation_run_service.py)、[审核服务](../backend/app/services/review_service.py)、[后端会话与 Langfuse 说明](../backend/README.md)
- 注册、登录、退出和管理员修改用户状态、重置密码等操作已有 `identity_event`，由相应服务用常规应用 logger 输出。专用审计的事件覆盖、访问控制和保留策略属于后续设计范围。[认证服务](../backend/app/services/auth_service.py)、[用户服务](../backend/app/services/user_service.py)

## 对 AgentPlatform 的划分建议

当前规模可以先按排障问题查阅现有事件，请求与运行各用已有标识，应用与依赖按 logger 检索。下面是调研建议，尚待确认。

| 用途 | 典型问题 | 建议查阅口径 |
| --- | --- | --- |
| HTTP 请求 | 这次请求发生了什么，服务端返回了什么 | 应用内请求按 `request_id` 查 `app.request`。Uvicorn 访问日志提供服务器收到的请求及其响应状态。汇总流量时明确选用哪一层记录，避免同一请求被重复计数。 |
| 服务运行与故障 | 服务能否启动，哪个组件报错 | 按服务端或应用 logger 和级别检索，覆盖启动、关闭、异常、数据库和外部依赖。 |
| Agent 与业务执行 | 某次会话或制度审核执行到了哪里，结果是什么 | 会话运行优先按 `run_id`，单次 Agent 调用按 `invocation_id` 和 `agent_id` 查询。`request_id` 适合定位入口请求，`trace_id` 在有追踪时用于关联调用链。需要按次浏览明细时，可参考 Airflow 的任务日志视图。 |
| 身份与管理操作 | 谁对哪个对象做了什么，结果如何 | 先盘点已有 `identity_event`，有明确审计需求时再定义事件范围、操作者、目标、结果，及访问与保留要求。 |

本次核对官方文档、示例源码和仓库现有实现，核对了本地安装的 Uvicorn 0.54.0、Starlette 1.7.0 与锁文件一致。验证范围为静态查阅。
