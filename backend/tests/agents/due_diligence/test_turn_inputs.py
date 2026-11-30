import asyncio
from datetime import date
from typing import TypedDict

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from app.agents import build_agent_registry
from app.agents.due_diligence.schemas import (
    DueDiligenceArguments,
    DueDiligenceClarification,
    DueDiligenceReport,
    PendingDueDiligence,
)
from app.agents.due_diligence.turn_inputs import prepare_due_diligence
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentRuntime
from app.schemas.conversation_turn import (
    ConversationTurnResources,
    MaterialReference,
    TurnDocument,
    conversation_thread_id,
)


@pytest.mark.parametrize("declaration", ("内部。", "公开，另一个附件是真实内部资料。"))
def test_due_diligence_trial_gate_precedes_reader_and_model(
    fake_model_factory,
    turn_factory,
    declaration,
):
    model = fake_model_factory()
    registry = build_agent_registry(model, checkpointer=InMemorySaver())
    docs = (TurnDocument(id="doc", filename="private.pdf", markdown="PRIVATE"),)
    calls = []

    async def read(refs):
        calls.append(refs)
        raise AssertionError("未获准读取")

    turn = turn_factory(
        agent_id="due_diligence", content="发起尽调。请分析附件。材料类别：" + declaration,
        documents=docs,
    )
    result = asyncio.run(
        AgentRuntime(registry).invoke(
            turn.agent_id,
            turn.model_dump(),
            resources=ConversationTurnResources(read),
        )
    ).output
    assert result.child_call is None
    assert "公开" in result.reply
    assert calls == model.calls == []


def test_due_diligence_does_not_invent_legal_name(fake_model_factory, turn_factory):
    async def answer(_schema, _messages):
        return {
            "entity": "测试股份有限公司",
            "jurisdiction": "中国",
            "purpose": "初筛",
            "as_of": "2026-05-01",
            "timezone": "Asia/Shanghai",
        }

    async def read(_refs):
        raise AssertionError("法定主体尚未提供")

    model = fake_model_factory(answer)
    registry = build_agent_registry(model, checkpointer=InMemorySaver())
    docs = (TurnDocument(id="doc", filename="annual.pdf", markdown="公开"),)
    turn = turn_factory(
        agent_id="due_diligence", content="发起尽调。调查测试。材料类别：公开。", documents=docs,
    )
    outcome = asyncio.run(
        AgentRuntime(registry).invoke(
            turn.agent_id,
            turn.model_dump(),
            resources=ConversationTurnResources(read),
        )
    ).output
    assert "企业法定名称" in outcome.reply
    assert outcome.child_call is None


def test_replacement_attachment_does_not_inherit_old_date(fake_model_factory, turn_factory):
    async def answer(_schema, _messages):
        return {}

    old = MaterialReference(kind="document", id="old")
    pending = PendingDueDiligence(
        arguments=DueDiligenceArguments(
            entity="示例股份有限公司",
            jurisdiction="中国",
            purpose="初筛",
            as_of=date(2026, 4, 1),
            timezone="Asia/Shanghai",
        ),
        refs=(old,),
        category="public",
        confirmed_available_dates={"old": date(2026, 3, 31)},
    )
    new = TurnDocument(id="new", filename="annual.pdf", markdown="公开")
    turn = turn_factory(
        agent_id="due_diligence", content="补充尽调。材料类别：公开。", documents=(new,),
    )
    model = fake_model_factory(answer)
    action = asyncio.run(prepare_due_diligence(model, turn.message, turn.material_catalog, pending))
    assert action.prepared.refs == (MaterialReference(kind="document", id="new"),)
    assert action.prepared.available_dates == {}
    assert len(model.calls) == 1

    correction = turn_factory(
        agent_id="due_diligence",
        content="补充尽调。上次声明有误，这是真实内部资料。",
        documents=(new,),
    )
    blocked = asyncio.run(
        prepare_due_diligence(
            model,
            correction.message,
            correction.material_catalog,
            action.pending,
        )
    )
    assert blocked.prepared is None
    assert len(model.calls) == 1


