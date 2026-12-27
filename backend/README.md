# AgentPlatform 后端

后端使用 Python 3.12 / 3.13、FastAPI、LangChain / LangGraph 和 PostgreSQL 18，提供会话助手、制度审核、账号管理和 Word 导出。

## 安装与启动

以下命令在 `backend/` 执行：

```powershell
Copy-Item .env.example .env  # 仅首次执行，已有配置时跳过
uv sync --locked
```

填写下表中的配置，再按[数据库说明](../docs/database.md#初始化)初始化新环境。已有库不要重复初始化。启动：

```powershell
uv run uvicorn app.main:create_app --factory --reload --no-access-log --loop app.infrastructure.conversation.checkpoints:event_loop_factory
```

`--reload` 用于开发时自动重启。`--loop` 在 Windows 下选择 Selector，满足 Psycopg 异步驱动要求；其他系统也可使用。

启动后在 `http://127.0.0.1:8000/docs` 查接口参数。`/health/live` 检查进程存活，`/health/ready` 检查模型配置、审核运行时和业务数据库，并分别列出两种审核模式的配置问题。数据库运行权或业务连接不可用时返回 503，探针的数据库查询总时限为 1 秒。

## 日志

应用日志同时写到控制台（stderr）和 `backend/logs/YYYY-MM-DD.log`，格式为 `UTC+8 时间 | 级别 | logger 名称 | 消息`。时间显示为 `YYYY-MM-DD HH:MM:SS`。文件使用 UTF-8，按 UTC+8 自然日每天写入一个文件，保留当天及前两天。服务启动、跨日首次写入和运行期间每分钟检查过期文件。

`LOG_LEVEL` 默认是 `INFO`，会话、制度审核和文档导出等关键业务事件直接显示。正常 HTTP 请求明细和 Agent 内部调用可在 `DEBUG` 查看。HTTP `4xx` 记为 `WARNING`，`5xx` 记为 `ERROR`。排查 HTTP 错误时，用响应中的 `request_id` 或 `X-Request-ID` 查找 `请求 ID=…`。请求日志使用路由模板，并在有值时显示错误码和追踪 ID。SSE 的 HTTP 耗时截至响应就绪。异常附加信息只保留异常类型。

外部 HTTP 客户端的 `httpx`、`httpcore`、`httpx2`、`httpcore2` logger 最低记录 `WARNING`。启动命令用 Uvicorn 0.54.0 的 [`--no-access-log`](https://uvicorn.dev/concepts/logging/#disabling-access-logs) 去掉重复的访问记录。应用完成日志配置后，Uvicorn 的启动和故障消息也会写到两处。

独立制度审核记录接收的文件角色、文件名和字节数，并记录审核开始及完成、失败或取消。使用同一请求 ID 可以串联这些记录。文件日志只记录文件名，省略路径和正文。

会话日志覆盖附件上传与保存、任务受理与开始、执行结果、取消和删除清理。使用会话 ID、运行 ID 或请求 ID 跟踪同一次操作。任务开始时的排队耗时单独记录，完成耗时包含排队。反洗钱人工复核记录确认定稿或退回补查及关联的草稿、运行 ID，归档状态以同一运行的完成日志为准。Word 导出记录开始和结果，使用请求 ID 关联。

## 必要配置

配置文件为 [.env.example](.env.example) 的本地副本 `.env`；全部配置及默认值见 [Settings](app/core/config.py)。

| 配置 | 用途 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 应用库连接串；账号和历史功能也需要数据库 |
| `LLM_MODEL`、`LLM_API_KEY` | OpenAI 兼容聊天模型名称与密钥 |
| `LLM_BASE_URL` | 兼容服务地址；连接 OpenAI 官方服务时可留空 |
| `LLM_MODELS` | 可选 JSON 数组，每项含稳定的 `id`、模型名 `model`、显示名 `label` 和可选的 `review`、`provider`、`diligence_vision` |
| `LLM_TIMEOUT_SECONDS` | 单次模型请求超时，默认 180 秒，范围 30–600 秒 |
| `RAGFLOW_BASE_URL`、`RAGFLOW_API_KEY`、`RAGFLOW_DATASET_ID` | 仅知识库审核需要 |
| `MAX_UPLOAD_BYTES` | 每个附件的字节上限，默认 20 MiB |
| `MAX_REVIEW_CHARS` | 每个文档解析后的正文上限，默认 50000 字符 |
| `INSTITUTION_REVIEW_CONCURRENCY` | 同进程共享的条款审核额度，默认 3；不包含全文术语、报告和建议节点 |
| `DOCUMENTS_DIR`、`AVATARS_DIR` | 附件和头像目录，默认分别为 `backend/documents`、`backend/avatars` |

附件接收按实际请求体计量。会话上传最多接收一份文件的额度加 64 KiB 表单开销，独立审核最多接收两份文件的额度加 64 KiB。各文件还须分别满足原件上限。两种入口复用有界 DOCX 解析，各入口每个应用实例最多同时解析两个文件。

百炼兼容接口通过 `enable_thinking=false` 关闭思考模式。无模型配置时仍可管理账号、会话和材料，消息执行返回 503；标准文档审核不需要 RAGFlow。

百炼 `qwen3.8-omni-flash` 通过 `reasoning_effort=none` 关闭思考。该型号的结构化调用使用 LangChain OpenAI 1.6.6 的 `with_structured_output(method="json_mode")`，在系统提示中附上字段定义，并在客户端校验返回结果。其他模型沿用现有结构化调用方式。可用模式见[百炼 Omni 文档](https://help.aliyun.com/zh/model-studio/qwen-omni)，兼容性由模拟网关和尽调底稿回归测试覆盖。

默认的 `provider=gateway` 使用共用网关。设置 `provider=ollama` 时使用后端本机的 `http://127.0.0.1:11434/v1`，不传网关密钥，模型名须与 `ollama list` 一致。见 [.env.example](.env.example) 中的双模型示例。保留默认网关配置，在同一个 `LLM_MODELS` 数组里添加本地模型。选择器供会话、制度审核、反洗钱和授信尽调共用。

登录后通过 `GET /api/v1/models` 取得可选模型。与 `LLM_MODEL` 匹配且可审核的首项为默认项，未配置对应项时由平台提供 `default`。设置 `review=false` 会移除该模型的独立审核选项，也会阻止该模型执行会话的子审核。登记模型前需验证结构化输出，会话模型还需验证流式回答。配置修改后重启后端，页面切换立即作用于新任务。

各 Agent 的 `graph/graph.py` 负责图装配，节点实现和可独立测试的业务规则放在各自的 `nodes/`。会话收尾节点生成本轮消息和完成标记，专项报告由各 Agent 组装。

## 制度审核

两种方式都上传 DOCX 草稿，返回带条款定位的完整 Markdown 报告：

| 方式 | 输入与依赖 |
| --- | --- |
| `knowledge_base`（接口默认） | 草稿 `file`，从 RAGFlow 查依据；不能附带标准文件 |
| `standard_document` | 草稿 `file` 与标准 `standard_file`，不调用知识库或 embedding |

`POST /api/v1/reviews` 使用 `multipart/form-data`，通过 `review_mode` 指定方式，可传 `model_id`，同步返回 `text/markdown`。前端默认选标准文档，并显式传入方式。

流程是“拆分条款 + 全文术语检查 → 审核条款 → 汇总报告与建议”。条款任务由 LangGraph `Send` 分发，共享同进程额度，结果按原序号汇总，并等待全文检查完成。**标准文档模式**超过 30 个草稿块时按原顺序合并到最多 30 组，每组输入完整标准，将标准名称和全文放在变化的草稿条款组之前。

草稿与标准分别受文件和字符上限约束。字符数不等于模型 Token 数，模型上下文或额度不足时明确报错；通过条款不列入问题汇总，模型或检索失败不会当作通过。

标准文档审核的条款组遇到模型结构化输出校验失败时，使用 LangGraph RetryPolicy 只重试该组一次。第二次仍失败时返回审核错误。独立审核重新提交会从头执行。取消会清理本进程任务并释放额度，供应商侧的远端计算和计费按其规则处理。

其他入口：`GET /api/v1/agents` 返回目录；`GET /api/v1/agents/institution_review/graph` 返回静态流程结构，不表示执行进度。

## 会话助手接口

支持聊天、粘贴正文和 DOCX、PDF、XLSX、PPTX 附件。明确审核意图且参数齐全才调用制度审核，缺少材料或方式时先追问，转移话题时清除待补任务。父子 Agent 共用运行时，审核图在启动时构建并复用，子审核沿用会话本轮模型。

授信尽调使用专用案件接口 `/api/v1/due-diligence/cases`，依次执行建档、材料识别、草稿复核和报告下载。案件支持每案 64 件、每件 32 MiB、原件合计 128 MiB。JPG、JPEG、PNG、PDF、DOCX 和 XLSX 均在本机解析。移出材料后保留原件供重新纳入，仍计入案件存储上限。重新上传内容相同的已移出文件会复用原件并标记为待识别，上传仍在清单中的相同文件不会重复创建记录。

单案最多同时调度 10 份材料，每份结束后补入下一份。尽调任务共用 4 个本地解析名额和 2 个模型请求名额。可能需要 OCR 的 PDF 和图片 共用其中最多 2 个解析名额，给 Word、Excel 留出空间。文件等待模型时会释放本地解析名额。OCR 在 CPU 上运行，单个 ONNX 会话的算子内线程数最多为 2。取消运行后，已开始的本地解析在退出时释放名额。

征信报告 M21 和征信查询授权材料 M32 在本地识别后走[征信专业流程](../docs/ai-coding/adr-due-diligence-credit.md)。先用本地文字和 OCR 核验类别、主体及授权。未读全的材料和缺少已知类别特征的自动分类材料等待人工核实。已核实主体可在材料页重新识别，补充专业提取。

- `CREDIT_LOCAL_MODEL_ID` 取现有模型列表中的 Ollama ID，留空时选择首个 Ollama。未配置可用模型时保留规则结果。
- `CREDIT_EXTERNAL_MODEL_ID` 取已配置的 gateway ID，留空时关闭外部接替。只有授权有效、调查人已核实允许外部处理且本地模型不可用或请求失败时才尝试外部模型。输入可能含征信原文以及支持视觉的模型可接收的页面图像。不要将真实材料用于开发联调。
- 主体、证据和时效在复核、重新分析及导出时重算。授权书移出或授权撤销后，相关内容停止采用。原件仍由案件所有者按现有材料权限管理。

通用识别时会把解析后的材料原文、文字块编号和字段定义发送给本轮所选模型，原文可能含企业及个人身份信息。每块文字在后端绑定原件位置，模型返回字段候选、原文摘录和编号。后端核对类型、字段、摘录、值和案件主体，再把候选交给调查人审核。整份原件留在本机，启用视觉能力时按页发送图像，文件名和本地路径无需作为模型元数据发送。模型调用关闭内容回调和追踪。未指定分类时先用首批文字判断类型，再提取字段。较长材料的字段提取最多发送四批，每批最多 14,000 个原文字符，超出批次上限时财务文件优先选取报表和审计段落并提示未覆盖位置，其他文件均匀取样，本地规则仍读取全部已解析文字。高像素图片保留原件，OCR 副本等比缩放至 800 万像素以内，上传上限为 4000 万像素及 32 MiB。尽调 PDF 解析接近时限时，在页与页之间停止，已有文字按原页码保留，剩余页标为待核验。

案件详情的 `materials[].has_recognized_text` 表示材料是否保存了本轮解析的文本块，审稿页用它判断图片识别是否读到了文字。

案件详情提供完整的 `material_types` 和有序的 `selectable_material_types`。手动分类和指定分类上传使用后者，留空时由识别流程自动分类。

- 建档提交 `company_name`、`amount_wan`、`loan_type`、`customer_manager` 和 `client_request_id`。案件详情的 `layout` 与 `draft` 分别提供模板结构和填写状态。
- `PATCH /{case_id}/draft` 接收 `revision`，同时提交 `changes`、`report_scope`、`finance_edits` 中至少一项。普通模板位用空字符串清空，用 null 解除覆盖。响应返回更新后的案件数据，沿用原布局和材料分类。修订冲突返回 409。
- `POST /{case_id}/runs` 的 action 可选 recognize、retry 或 analyze，分别执行整案识别、指定材料重试和仅更新 AI 分析。人工改动后自动复算并使相关旧分析失效。
- `POST /{case_id}/reports` 接收 revision 和 client_request_id，返回一份完整 DOCX。报告按请求生成，不保存历史副本。缺失位置保留空白。

在 backend 目录执行 `uv run python -m scripts.fetch_due_diligence_templates` 安装并校验 template3，默认目录为 `data/due-diligence/bank-forms`。已下载上游固定版资产可加 `--source data/due-diligence/templates`。更换目录需同时配置 `--directory` 与 `DUE_DILIGENCE_TEMPLATE_DIR`。

**识别与模型权限。** 材料接口仅支持指定分类或调整是否纳入。点击「开始识别」后系统自动选择读取方法。模型需支持结构化输出，只有确认允许发送图像且模型支持视觉时才设置 `diligence_vision=true`，默认关闭。手动分类会跳过类型判断，仍会调用模型提取字段。手动选择身份证时只在本机读取文字层或做 OCR，再把文字交给模型提取字段，不发送原图。未分类材料和其他证件按所选模型能力读取，启用视觉时可能发送页面图像。公司章程（M04）按正文标题和条款区分防伪查验页眉、股东会决议及财务附件，提取时区分认缴与实缴。

系统根据文本层、图片占比、表格标题和模型能力选择读取方式。启用视觉时可直接读取图片和部分 PDF 页面，图像仅用于当次请求，不进入案件和追踪。每件 PDF 临时 JPEG 编码总预算 12 MiB，超限页提示复核。视觉转录和 OCR 明细需对照原件核实。包含无法读取行的材料不参与合计。所有汇总、单位转换、周转指标、差额和占比由代码使用 Decimal 计算。AI 文字仅允许引用当前指标。

业务评审可查阅[报告模板审核稿](../docs/plan/due-diligence-report-template.md)和[结构化字段目录](../docs/plan/due-diligence-report-template.json)。

以下业务路径默认带 `/api/v1`，可由 `API_PREFIX` 修改。认证要求见下文。

| 方法与路径 | 用途 |
| --- | --- |
| `POST /sessions?agent_id=…` | 按工作区创建会话，返回 201 |
| `GET /sessions?agent_id=…&limit=20&cursor=…` | 查询本人在该工作区的会话，按更新时间和 ID 倒序分页，返回 `items/next_cursor` |
| `GET /sessions/{session_id}` | 读取消息和文件元数据，可传 `agent_id` 验证工作区 |
| `DELETE /sessions/{session_id}` | 永久删除空闲会话，可传 `agent_id` 验证工作区。空 204 表示清理全部完成 |
| `POST /sessions/{session_id}/files` | multipart 字段 `file` 上传附件，服务端解析后返回文件 ID 和适用的 PDF 页状态 |
| `GET /sessions/{session_id}/files/{file_id}/preview` | 读取本人会话附件的已解析 Markdown，响应禁止缓存 |
| `POST /sessions/{session_id}/messages` | JSON `{client_message_id, content, file_ids: [], model_id?}`，返回 202 和运行记录 |
| `GET /sessions/{session_id}/runs/{run_id}` | 查询状态、结果和错误 |
| `GET /sessions/{session_id}/runs/{run_id}/events` | SSE 订阅执行状态与文本 |
| `POST /sessions/{session_id}/runs/{run_id}/cancel` | 请求停止；重复取消已结束任务不产生新操作 |

相同 `client_message_id` 与内容复用原运行。改变正文、附件或显式指定另一个模型会返回 409。每次新任务在入队时锁定实际模型。202 表示已接收，查询 HTTP 200 表示查询成功，执行结果见 `status` 和 `error`。

普通会话创建支持 `conversation_assistant` 和 `anti_money_laundering`，省略 `agent_id` 时使用 `conversation_assistant`。尽调从案件接口创建并受理运行，沿用会话运行状态、取消、SSE 和删除接口。原尽调会话在新工作台作为只读档案展示。

### 反洗钱报告助手后端试点

用 `POST /api/v1/sessions?agent_id=anti_money_laundering` 创建专属会话。每案核对一个个人客户的主账户和调查期间。上传一份交易流水 XLSX、至少一份尽调 PDF 或 DOCX，再使用现有消息接口提交本轮完整 `file_ids` 和以下正文。

```text
发起反洗钱审核
材料类别：合成
客户名称：顾临溪
```

按姓名发起时，从交易流水推导唯一主账户和首末交易日期，使用 Asia/Shanghai 时区，再与核心尽调资料交叉核对。已有调用方可继续用账号、起始日期、截止日期和时区指定范围。多份 PDF 或 DOCX 时用 `尽调文件ID：<file_id>` 指定核心尽调表。可另填 `审核意见：…`。程序复算人民币收付与余额，分别按账载对手方汇总资金来源和去向，并在报告中列出基于官方资料的风险指标和流水引用。AI 综合流水、尽调解释及审核意见研判嫌疑。收到待补清单时重新选齐文件，用 `补充反洗钱审核` 提交。

用 `确认反洗钱审核` 或 `退回反洗钱审核` 复核当前草稿，第二行写 `草稿运行ID：<run_id>`。退回需另填 `复核意见：…`。两种复核指令的 `file_ids` 均为空。定稿可以用现有 Word 导出接口转换。样本在本地 `backend/data/anti-money-laundering/`。

PDF 在受限子进程内逐页提取文字或用随依赖安装的本地模型做 OCR，最多 100 页，解析时间上限 90 秒。结果标记 OCR 页与待核验页。XLSX 保留工作表、单元格和公式缓存状态。PPTX 复用包内 Pandoc，提供页号、文字和普通表格预览。发送消息时按文件 ID 读取持久化正文。

解析版本以 [uv.lock](uv.lock) 为准。PDF 使用 [pypdfium2](https://pypdfium2.readthedocs.io/en/stable/python_api.html) 的文字提取与页面渲染，扫描页由 [RapidOCR](https://github.com/RapidAI/RapidOCR) 和 ONNX Runtime 在 CPU 上处理。XLSX 用 [openpyxl](https://openpyxl.readthedocs.io/en/stable/tutorial.html) 的只读工作簿分别读取公式和缓存值。PPTX 使用 [Pandoc](https://pandoc.org/MANUAL.html) 的 PPTX reader。

消息默认读取最新 50 条，按 `sequence` 升序返回。用 `before_sequence` 读更早消息，`after_sequence` 追赶新消息，两者互斥，`limit` 为 1–100。下一页使用 `next_before_sequence/next_after_sequence`；`last_sequence` 是全会话最高序号，不能代替已收到的位置。

### 流式事件（SSE）

使用锁定的 FastAPI 0.141.1 官方 `EventSourceResponse/ServerSentEvent`，分帧、心跳和响应头交给框架，见 [conversations.py](app/api/client/conversations.py)。

| 事件 | 内容与客户端处理 |
| --- | --- |
| `snapshot` | `{event, run, text}`，用累计文本替换临时回答 |
| `delta` | `text` 为新增文字，追加显示 |
| `state` | `run` 为运行状态，更新执行阶段 |
| `done` | `run` 含最终状态与正式消息，替换临时回答并结束订阅 |

普通回答推送模型文本，审核只推送阶段与完整结果，不外发意图识别、思考或审核中间输出。订阅、重连不重复调用模型，断开订阅不取消任务。

服务端给出 3000 ms 重连间隔，代理需保持长连接并及时转发。累计文本只在进程内存中保存，重连先取快照，不提供持久事件重放；已归档的最终结果可从数据库读取。

### 记忆、容量与恢复

短期记忆使用官方 `AsyncPostgresSaver` 保存消息、摘要和待补参数，按 `agent_id:session_id` 隔离。每轮只传当前输入和材料目录；多个助手可共享 saver 与公共摘要能力，但各自定义图状态和策略。完整历史、报告与附件另行归档，未接入长期记忆 Store。

上下文预算如下，均按序列化字符计算：

| 项目 | 限制 |
| --- | --- |
| 总上下文 | 24000 字符，最新输入仍放不下时明确失败 |
| 摘要触发 | 已完成消息超过 8 条或 12000 字符，优先保留最近两轮 |
| 摘要 / 摘要分片 / 历史报告片段 | 3000 / 12000 / 4000 字符 |

审核通过材料 ID 读取授权会话内的完整原文，不使用摘要代替材料。成功时，助手消息、完整报告、成功状态与 `memory_checkpoint_id` 同事务提交，再通知完成。失败、取消或容量超限不推进记忆位置；下轮从上次成功位置执行。

| 资源 | 默认限制 |
| --- | --- |
| 每会话 | 8 个文档、100 条消息；材料累计 100000 字符，消息与子结果累计 1000000 字符 |
| 单次消息 / 输出 | 12000 / 200000 字符 |
| 执行 / 等待 | 3 个执行、6 个等待；排队 30 秒、执行 600 秒超时 |
| 临时资源 | `CONVERSATION_TRANSIENT_MAX_BYTES=134217728`，仅约束流式文本和解析中的上传字节，不是进程总内存上限 |

历史不自动过期。同库只允许一个应用进程；重启将未完成任务标记中断，不自动续跑。丢失数据库运行权或最终状态提交失败后停止接纳写入，需重启；关闭时先收尾任务，再关闭资源。

删除先记录清理凭据并确认业务数据已删除，再清理检查点、附件和凭据。忙碌时返回 409；`CONVERSATION_DELETE_INCOMPLETE` 表示数据库已删除、其余清理未完，可重试同一 DELETE。提交结果未知则返回 `STORAGE_UNAVAILABLE` 并保留材料。重复删除幂等，启动会恢复待清理项，关闭会等待已接纳删除。详见[数据库维护](../docs/database.md#存储与维护)。

## 账号与浏览器请求

注册、登录、智能体目录和健康检查公开，其余业务接口要求登录；管理员不能读取他人会话。

| 接口（默认前缀 `/api/v1`） | 用途 |
| --- | --- |
| `POST /auth/register`、`POST /auth/login` | 注册普通账号、登录；注册返回 201，不自动登录或替换已有登录 |
| `GET /auth/me` | 返回 `user/permissions/auth_session_id/csrf_token/expires_at` |
| `POST /auth/logout`、`POST /auth/password` | 退出或改密，撤销登录并返回 204 |
| `GET/PATCH /users/me` | 读取或局部更新本人资料 |
| `POST/GET/DELETE /users/me/avatar` | 上传、读取、移除本人头像 |
| `GET/POST /admin/users`、`PATCH /admin/users/{id}` | 管理普通账号 |
| `POST /admin/users/{id}/password-reset` | 重置普通用户临时密码 |
| `GET /admin/users/{id}`、`GET /admin/users/{id}/avatar` | 只读查看资料和头像，包括停用用户及内置 admin |

私有请求携带 Cookie 和 `X-Auth-Session-ID`，写请求再加 `X-CSRF-Token`；SSE 用查询参数携带 `auth_session_id`。浏览器使用 credentials，写请求的 Origin 或 Referer 必须精确匹配 `AUTH_TRUSTED_ORIGINS`。

登录默认有效 12 小时，通过 `AUTH_SESSION_TTL_SECONDS` 配置，期间不自动续期。Cookie 使用 HttpOnly、SameSite=Lax、Path=/；非 development 环境还启用 Secure 和 `__Host-` 前缀。生产环境需配置 `APP_ENV`、可信来源及同源或同站 HTTPS。

用户名为 3–32 位小写字母、数字或下划线，字母开头；密码为 6–20 个 Unicode 字符，不去空格，使用 Argon2 哈希。管理员创建或重置的临时密码须先修改；内置 admin 通过[离线命令](../docs/database.md#admin密码恢复)恢复。

资料中显示名称必填，邮箱、性别、生日、手机号、地址和签名选填；省略字段不变，空值或空白清空可选项。生日为 YYYY-MM-DD，不晚于 UTC+08:00 当天。邮箱和手机号仅为资料，邮箱用 EmailStr 校验语法，不探测 DNS；登录等账号摘要不返回完整联系方式。

头像独立保存：唯一文件字段 `file`，支持 JPG/PNG/WebP，文件最多 2 MiB，请求最多 2 MiB+64 KiB。Pillow 校验静态图片与像素边界，去元数据并转为最长边 512px 的 PNG；同进程最多处理两个，不设无限队列。读取也要身份头，前端通过受保护 Blob 请求展示；重复移除返回 204。管理员没有代编辑资料入口。

## 管理后台

管理端和用户端共用一个 FastAPI 进程及数据库。管理接口统一在 `/api/v1/admin`，复用登录、来源和 CSRF 校验，并按接口复核权限。内置管理员拥有全部权限，运营管理智能体和查看调用，审计角色只读查看调用及审计。自定义角色可以组合普通权限点。

使用端、管理端和共享身份代码分别位于 `app/api/{client,admin,identity}/` 与 `app/services/{client,admin,identity}/`。应用工厂使用 FastAPI 0.141.1 的 `APIRouter.include_router` 装配两端与身份接口，由客户端会话入口执行归属预检，管理端账号服务使用现有身份仓储提交权限与审计事务。目录和调用关系见[项目架构目录](../docs/ai-coding/project-structure.md)。

| 接口（相对管理前缀） | 用途 |
| --- | --- |
| `GET/POST /roles`、`PATCH /roles/{id}`、`PUT /users/{id}/roles` | 查询角色，维护自定义角色及账号的角色关联 |
| `GET /audit-events` | 按操作者、动作和目标查询成功的管理变更 |
| `GET /agents`、`PATCH /agents/{agent_id}` | 查询目录及注册状态，设置全局启停 |
| `GET /monitoring/overview`、`GET /monitoring/invocations`、`GET /monitoring/invocations/{id}` | 查询调用统计、明细和父子关联 |
| `GET /user-sync/source`、`GET/POST /user-sync/batches` | 查看来源和批次，生成同步预览 |
| `GET /user-sync/batches/{id}`、`GET /user-sync/batches/{id}/items`、`POST /user-sync/batches/{id}/apply` | 查看差异、确认离职停用及冲突绑定、原子应用 |

调用监控记录可关联的元数据。成功率只计成功和失败，取消和中断单列。请求由会话提交处和运行时分别检查启停，已获准执行的调用继续收尾。管理员查看调用元数据的权限独立于用户会话、附件和报告的所有权。

同步服务接受注入的 `DirectorySource`。当前默认来源为空，部署页显示“待接入”。接入实现须提供完整快照及稳定人员 ID，明确离职和缺失的区别。预览在 30 分钟内可确认，应用前重新核对来源快照和本地记录。显式离职的停用与登录撤销同事务提交。同步新建账号默认停用，管理员使用临时密码流程开通。

## Markdown 导出 Word

`POST /api/v1/documents/export/docx` 接收 JSON，返回 DOCX，独立于模型与 RAGFlow：

```json
{"markdown":"## 简述\n\n审核内容……","title":"制度审核报告"}
```

`markdown` 必填且非空，最多 200000 字符；`title` 默认“制度审核报告”，最多 200 字符，不含控制字符。额外字段、空值或错误类型返回 422。

支持 GFM 标题、段落、粗斜体、列表、引用、代码、链接、表格和无属性 `<br>` 换行；代码及转义中的标签原样保留。图片、带属性标签和其他原始 HTML 返回 422。输出为 A4、2.5 cm 页边距、宋体 / Times New Roman，支持重复表头和自动换行；复杂分页仍需 Word/WPS 验收。

使用 `pypandoc-binary==1.17` 自带 Pandoc，无需系统安装或运行时下载。转换在内存完成，不保存文件、不重做审核；成功返回附件文件名和 `Cache-Control: no-store`。包内程序不可用时导出返回 503，不影响审核启动。

| 配置 | 默认值与含义 |
| --- | --- |
| `DOCUMENT_EXPORT_TIMEOUT_SECONDS` | 30 秒；两次 Pandoc 调用共用，不含排队 |
| `DOCUMENT_EXPORT_CONCURRENCY` | 2；同进程共享，包含转换和样式处理 |
| `DOCUMENT_EXPORT_MAX_CHARS` | 200000，允许 1–200000，独立于上传上限 |
| `DOCUMENT_EXPORT_MAX_BODY_BYTES` | 1048576，实际读取时限制 JSON 字节数 |
| `DOCUMENT_EXPORT_MAX_OUTPUT_BYTES` | 10485760，每次 Pandoc 输出及最终文件上限 |

排队最多 5 秒。超时 504，繁忙或程序不可用 503，请求体超限 413，内容不支持或输出超限 422，其他转换失败 500。保留原 Markdown 后重试下载即可，详见[错误码](../docs/errors.md#word-导出)。

## Langfuse（可选）

用于调用追踪、远端 Prompt 和合成数据实验；不影响核心功能的启用。锁定 Python SDK 5.0.2，自托管服务按原部署要求使用 4.59.0+。

- 设置后端凭据与 `LANGFUSE_ENABLED=true`。默认 `LANGFUSE_CAPTURE_CONTENT=false`，仅上传标识、状态、用量和白名单元数据；开启正文采集才上传正文与图状态，凭据始终过滤。上报失败不改变业务结果。
- 会话每轮独立追踪，以 session_id 分组；健康、状态查询与 SSE 订阅不重复追踪。
- 条款执行组记录收到、保留和过滤的发现数及过滤原因。计数字段随追踪关联到审核运行。
- Token 用供应商 usage；美元费用按 Langfuse 模型价表估算，缺价格或用量为未知，不统计 RAGFlow 内部不可见费用。
- 人民币估算需精确匹配 `LANGFUSE_COST_MODEL`，并填输入、输出、缓存输入的 `LANGFUSE_*_CNY_PER_MILLION` 价格；写入 metadata 的 `estimated_cost_cny`，不替代美元 `cost_details`。服务不自动同步价格或汇率，历史费用不补算。

当前共 9 个 Prompt，覆盖摘要、意图、回答及审核。本地模板由 [会话提示词](app/agents/conversation_assistant/prompts.py) 和 [审核提示词](app/agents/institution_review/prompts.py) 管理，在系统消息中组合固定指令，由节点传入本轮数据。追踪和 `LANGFUSE_PROMPTS_ENABLED` 都开启时，按 `LANGFUSE_PROMPT_LABEL`（默认 production）读取远端模板，同一轮固定版本。普通请求读取失败回退本地模板，固定版本实验则失败；通过标签发布或回滚。

在 `backend/` 执行：

```powershell
# 查看差异；apply 只创建缺失模板，不覆盖冲突或移动已有标签
uv run python -m scripts.sync_langfuse_prompts --dry-run
uv run python -m scripts.sync_langfuse_prompts --apply --initial-label development

# 离线检查，不调用模型或远端
uv run python -m scripts.run_langfuse_experiments --dataset tests/fixtures/langfuse/conversation_cases.json --prompt-versions tests/fixtures/langfuse/prompt_versions.example.json --run-name conversation-v1 --dry-run

# 真实实验：消耗模型额度并写入 Langfuse
uv run python -m scripts.run_langfuse_experiments --dataset tests/fixtures/langfuse/standard_review_cases.json --prompt-versions tests/fixtures/langfuse/prompt_versions.example.json --run-name standard-v1 --dataset-name agent-platform/acceptance-standard --execute --sync-dataset
```

实验前将示例版本号替换成远端真实版本。`--sync-dataset` 仅补建缺失合成项，冲突时失败，不覆盖。默认并发 1，失败计入总数；执行真实注册表与图，使用独立 InMemorySaver 和合成材料，不读取用户会话。关闭追踪和 Prompt 开关可恢复本地模板，已上传数据仍保留。真实效果、计量和价格需另行验收。

## 开发检查

在 `backend/` 运行 `uv run ruff check app scripts tests` 和 `uv run pytest`。数据库用例须显式提供专用 `TEST_DATABASE_URL`，不能使用应用库；准备方法见[测试与维护](../docs/database.md#测试与维护)。

检查覆盖与人工验收边界统一见[质量门禁](../docs/ai-coding/quality-gates.md)。代码位置见[项目目录](../docs/ai-coding/project-structure.md)，分层约束见[架构规则](../docs/ai-coding/architecture-rules.md)。

### 财务子智能体

[主流程](app/agents/due_diligence/graph/credit_workflow.py)将以下材料分派给财务子图。财务报表 M39、现金流量表 M22、审计报告 M40 和财务报表附注 M15。上传时可以手选。在文件内部按三表、口径、期间、科目归集证据，附注利息可以补充利息保障倍数。合并和母公司各自生成九模块结果。仅有单一可用组时自动采用，口径未标明的文件各自成组，须核对提示。多组未选时报告财务位置暂空。

案件详情和保存响应的 `modules.finance` 含 `status`、`report_scope`、`scopes`、`warnings`、`missing`、`unassigned` 和 `unbound_edits`。口径内的 `cells` 保留原始候选引用、自动值及采用值。用 `evidence_ids` 关联案件证据。取值依次考虑人工决定、范围可核对的经审计主表、企业报表。等位不同值留空，差异保留在 `risks`。金额以元计算，报告表格和编辑接口使用万元。缺项时保留可算指标、复核建议和资料局限。

以下请求选择母公司并修改指定期间的收入。单独切换口径可省略 `finance_edits`。清空与恢复分别用 `clear` 和 `reset`，两者均省略 `value`。同次请求中的 `changes` 属于切换前口径，同一事实重复提交返回 422。

```json
{
  "revision": 3,
  "report_scope": "母公司",
  "finance_edits": [
    {"scope":"母公司","period":"2025","statement":"利润表","label":"营业收入","operation":"set","value":"8200"}
  ]
}
```

[复算入口](app/agents/due_diligence/subagents/finance/nodes/analysis.py)供识别、草稿保存、读取与 Word 生成共用。仅识别和更新分析任务调用模型。人工调整后输入签名变化的解读标记失效，系统复算值和风险保持可见。部署前核对[案件格式和存量边界](../docs/database.md)。

### 税务子智能体

[税务子图](app/agents/due_diligence/subagents/tax/graph/graph.py)负责 M38 纳税申报资料中的增值税和企业所得税申报、M10 完税证明。M18 为增值税发票，继续走发票处理。材料在已授权的识别任务内读取。缺少分类结果时可根据明确的申报表或证明标题分派。人工指定主类优先。

- [表单提取](app/agents/due_diligence/subagents/tax/extraction/documents.py)按主体、表头和期间提取有原文位置的字段。金额以元为单位，使用 Decimal。申报已缴额只参与对照。缺失日期、疑似重复、币种不明、金额冲突或无法确认的申报版本保留核对提示。
- [缴退税归集](app/agents/due_diligence/subagents/tax/calculations/settlement.py)默认使用申请人、自担税种、实际入退库日期及净额。首次保存分析时固定默认年度为当时的上一自然年。可按材料年份切换，年度与默认值不同须确认。多主体汇总需复核代缴。无有效凭证时自动值留空。
- 案件详情的 `modules.tax` 返回汇总。相对案件路径的 `GET /review-items` 必传 `revision`，`kind` 支持 overview、vat、cit、payments、checks。页号从 1 开始，每页默认 25，最多 100。可传 JSON 编码的 `selection` 预览，含 `year`、`date_basis`（treasury 或 period）、`amount_basis`（net 或 gross）、`subject_ids` 和 `tax_kinds`。该查询复用案件所有权校验，不保存选择。
- `PATCH /draft` 的 `review_actions` 每次提交一个决定，含 `op`、`field`（上年纳税额）、`selection` 和服务端返回的 `version`。资料完整使用 `tax.select`，缺项采用需使用 `tax.confirm_partial`。服务端验证修订和依据并重算，失效返回 `DUE_DILIGENCE_STALE`。人工金额和自动值分开保存。
- 生成 Word 和草稿共用投影。金额自带元，披露统计范围和缺项，保留手填内容。点击更新分析时仅将限定的指标和口径发给评价模型，无法验证的数字不写入评价。申报与财报不可比时仅列值和原因。

### 银行流水子智能体

[银行流水子图](app/agents/due_diligence/subagents/bank_flow/graph/graph.py)接收 M11。识别任务先逐份提取，再按案件统一去重、核对互转和退款、归集经营收支。读取、复核及 Word 使用[同一计算入口](app/agents/due_diligence/subagents/bank_flow/nodes/analysis.py)。模型只能建议分类，金额、纳入状态和报告值由服务端核算。

- 当前处理人民币元，支持借贷列、收支列和带符号金额。优先使用人工分类。保留来源行和材料质量，账号不全、同号冲突、明细断行等情况提示复核。对公账户默认限申请企业。个人账户先登记关系和授权，逐笔或批量确认后才计入经营收支。
- 案件详情返回 `modules.bank_flow`。相对案件路径的 `POST /review-items` 在请求体传 `kind=transactions`、`revision`，可传 `account_id`、`state`、`direction`、`start`、`end`、绝对金额下上限 `minimum` 和 `maximum`、关键词 `search`。页号 `page` 从 1 开始，`size` 默认 25，最多 100。返回当前修订、总数、页码、页长和脱敏明细。搜索词不进 URL。
- `PATCH /draft` 每次提交一个 `review_actions` 决定。[请求模型](app/schemas/due_diligence.py)中 `bank_flow.select_accounts` 保存账户范围、我行账户、个人授权说明和流量口径。`bank_flow.classify` 按明确的 1 至 500 个交易 ID 纳入、排除或撤销。`bank_flow.link` 关联互转、退款或解除关联，退款以退款行为 source、原交易为 target。跨账户互转要求等额反向，退款累计不超过原额。交易操作需要原因。旧修订返回 409，批次中任一笔非法则整批拒绝。
- [报告投影](app/agents/due_diligence/subagents/bank_flow/calculations/report.py)按首次持久化基准日之前的完整自然月统计。近 12 个月齐全才勾选已提供流水，固定公账栏使用同期有完整依据的共同月份，日均余额还需期初依据和连续余额。近 6 个月齐全、待核交易处理后按选定口径填流量。含个人账户限经营净回款。我行账户需明确指定。手填保留，依据变化后提示复核。

### 经营分析子智能体

[经营子图](app/agents/due_diligence/subagents/business/graph/graph.py)接收购销合同 M01、增值税发票 M18、经营发票 M69、开票明细 M16。逐份材料保留原件位置。案件核验在银行流水归集之后执行，使用本次修订的有效经营收付款。合同和票据可以独立核对。读取、保存、草稿和导出复用[同一计算入口](app/agents/due_diligence/subagents/business/nodes/analysis.py)。

- 合同需要编号、供需双方及可识别的主体角色。仅有甲乙方顺序时提示核对。金额统一为人民币元，缺少总额或含税约定时保留已知发生额，相关进度留空。购销方向分开，开票和收付款独立占用余额。未经证实的交付条件或付款节点不产生逾期结论。
- 票据按销方和票号归集，多来源保留原件位置。代码、日期、金额等有冲突时隔离。逐票表需提供号码、日期、销方、购方和金额。多商品行须有唯一明细行号、行金额与税额、可勾稽的整票价税合计。红字凭原票号回溯同一销购双方，扣减一次。缺少原票关联的红字单列待核。来源金额优先使用价税合计，只有不含税金额的发票单列。仅有价税合计且缺少不含税额与税额时保留原值，待补充同票资料后再纳入。排名按原票日期归集冲红后的净额。
- 交易双方、编号、方向及口径明确且无冲突时自动分配。个人交易、代收付、预收付、图像来源或多合同歧义须人工确认。含逐项合同编号与金额的结算摘要只有合计与可分配金额一致时才自动拆分。已失效的人工关系退出合计，历史保留供核对。分配不修改原交易金额与经营归属。
- 案件 `modules.business` 返回摘要。相对案件路径 `POST /review-items` 传 `revision`，`kind` 可取 `contracts`、`invoices`、`allocations`、`invalid`。支持 `page`、`size`（最多 100）、`search`。按合同查看来源用 `contract_id`，按来源找可分配合同用 `source_id`，仅查尚有余额的来源用 `unassigned`。跨专业对照在主流程完成，未对齐的口径并列展示。
- `PATCH /draft` 按同一案件修订提交一条 `review_actions`。`business.allocate` 传 `source_kind`（invoice 或 transaction）、`source_id`、`source_version`（查询返回的依据签名）、`reason`、完整的 `allocations` 数组。每项含 `contract_id` 与正数金额字符串 `amount_yuan`，最多两位小数。空数组表示明确不分配，自动分配也可撤销。可选 `evidence_ids` 限当前来源及目标合同。事务内重查来源和合同，超额整组拒绝。排名操作 `business.rank` 指定 `basis`（invoice、transaction 或 contract）与 `year`（空字符串表示全部期间）。默认按所提供期间的不含税净开票额排名。
- Word 沿用原模板。主要产品、主要上下游、前五大客户活跃月份和销售收入核验摘要按已提供资料填入。人工内容优先，依据变化提示复核。

### 基础尽调与交叉校验

`basic_diligence` 处理营业执照 M03、公司章程 M04、实控人身份证 M05、授信申请与审批材料 M31、司法及公共风险查询 M49。只凭有效证件和独立的控制关系依据核实角色，征信仍需独立授权。明确标为身份证时，原图只走本地识别，文字按通用字段提取流程处理。基础摘要与证据清单隐藏完整证件号码。查看原件和报告遵循案件权限。

`cross_validation` 在财务、税务、流水、经营及征信结果生成后执行 A 至 F 六类 30 条规则。多期间与多合同可产生多条明细。B01 必须有同一主体和完整年度，调查人明确确认收入与不含税销售范围后才计算差额。B02、B03、B04、C01、C02 等覆盖或定义未齐的指标并列显示。点击更新 AI 分析时，两模块共用一次候选问题排序请求，模型只从候选核实问题中选择引用，服务端校验后展示优先建议。模型失败不阻断复核和导出。

- `POST /review-items` 使用案件修订 `revision`、`page`、`size` 和 `kind`。基础查询支持 `basic_shareholders`、`basic_identities`、`basic_judicial`、`basic_evidence`。`validation_items` 支持 `category`、`period`、`status`、`review` 筛选。`validation_evidence` 需传事项 `id`。
- `PATCH /draft` 单次只提交一个 `review_actions` 动作。提供 `op`、`id`、`version` 及 `reason`。基础核实使用 `basic.confirm_field`、`basic.correct_field`、`basic.bind_role`、`basic.review_judicial`，选择 `evidence_id`，更正时提供 `value`。撤销用 `basic.reset`。交叉复核支持 `validation.confirm`、`validation.request_material`、`validation.not_applicable`、`validation.reopen`。仅可比的 B01 可随确认传 `aligned=true`。补件意见只保存到本案。
- LangGraph 使用既有 `StateGraph` 和 `compile(checkpointer=False)`，随主图运行。读取、保存和导出均从当前原件和复核决定重新投影，不调用模型，不增加表、依赖或材料上传入口。

### 尽调实现与验证依据

已核对安装包源码（以下路径相对虚拟环境 site-packages）。不新增依赖。

| 能力 | 采用的本地实现 | 项目负责的部分 |
| --- | --- | --- |
| 任务编排 | LangGraph 1.2.12，`langgraph/graph/state.py` 的 StateGraph.add_node 和 add_edge | 将调查分析接到复核节点之后，案件事务统一发布 |
| 文本和图片消息 | langchain-openai 1.6.6，`langchain_openai/chat_models/base.py` 的 image_url、with_structured_output；Pydantic 2.13.5 的 model_validate | 按能力选择页面，检查原文与引用，视觉结果单独人工核验 |
| 文档读取 | pypdfium2 5.15.2 的 `_helpers/textpage.py` 与 `_helpers/page.py`，get_text_bounded、render；Pillow 13.0.0 的 thumbnail 与 save；RapidOCR 3.10.0 | 保留原生文本层，扫描页在限时子进程内渲染，直接传送指定页的临时 JPEG 或执行本地 OCR |
| 表格和报告 | openpyxl 3.1.5 的 load_workbook 与 iter_rows；python-docx 1.2.0 的 Document、Table、Paragraph、add_picture | 遍历合并单元格和子表。跨 run 占位符需按 XML 文本范围替换以保留相邻样式，测试核对全部 336 个位置 |
| 复算与核验 | Python 3.12 的 decimal.Decimal、localcontext 和 datetime.date | 原始口径、配对、去重、逐期指标和证据保留由业务函数处理。模型仅引用编号，无法采用模型输出作为计算的替代值 |

验证范围与业务验收见[质量门禁](../docs/ai-coding/quality-gates.md#授信尽调验收)。
