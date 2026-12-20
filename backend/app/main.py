"""FastAPI 应用创建与依赖生命周期管理。"""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents import build_agent_registry
from app.api.admin.router import router as admin_router
from app.api.client.conversation_access import authorize_client_request
from app.api.client.document_uploads import install_document_upload_limit
from app.api.client.router import router as client_router
from app.api.client.users import AvatarUploadMiddleware
from app.api.health import router as health_router
from app.api.identity.auth import router as auth_router
from app.api.identity.guard import install_auth_guard
from app.core.config import Settings, get_settings
from app.core.errors import AppError, install_error_handlers
from app.core.logging import configure_logging, install_request_logging, maintain_log_files
from app.core.observability import NullObserver
from app.infrastructure.agent_operations_store import AgentOperationsStore
from app.infrastructure.conversation.active_runs import ActiveRunRegistry
from app.infrastructure.conversation.checkpoints import CheckpointResources
from app.infrastructure.conversation.postgres_store import PostgresConversationStore
from app.infrastructure.database import Database
from app.infrastructure.documents.local_file_store import LocalFileStore
from app.infrastructure.identity.auth_limits import AuthAttemptLimiter
from app.infrastructure.identity.avatar_store import AvatarStore
from app.infrastructure.identity.directory_sync_store import DirectorySyncStore
from app.infrastructure.identity.passwords import PasswordHasher
from app.infrastructure.identity.postgres_store import IdentityStore
from app.infrastructure.langfuse.client import create_observer, shutdown_observer
from app.infrastructure.langfuse.prompts import LangfusePromptResolver
from app.infrastructure.llm.chat_model import model_quota_error
from app.infrastructure.pandoc import PandocRunner
from app.infrastructure.ragflow.client import RagFlowClient
from app.nodes.llm.prompts import PromptResolver
from app.runtime.agent_runtime import AgentRegistry, AgentRuntime
from app.services.admin.access_service import AdminAccessService
from app.services.admin.agent_service import AdminAgentService
from app.services.admin.monitoring_service import AdminMonitoringService
from app.services.admin.user_service import AdminUserService
from app.services.admin.user_sync_service import UserSyncService
from app.services.client.agent_catalog_service import AgentCatalogService
from app.services.client.conversation_service import ConversationService
from app.services.client.document_export_service import DocumentExportService
from app.services.client.due_diligence_material_service import DueDiligenceMaterialService
from app.services.client.due_diligence_report_service import DueDiligenceReportService
from app.services.client.due_diligence_service import DueDiligenceService
from app.services.client.profile_service import ProfileService
from app.services.client.review_service import ReviewService
from app.services.identity.auth_service import AuthService
from app.services.identity.avatar_service import AvatarService
from app.services.llm_service import create_llm_service


