import asyncio
import json

import httpx
import pytest
from conftest import turn_resources
from langgraph.checkpoint.memory import InMemorySaver
from openai import AsyncOpenAI

from app.agents import build_agent_registry
from app.core.config import Settings
from app.core.errors import AppError
from app.core.observability import bind_observation_attributes
from app.infrastructure.llm.chat_model import build_chat_model
from app.runtime.agent_runtime import AgentRuntime
from app.schemas.conversation_turn import TurnDocument


@pytest.mark.parametrize("invalid_header", (False, True), ids=("report", "invalid-header"))
def test_bailian_omni_structured_extraction(turn_factory, caplog, invalid_header):
    entity = "合成测试企业有限公司"
    notice = "公司发布重大事项进展公告。"
    publication = "2026-04-01"
    document = TurnDocument(
        id="disclosure", filename="合成公告.pdf",
        markdown=f"## 第 2 页\n\n{entity}\n{publication}\n{notice}\n",
    )
    turn = turn_factory(
        agent_id="due_diligence", documents=(document,),
        content=f"发起尽调。\n企业法定名称：{entity}\n注册辖区：中国\n"
                "调查截止日：2026-05-01\n时区：Asia/Shanghai\n调查目的：初筛\n材料类别：合成",
    )
    responses = [
        {
            "entity": entity, "jurisdiction": "中国", "purpose": "初筛",
            "as_of": "2026-05-01", "timezone": "Asia/Shanghai",
        },
        {
            "entity": entity, "available_on": publication,
            "date_quote": publication, "role": "disclosure",
        },
        {"disclosures": [{"segment_id": "disclosure:1", "quote": notice}]},
    ]
    if invalid_header:
        responses[1]["available_on"] = "invalid-fixture-date"
    requests = []

    async def respond(request):
        payload = json.loads(request.content)
        call = len(requests)
        requests.append(payload)
        assert request.url.path.endswith("/chat/completions")
        if call and payload["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={
                "error": {"code": "invalid_parameter", "message": "unsupported JSON Schema"},
            })
        message = {"role": "assistant", "content": json.dumps(responses[call], ensure_ascii=False)}
        return httpx.Response(200, json={
            "id": f"fixture-{call}", "object": "chat.completion", "created": 1,
            "model": payload["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        })

    async def invoke():
        settings = Settings(
            _env_file=None, llm_model="qwen3.8-omni-flash", llm_api_key="test-key",
            llm_base_url="https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        )
        model = build_chat_model(settings)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
            sdk = AsyncOpenAI(
                api_key="test-key", base_url=settings.llm_base_url, http_client=transport,
            )
            model.root_async_client = sdk
            model.async_client = sdk.chat.completions
            registry = build_agent_registry(model, checkpointer=InMemorySaver())
            return (await AgentRuntime(registry).invoke(
                turn.agent_id, turn.model_dump(), resources=turn_resources(turn, (document,)),
            )).output

    if invalid_header:
        with (
            bind_observation_attributes({"run_id": turn.run_id}),
            pytest.raises(AppError) as failure,
        ):
            asyncio.run(invoke())
        assert failure.value.code == "MODEL_ERROR"
        assert "尽调材料信息提取失败" in failure.value.message
        assert "due_diligence_material_header" in caplog.text
        assert "OutputParserException" in caplog.text and turn.run_id in caplog.text
        assert "invalid-fixture-date" not in caplog.text and notice not in caplog.text
    else:
        report = asyncio.run(invoke()).reply
        assert "尽职调查初筛底稿" in report
        assert "证据索引" in report
        assert notice in report and "第 2 页" in report
    fields = ('"timezone"', '"date_quote"') if invalid_header else (
        '"timezone"', '"date_quote"', '"segment_id"',
    )
    for payload, field in zip(requests, fields, strict=True):
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["reasoning_effort"] == "none"
        assert payload["messages"][0]["role"] == "system"
        assert field in payload["messages"][0]["content"]
        assert "JSON" in payload["messages"][0]["content"]
