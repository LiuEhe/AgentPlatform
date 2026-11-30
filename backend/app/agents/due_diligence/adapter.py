"""将平台的尽调调用适配到专属业务图。"""

from collections.abc import Mapping

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agents.due_diligence.graph.state import DueDiligenceConversationContext
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentContext, AgentEvent
from app.schemas.conversation_turn import (
    ConversationTurnInput,
    ConversationTurnResources,
    ConversationTurnResult,
    conversation_thread_id,
)

DUE_DILIGENCE_AGENT_ID = "due_diligence"


class DueDiligenceAgent:
    def __init__(
        self,
        graph: CompiledStateGraph,
        model: BaseChatModel,
        *,
        graph_config_factory=None,
    ):
        self._graph = graph
        self._graph_config_factory = graph_config_factory
        self._model = model

    async def invoke(
        self, payload: Mapping[str, object], context: AgentContext
    ) -> ConversationTurnResult:
        try:
            turn = ConversationTurnInput.model_validate(payload)
        except ValueError as exc:
            raise AppError("INVALID_AGENT_INPUT", "尽调会话输入无效", 422) from exc
        if context.agent_id != DUE_DILIGENCE_AGENT_ID or turn.agent_id != context.agent_id:
            raise AppError("INVALID_AGENT_INPUT", "尽调会话归属无效", 422)
        resources = context.resources
        if not isinstance(resources, ConversationTurnResources):
            raise AppError("INVALID_AGENT_INPUT", "尽调会话执行资源无效", 422)

        config = (
            dict(self._graph_config_factory(context) or {}) if self._graph_config_factory else {}
        )
        identity = {"thread_id": conversation_thread_id(turn.agent_id, turn.session_id)}
        configurable = dict(config.get("configurable", {}))
        configurable.pop("checkpoint_id", None)
        configurable.update(identity)
        config["configurable"] = configurable
        if turn.checkpoint_id is not None:
            configurable["checkpoint_id"] = turn.checkpoint_id
            accepted = await self._graph.aget_state(config)
            if (
                not accepted.values
                or accepted.next
                or accepted.config["configurable"].get("checkpoint_id") != turn.checkpoint_id
            ):
                raise AppError("STORAGE_UNAVAILABLE", "已确认尽调状态不可用，请检查存储", 503)

        if context.on_event:
            context.on_event(AgentEvent("stage", "正在确认尽调范围"))
        state = {}
        # The report graph inherits this mode and has no checkpointer of its own.
        async for part in self._graph.astream(
            {"last_completed_run_id": None},
            config=config,
            context=DueDiligenceConversationContext(
                turn, resources.read_materials, context.model or self._model,
            ),
            stream_mode=["values", "updates"], version="v2", durability="exit",
        ):
            if part["type"] == "values":
                state = part["data"]
            elif part["type"] == "updates" and context.on_event:
                prepared = part["data"].get("prepare")
                if prepared and prepared["action"].prepared:
                    context.on_event(AgentEvent("stage", "正在核查尽调材料"))

        final = await self._graph.aget_state(dict(config, configurable=identity))
        if final.next or final.values.get("last_completed_run_id") != turn.run_id:
            raise AppError("STORAGE_UNAVAILABLE", "本轮尽调状态尚未确认", 503)
        try:
            return ConversationTurnResult(
                reply=state["reply"],
                checkpoint_id=final.config["configurable"]["checkpoint_id"],
                assistant_message_id=turn.assistant_message_id,
                assistant_sequence=turn.assistant_sequence,
            )
        except (KeyError, ValueError) as exc:
            raise AppError("AGENT_OUTPUT_INVALID", "尽调会话结果无效", 502) from exc