def create_app(settings: Settings | None = None) -> FastAPI:
    """创建配置完成的 FastAPI 应用。"""
    app_settings = settings or get_settings()
    log_file = configure_logging(app_settings)

    def clear_app_resources(app: FastAPI) -> None:
        app.state.database = None
        app.state.identity_store = None
        app.state.admin_access_service = None
        app.state.agent_admin_service = None
        app.state.monitoring_service = None
        app.state.user_sync_service = None
        app.state.agent_runtime = None
        app.state.review_service = None
        app.state.document_export_service = None
        app.state.conversation_service = None
        app.state.due_diligence_service = None
        app.state.agent_catalog_service = None
        app.state.auth_service = None
        app.state.profile_service = None
        app.state.admin_user_service = None
        app.state.avatar_service = None
        app.state.observer = NullObserver()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        async with (
            AsyncExitStack() as resources,
            AsyncExitStack() as network,
            AsyncExitStack() as workloads,
        ):
            resources.callback(clear_app_resources, app)
            observer = create_observer(app_settings)
            resources.push_async_callback(shutdown_observer, observer)
            app.state.observer = observer
            resolver = (
                LangfusePromptResolver(
                    observer.client,
                    label=app_settings.langfuse_prompt_label,
                    cache_ttl_seconds=app_settings.langfuse_prompt_cache_ttl_seconds,
                )
                if app_settings.langfuse_prompts_enabled and hasattr(observer, "client")
                else PromptResolver()
            )

            @asynccontextmanager
            async def execution_scope(context):
                try:
                    async with resolver.session():
                        yield
                except Exception as exc:
                    quota_error = model_quota_error(exc)
                    if quota_error is not None:
                        raise quota_error from None
                    raise

            database = Database(app_settings)
            resources.push_async_callback(database.aclose)
            identities = IdentityStore(database)
            app.state.identity_store = identities
            app.state.admin_access_service = AdminAccessService(identities)
            agent_operations = AgentOperationsStore(database)
            app.state.agent_admin_service = AdminAgentService(
                agent_operations, identities, lambda: app.state.agent_runtime,
            )
            app.state.monitoring_service = AdminMonitoringService(
                agent_operations, observer_configured=app_settings.langfuse_enabled,
            )
            passwords = PasswordHasher(
                concurrency=app_settings.auth_hash_concurrency,
                queue_size=app_settings.auth_hash_queue_size,
                queue_timeout=app_settings.auth_hash_queue_timeout_seconds,
            )
            resources.push_async_callback(passwords.aclose)
            app.state.user_sync_service = UserSyncService(
                DirectorySyncStore(database), identities, passwords,
            )
            auth = AuthService(app_settings, identities, passwords, AuthAttemptLimiter(
                window=app_settings.auth_login_window_seconds,
                ip_failures=app_settings.auth_login_ip_failures,
                account_failures=app_settings.auth_login_account_failures,
                registration_window=app_settings.auth_registration_window_seconds,
                registration_attempts=app_settings.auth_registration_ip_attempts,
                max_keys=app_settings.auth_attempt_max_keys,
            ))
            app.state.auth_service = auth
            app.state.profile_service = ProfileService(identities)
            app.state.admin_user_service = AdminUserService(identities, passwords)
            avatar_service = AvatarService(identities, AvatarStore(app_settings.avatars_root))
            resources.push_async_callback(avatar_service.aclose)
            app.state.avatar_service = avatar_service
            conversation_store = PostgresConversationStore(database)
            checkpoints = CheckpointResources(database.settings, schema=database.schema)
            resources.push_async_callback(checkpoints.aclose)
            files = LocalFileStore(app_settings.documents_root)
            pandoc = PandocRunner(app_settings)
            conversation_service = ConversationService(
                app_settings,
                None,
                store=conversation_store,
                checkpoints=checkpoints,
                active_runs=ActiveRunRegistry(max_bytes=app_settings.conversation_transient_max_bytes),
                observer=observer,
                files=files,
                pandoc=pandoc,
            )
            workloads.push_async_callback(conversation_service.aclose)
            database.on_unavailable = conversation_service.storage_unavailable
            app.state.conversation_service = conversation_service
            material_service = DueDiligenceMaterialService(conversation_store.diligence, files)
            conversation_service.attach_diligence_materials(material_service)
            app.state.due_diligence_materials = material_service
            template_root = app_settings.due_diligence_template_dir or (
                Path(__file__).resolve().parents[1] / "data/due-diligence/bank-forms"
            )
            app.state.due_diligence_reports = DueDiligenceReportService(
                conversation_store.diligence,
                files,
                template_root=template_root,
                operation=conversation_service.operation,
            )
            app.state.due_diligence_service = DueDiligenceService(
                conversation_store.diligence,
                conversation_service,
                app.state.due_diligence_reports,
            )
            app.state.agent_catalog_service = AgentCatalogService(agent_operations.list_agents)
            export_service = DocumentExportService(app_settings, pandoc)
            resources.push_async_callback(export_service.aclose)
            app.state.document_export_service = export_service

            await database.initialize()
            app.state.database = database
            await conversation_store.assert_schema()
            await auth.initialize()
            await checkpoints.open()
            await checkpoints.assert_ready()
            # 删除凭据预检先于会写入业务库的中断恢复。
            await asyncio.to_thread(files.list_deletion_intents)
            await conversation_store.recover_interrupted()
            await agent_operations.recover_interrupted()
            await conversation_service.recover_deletions()
            await export_service.initialize()

            if not app_settings.readiness_issues():
                # 进入后发生启动异常，退出栈也会关闭客户端。
                client = await network.enter_async_context(httpx.AsyncClient(
                    timeout=httpx.Timeout(60.0, connect=5.0),
                ))
                model = create_llm_service(app_settings)
                options = app_settings.model_options()
                models = {
                    entry.id: (
                        model if entry.id == options[0].id
                        else create_llm_service(app_settings.model_settings(entry))
                    )
                    for entry in options
                }
                review_models = {entry.id for entry in options if entry.review}
                default_model_id = options[0].id

                def resolve_model(model_id: str | None, agent_id: str):
                    if model_id is None:
                        model_id = default_model_id
                    selected = models.get(model_id)
                    if selected is None or (
                        agent_id == "institution_review" and model_id not in review_models
                    ):
                        raise AppError(
                            "MODEL_SELECTION_INVALID", "所选模型不适用于本次任务，请重新选择", 422,
                        )
                    return model_id, selected

                rag_client = (
                    RagFlowClient(app_settings, client, observer=observer)
                    if not app_settings.ragflow_issues()
                    else None
                )
                registry = AgentRegistry()
                runtime = AgentRuntime(
                    registry, observer=observer, execution_scope_factory=execution_scope,
                    resolve_model=resolve_model, operations=agent_operations,
                )
                build_agent_registry(
                    model,
                    rag_client,
                    institution_review_concurrency=app_settings.institution_review_concurrency,
                    registry=registry,
                    invoke_agent=runtime.invoke,
                    checkpointer=checkpoints.saver,
                    conversation_max_review_chars=app_settings.max_review_chars,
                    conversation_knowledge_base_configured=not app_settings.ragflow_issues(),
                    observer=observer,
                    graph_config_factory=getattr(observer, "graph_config", None),
                )
                review_service = ReviewService(app_settings, runtime, observer=observer)
                workloads.push_async_callback(review_service.aclose)
                app.state.review_service = review_service
                conversation_service.runtime = runtime
                app.state.agent_runtime = runtime

            log_maintenance = asyncio.create_task(maintain_log_files(log_file))
            try:
                yield
            finally:
                log_maintenance.cancel()
                await asyncio.gather(log_maintenance, return_exceptions=True)

    app = FastAPI(
        title="智能体平台后端",
        description="基于 LangGraph 的制度审核与会话助手服务，支持同步审核和 SSE 会话运行。",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = app_settings
    clear_app_resources(app)
    app.add_middleware(AvatarUploadMiddleware, api_prefix=app_settings.api_prefix)
    install_document_upload_limit(
        app, api_prefix=app_settings.api_prefix, max_file_bytes=app_settings.max_upload_bytes,
    )
    install_auth_guard(app, authorize_request=authorize_client_request)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-CSRF-Token",
            "X-Auth-Session-ID",
        ],
    )
    install_request_logging(app)
    install_error_handlers(app)
    app.include_router(auth_router, prefix=app_settings.api_prefix)
    app.include_router(client_router, prefix=app_settings.api_prefix)
    app.include_router(admin_router, prefix=app_settings.api_prefix)
    app.include_router(health_router)
    return app
