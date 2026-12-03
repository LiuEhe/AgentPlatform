"""通过注册表按标识分发智能体调用。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from contextlib import nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol
from uuid import UUID, uuid4

from app.core.errors import AppError
from app.core.observability import NullObserver, observation_attributes
from app.schemas.agent import AgentInvocation, InvocationEntry, InvocationStatus

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

logger = logging.getLogger(__name__)
_MONITORING_TIMEOUT_SECONDS = 0.5
_parent_invocation: ContextVar[UUID | None] = ContextVar("parent_agent_invocation", default=None)


@dataclass(frozen=True)
class AgentEvent:
    """执行期间可公开的文本增量或阶段，不携带传输层或业务存储。"""

    kind: Literal["text_delta", "stage"]
    text: str


AgentEventSink = Callable[[AgentEvent], None]


@dataclass(frozen=True)
class AgentContext:
    """一次智能体调用的通用上下文。"""

    invocation_id: str
    agent_id: str
    on_event: AgentEventSink | None = None
    resources: object | None = None
    model_id: str | None = None
    model: BaseChatModel | None = None


@dataclass(frozen=True)
class AgentExecution:
    """一次智能体调用的统一执行结果。"""

    invocation_id: str
    agent_id: str
    output: object


class AgentInvoker(Protocol):
    def __call__(
        self, agent_id: str, payload: Mapping[str, object], *, model_id: str | None = None,
    ) -> Awaitable[AgentExecution]: ...


class AgentAdapter(Protocol):
    """定义智能体适配器的统一调用协议。"""

    async def invoke(
        self,
        payload: Mapping[str, object],
        context: AgentContext,
    ) -> object: ...


class AgentOperations(Protocol):
    async def require_enabled(self, agent_id: str) -> None: ...

    async def begin(self, invocation: AgentInvocation) -> None: ...

    async def finish(
        self, invocation_id: UUID, status: InvocationStatus, error_code: str | None,
    ) -> None: ...


class AgentRegistry:
    """管理可由平台运行时调用的智能体适配器。"""

    def __init__(self) -> None:
        self._agents: dict[str, AgentAdapter] = {}

    def register(self, agent_id: str, agent: AgentAdapter) -> None:
        """注册一个智能体适配器。"""
        if not agent_id.strip():
            raise AppError("INVALID_AGENT_ID", "智能体标识不能为空", 500)
        if agent_id in self._agents:
            raise AppError("DUPLICATE_AGENT_ID", "智能体标识重复注册", 500)
        self._agents[agent_id] = agent

    def resolve(self, agent_id: str) -> AgentAdapter:
        """根据智能体标识获取适配器。"""
        agent = self._agents.get(agent_id)
        if agent is None:
            raise AppError("AGENT_NOT_FOUND", "请求的智能体未注册", 404)
        return agent

    def is_registered(self, agent_id: str) -> bool:
        return agent_id in self._agents


class AgentRuntime:
    """统一负责智能体分发、准入与调用监控。"""

    def __init__(
        self, registry: AgentRegistry, *, observer=None, execution_scope_factory=None,
        resolve_model: Callable[[str | None, str], tuple[str, BaseChatModel]] | None = None,
        operations: AgentOperations | None = None,
    ):
        self._registry = registry
        self._observer = observer or NullObserver()
        self._execution_scope_factory = execution_scope_factory
        self._resolve_model = resolve_model
        self._operations = operations

    def is_registered(self, agent_id: str) -> bool:
        return self._registry.is_registered(agent_id)

    async def require_enabled(self, agent_id: str) -> None:
        if self._operations is not None:
            await self._operations.require_enabled(agent_id)

    @staticmethod
    async def _record(operation: Awaitable[None], invocation_id: UUID) -> None:
        try:
            async with asyncio.timeout(_MONITORING_TIMEOUT_SECONDS):
                await operation
        except Exception as exc:
            logger.warning(
                "保存智能体调用状态失败 | 调用 ID=%s | 异常类型=%s",
                invocation_id, type(exc).__name__,
            )

    async def invoke(
        self,
        agent_id: str,
        payload: Mapping[str, object],
        *,
        on_event: AgentEventSink | None = None,
        resources: object | None = None,
        model_id: str | None = None,
    ) -> AgentExecution:
        """按智能体标识执行一次调用。"""
        invocation_id = uuid4()
        parent_id = _parent_invocation.get()
        operations = self._operations
        recording_started = False
        status: InvocationStatus = "failed"
        error_code = None
        try:
            agent = self._registry.resolve(agent_id)
            await self.require_enabled(agent_id)
            model = None
            if self._resolve_model is not None:
                model_id, model = self._resolve_model(model_id, agent_id)
            elif model_id is not None:
                raise AppError("MODEL_SELECTION_INVALID", "所选模型不可用，请重新选择", 422)
            context = AgentContext(
                str(invocation_id), agent_id, on_event, resources, model_id, model,
            )
            with self._observer.scope(
                agent_id,
                kind="agent",
                attributes={
                    "agent_id": agent_id,
                    "invocation_id": context.invocation_id,
                    **({"model_id": model_id} if model_id else {}),
                },
            ) as observation:
                if operations is not None:
                    attributes = observation_attributes.get()
                    session = attributes.get("session_id")
                    run = attributes.get("run_id")
                    entry: InvocationEntry = "child" if parent_id else (
                        "conversation" if session else "review"
                    )
                    invocation = AgentInvocation(
                        invocation_id, parent_id, UUID(session) if session else None,
                        UUID(run) if run else None, attributes.get("request_id") or None,
                        observation.trace_id, agent_id, model_id, entry,
                    )
                    recording_started = True
                    await self._record(operations.begin(invocation), invocation_id)
                token = _parent_invocation.set(invocation_id)
                try:
                    scope = (
                        self._execution_scope_factory(context)
                        if self._execution_scope_factory
                        else nullcontext()
                    )
                    async with scope:
                        output = await agent.invoke(payload, context)
                finally:
                    _parent_invocation.reset(token)
                observation.update(attributes={"status": "succeeded"})
            status = "succeeded"
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except AppError as exc:
            error_code = exc.code
            logger.debug(
                "Agent 执行失败 | Agent=%s | 调用 ID=%s | 错误码=%s",
                agent_id,
                invocation_id,
                exc.code,
            )
            raise
        except Exception as exc:
            error_code = "AGENT_EXECUTION_FAILED"
            logger.error(
                "Agent 执行异常 | Agent=%s | 调用 ID=%s | 异常类型=%s",
                agent_id,
                invocation_id,
                type(exc).__name__,
            )
            raise AppError(error_code, "智能体执行失败", 502) from exc
        finally:
            if recording_started:
                await self._record(
                    operations.finish(invocation_id, status, error_code), invocation_id,
                )

        logger.debug(
            "Agent 执行完成 | Agent=%s | 调用 ID=%s",
            agent_id,
            invocation_id,
        )
        return AgentExecution(
            invocation_id=context.invocation_id,
            agent_id=agent_id,
            output=output,
        )
