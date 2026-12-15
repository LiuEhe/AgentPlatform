"""将平台的尽调调用适配到专属业务图。"""

import asyncio
from collections.abc import Mapping

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph

from app.agents.due_diligence.graph.credit_workflow import CreditContext
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentContext, AgentEvent
from app.schemas.conversation_turn import (
    ConversationTurnInput,
    ConversationTurnResources,
    ConversationTurnResult,
    conversation_thread_id,
)
from app.schemas.due_diligence import AGENT_ID


class DueDiligenceAgent:
    def __init__(
        self,
        graph: CompiledStateGraph,
        model: BaseChatModel,
    ):
        self._graph = graph
        self._model = model
        self._model_slots = asyncio.Semaphore(2)

    async def invoke(
        self, payload: Mapping[str, object], context: AgentContext
    ) -> ConversationTurnResult:
        try:
            turn = ConversationTurnInput.model_validate(payload)
        except ValueError as exc:
            raise AppError("INVALID_AGENT_INPUT", "尽调会话输入无效", 422) from exc
        if context.agent_id != AGENT_ID or turn.agent_id != context.agent_id:
            raise AppError("INVALID_AGENT_INPUT", "尽调会话归属无效", 422)
        resources = context.resources
        if (
            not isinstance(resources, ConversationTurnResources)
            or resources.load_diligence is None
            or resources.parse_diligence is None
        ):
            raise AppError("INVALID_AGENT_INPUT", "尽调会话执行资源无效", 422)

        identity = {"thread_id": conversation_thread_id(turn.agent_id, turn.session_id)}
        configurable = dict(identity)
        config = {"configurable": configurable, "callbacks": []}
        if turn.checkpoint_id is not None:
            configurable["checkpoint_id"] = turn.checkpoint_id
            accepted = await self._graph.aget_state(config)
            if (
                not accepted.values
                or accepted.next
                or accepted.config["configurable"].get("checkpoint_id") != turn.checkpoint_id
            ):
                raise AppError("STORAGE_UNAVAILABLE", "已确认尽调状态不可用，请检查存储", 503)

        def stage(text):
            if context.on_event:
                context.on_event(AgentEvent("stage", text))

        stage("正在读取尽调案件")
        state = await self._graph.ainvoke(
            {"completed_run_id": None},
            config=config,
            context=CreditContext(
                resources, context.model or self._model, stage, turn.run_id, self._model_slots,
            ),
            durability="exit",
        )

        final = await self._graph.aget_state(dict(config, configurable=identity))
        if final.next or final.values.get("completed_run_id") != turn.run_id:
            raise AppError("STORAGE_UNAVAILABLE", "本轮尽调状态尚未确认", 503)
        try:
            return ConversationTurnResult(
                reply="本次核验已完成，请在工作台查看材料与审稿结果。",
                checkpoint_id=final.config["configurable"]["checkpoint_id"],
                assistant_message_id=turn.assistant_message_id,
                assistant_sequence=turn.assistant_sequence,
                diligence_result={"result": state["result"], "materials": state["changed"]},
            )
        except (KeyError, ValueError) as exc:
            raise AppError("AGENT_OUTPUT_INVALID", "尽调会话结果无效", 502) from exc
