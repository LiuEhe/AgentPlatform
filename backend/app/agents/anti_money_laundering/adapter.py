"""把反洗钱会话图接入共享运行时。"""

from collections.abc import Mapping

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agents.anti_money_laundering.graph.conversation import AmlConversationContext
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentContext, AgentEvent
from app.schemas.conversation_turn import (
    ConversationTurnInput,
    ConversationTurnResources,
    ConversationTurnResult,
    conversation_thread_id,
)

AML_AGENT_ID = "anti_money_laundering"
AML_AGENT_NAME = "反洗钱报告助手"


class AmlAgent:
    def __init__(
        self, graph: CompiledStateGraph, model: BaseChatModel, *, graph_config_factory=None,
    ):
        self._graph = graph
        self._model = model
        self._graph_config_factory = graph_config_factory

    async def invoke(
        self, payload: Mapping[str, object], context: AgentContext,
    ) -> ConversationTurnResult:
        try:
            turn = ConversationTurnInput.model_validate(payload)
        except ValueError as exc:
            raise AppError("INVALID_AGENT_INPUT", "反洗钱会话输入无效", 422) from exc
        resources = context.resources
        if (
            context.agent_id != AML_AGENT_ID or turn.agent_id != AML_AGENT_ID
            or not isinstance(resources, ConversationTurnResources)
        ):
            raise AppError("INVALID_AGENT_INPUT", "反洗钱会话归属或资源无效", 422)
        identity = {"thread_id": conversation_thread_id(turn.agent_id, turn.session_id)}
        base = dict(self._graph_config_factory(context) or {}) if self._graph_config_factory else {}
        shared = dict(base.get("configurable", {}))
        shared.pop("checkpoint_id", None)
        shared.update(identity)
        latest = {**base, "configurable": shared}
        config = latest
        if turn.checkpoint_id is not None:
            config = {**base, "configurable": {**shared, "checkpoint_id": turn.checkpoint_id}}
            accepted = await self._graph.aget_state(config)
            if (
                not accepted.values or accepted.next
                or accepted.config["configurable"].get("checkpoint_id") != turn.checkpoint_id
            ):
                raise AppError("STORAGE_UNAVAILABLE", "已确认的反洗钱状态不可用", 503)
        if context.on_event:
            context.on_event(AgentEvent("stage", "正在核对反洗钱指令和材料"))
        result = {}
        async for part in self._graph.astream(
            {"last_completed_run_id": None},
            config=config,
            context=AmlConversationContext(turn, resources, context.model or self._model),
            stream_mode=["values", "updates"], version="v2", durability="exit",
        ):
            if part["type"] == "values":
                result = part["data"]
            elif part["type"] == "updates" and context.on_event:
                if part["data"].get("prepare_turn", {}).get("selection"):
                    context.on_event(AgentEvent("stage", "正在核查流水和尽调证据"))
        final = await self._graph.aget_state(latest)
        if final.next or final.values.get("last_completed_run_id") != turn.run_id:
            raise AppError("STORAGE_UNAVAILABLE", "反洗钱会话状态尚未确认", 503)
        try:
            return ConversationTurnResult(
                reply=result["reply"], checkpoint_id=final.config["configurable"]["checkpoint_id"],
                assistant_message_id=turn.assistant_message_id,
                assistant_sequence=turn.assistant_sequence,
            )
        except (KeyError, ValueError) as exc:
            raise AppError("AGENT_OUTPUT_INVALID", "反洗钱会话结果无效", 502) from exc