def test_due_diligence_clarification_round_commits_only_pending(
    monkeypatch, fake_model_factory, turn_factory,
):
    from conftest import turn_resources

    docs = (TurnDocument(id="doc", filename="annual.pdf", markdown="## 第 1 页"),)
    calls = []

    async def model_answer(schema, _messages):
        assert schema.__name__ == "DueDiligenceArguments"
        return {
            "entity": "测试股份有限公司",
            "jurisdiction": "中国",
            "purpose": "初筛",
            "as_of": "2026-05-01",
            "timezone": "Asia/Shanghai",
        }

    class ReportGraph:
        async def ainvoke(self, state, *, context):
            assert context.model is model
            request = state["request"]
            assert request.materials[0].id == "doc"
            calls.append(request)
            outcome = (
                DueDiligenceClarification(question="请确认证券代码。")
                if len(calls) == 1
                else DueDiligenceReport(markdown="# 尽职调查初筛底稿")
            )
            return {"outcome": outcome}

    async def child(*_args, **_kwargs):
        raise AssertionError("尽调会话不能经由子智能体调用")

    model = fake_model_factory(model_answer)
    monkeypatch.setattr("app.agents.due_diligence.build_due_diligence_graph", ReportGraph)
    saver = InMemorySaver()
    default_model = fake_model_factory()
    registry = build_agent_registry(default_model, checkpointer=saver, invoke_agent=child)
    runtime = AgentRuntime(registry, resolve_model=lambda model_id, _: (model_id, model))

    async def scenario():
        turn = turn_factory(
            agent_id="due_diligence",
            content="发起尽调。调查测试股份有限公司。本轮附件均为交易所公开披露。",
            documents=docs,
        )
        first = (
            await runtime.invoke(
                turn.agent_id,
                turn.model_dump(),
                resources=turn_resources(turn, docs),
                model_id="selected",
            )
        ).output
        assert first.child_call is None and first.reply == "请确认证券代码。"
        followup = turn_factory(
            agent_id="due_diligence",
            content="补充尽调。确认证券代码。",
            session_id=turn.session_id,
            checkpoint_id=first.checkpoint_id,
            sequence=3,
        ).model_copy(update={"material_catalog": turn.material_catalog})
        second = (
            await runtime.invoke(
                followup.agent_id,
                followup.model_dump(),
                resources=turn_resources(followup, docs),
                model_id="selected",
            )
        ).output
        assert second.child_call is None
        assert second.reply == "# 尽职调查初筛底稿"
        saved = await saver.aget_tuple(
            {"configurable": {"thread_id": f"due_diligence:{turn.session_id}"}}
        )
        assert saved.checkpoint["channel_values"]["pending_scope"] is None
        assert "outcome" not in saved.checkpoint["channel_values"]
        assert "reply" not in saved.checkpoint["channel_values"]

    asyncio.run(scenario())
    assert len(calls) == 2
    assert default_model.calls == []


def test_due_diligence_requires_restart_for_legacy_pending_scope(
    fake_model_factory, turn_factory,
):
    class PreviousState(TypedDict):
        pending_due_diligence: dict[str, object]
        last_completed_run_id: str
        messages: list[str]

    async def unexpected_read(_refs):
        raise AssertionError("旧的调查范围不能续办")

    model = fake_model_factory()
    saver = InMemorySaver()
    registry = build_agent_registry(model, checkpointer=saver)
    docs = (TurnDocument(id="doc", filename="annual.pdf", markdown="公开资料"),)
    turn = turn_factory(
        agent_id="due_diligence", content="补充尽调。请检查调查信息。", documents=docs, sequence=3,
    )
    pending = PendingDueDiligence(
        arguments=DueDiligenceArguments(
            entity="示例股份有限公司", jurisdiction="中国", as_of=date(2026, 4, 1),
            timezone="Asia/Shanghai",
        ),
        refs=(MaterialReference(kind="document", id="doc"),),
        category="public",
    )
    previous = StateGraph(PreviousState)
    previous.add_node(
        "assemble_result",
        lambda _: {"last_completed_run_id": "old-run", "messages": ["请补充调查目的。"]},
    )
    previous.add_edge(START, "assemble_result")
    previous.add_edge("assemble_result", END)
    old_graph = previous.compile(checkpointer=saver)
    config = {"configurable": {"thread_id": conversation_thread_id(turn.agent_id, turn.session_id)}}

    async def scenario():
        await old_graph.ainvoke({"pending_due_diligence": pending.model_dump(mode="json")}, config)
        old = await old_graph.aget_state(config)
        checkpoint_id = old.config["configurable"]["checkpoint_id"]
        result = await AgentRuntime(registry).invoke(
            turn.agent_id, turn.model_dump() | {"checkpoint_id": checkpoint_id},
            resources=ConversationTurnResources(unexpected_read),
        )
        assert result.output.child_call is None
        assert result.output.reply == "请先用「发起尽调」开始调查。"
        assert result.output.checkpoint_id != checkpoint_id

    asyncio.run(scenario())
    assert model.calls == []


def test_registered_due_diligence_rejects_legacy_direct_input(fake_model_factory):
    model = fake_model_factory()
    registry = build_agent_registry(model, checkpointer=InMemorySaver())
    payload = {
        "entity": "示例股份有限公司",
        "jurisdiction": "中国",
        "purpose": "初筛",
        "as_of": "2026-04-01",
        "timezone": "Asia/Shanghai",
        "materials": [
            {"id": "doc", "title": "annual.pdf", "content": "公开资料", "category": "public"},
        ],
    }
    with pytest.raises(AppError) as failure:
        asyncio.run(AgentRuntime(registry).invoke("due_diligence", payload))
    assert failure.value.code == "INVALID_AGENT_INPUT"
    assert model.calls == []
