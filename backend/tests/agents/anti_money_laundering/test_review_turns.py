import logging
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.anti_money_laundering.adapter import AmlAgent
from app.agents.anti_money_laundering.graph.conversation import build_aml_conversation_graph
from app.agents.anti_money_laundering.schemas import AmlOutcome
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentContext
from app.schemas.conversation_turn import ConversationTurnResources, TurnDocument, TurnMaterial

WORKSPACE = "anti_money_laundering"
START = (
    "发起反洗钱审核\n材料类别：合成\n账号：000100\n起始日期：2026-03-01\n"
    "截止日期：2026-03-31\n时区：Asia/Shanghai"
)
DOCUMENTS = (
    TurnDocument(id="ledger", filename="流水.xlsx", markdown="private raw ledger"),
    TurnDocument(id="diligence", filename="尽调.pdf", markdown="private raw diligence"),
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def aml_thread(turn_factory):
    replies = {}
    observed = []
    readbacks = []
    session = str(uuid4())
    saver = InMemorySaver()

    class Assessment:
        async def ainvoke(self, state, *, context):
            observed.append(state["request"])
            return {"outcome": AmlOutcome(verdict="suspected", markdown="# 草稿归档正文")}

    async def read_materials(refs):
        by_id = {doc.id: doc for doc in DOCUMENTS}
        return tuple(
            TurnMaterial(ref=ref, title=by_id[ref.id].filename, content=by_id[ref.id].markdown)
            for ref in refs
        )

    async def read_completed(run_id):
        readbacks.append(run_id)
        return replies[run_id]

    graph = build_aml_conversation_graph(Assessment(), checkpointer=saver)
    context = AgentContext(
        "invocation", WORKSPACE,
        resources=ConversationTurnResources(read_materials, read_completed),
    )
    agent = AmlAgent(graph, object())

    async def invoke(content, docs=(), previous=None):
        turn = turn_factory(
            agent_id=WORKSPACE, session_id=session, content=content, documents=docs,
            checkpoint_id=previous.checkpoint_id if previous else None,
        )
        result = await agent.invoke(turn.model_dump(), context)
        replies[turn.run_id] = result.reply
        return turn.run_id, result

    return invoke, graph, session, observed, readbacks


@pytest.mark.anyio
async def test_missing_materials_then_supplement(aml_thread):
    invoke, _, _, observed, _ = aml_thread
    _, old = await invoke(START)
    assert "待补" in old.reply and not observed
    new_id, new = await invoke("补充反洗钱审核", DOCUMENTS, old)
    assert new_id in new.reply and len(observed) == 1


@pytest.mark.anyio
async def test_return_and_replace_draft_rejects_stale_approval(aml_thread):
    invoke, _, _, _, readbacks = aml_thread
    draft_id, draft = await invoke(START, DOCUMENTS)
    _, returned = await invoke(
        f"退回反洗钱审核\n草稿运行ID：{draft_id}\n复核意见：补核交易背景", previous=draft,
    )
    assert "补核交易背景" in returned.reply
    new_id, replacement = await invoke("补充反洗钱审核", DOCUMENTS, returned)
    assert new_id != draft_id
    with pytest.raises(AppError, match="当前草稿"):
        await invoke(f"确认反洗钱审核\n草稿运行ID：{draft_id}", previous=replacement)
    assert not readbacks


@pytest.mark.anyio
async def test_confirm_uses_persisted_draft_and_no_model(aml_thread, caplog):
    invoke, graph, session, observed, readbacks = aml_thread
    draft_id, draft = await invoke(START, DOCUMENTS)
    with caplog.at_level(logging.INFO):
        run_id, result = await invoke(
            f"确认反洗钱审核\n草稿运行ID：{draft_id}\n复核意见：确认疑点", previous=draft,
        )
    assert "草稿归档正文" in result.reply and "确认疑点" in result.reply
    assert len(observed) == 1 and readbacks == [draft_id]
    snapshot = await graph.aget_state({"configurable": {"thread_id": f"{WORKSPACE}:{session}"}})
    assert snapshot.values["phase"] == "finalized"
    assert set(snapshot.values) <= {
        "phase", "scope", "selected_document_ids", "draft_run_id", "last_completed_run_id",
        "audit_message_id",
    }
    assert "private raw" not in str(snapshot.values)
    assert "反洗钱人工复核决定 | 动作=确认定稿" in caplog.text
    assert f"草稿运行 ID={draft_id} | 运行 ID={run_id}" in caplog.text
    assert "确认疑点" not in caplog.text


@pytest.mark.anyio
async def test_invalid_or_repeated_review_does_not_change_phase(aml_thread):
    invoke, _, _, _, readbacks = aml_thread
    draft_id, draft = await invoke(START, DOCUMENTS)
    with pytest.raises(AppError, match="当前草稿"):
        await invoke(f"确认反洗钱审核\n草稿运行ID：{uuid4()}", previous=draft)
    _, final = await invoke(f"确认反洗钱审核\n草稿运行ID：{draft_id}", previous=draft)
    with pytest.raises(AppError, match="当前草稿"):
        await invoke(f"确认反洗钱审核\n草稿运行ID：{draft_id}", previous=final)
    assert readbacks == [draft_id]
