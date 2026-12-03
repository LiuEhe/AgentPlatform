import asyncio
from uuid import uuid4

import pytest

from app.core.errors import AppError
from app.core.observability import bind_observation_attributes
from app.runtime.agent_runtime import AgentRegistry, AgentRuntime


class AgentOperations:
    def __init__(self):
        self.disabled = set()
        self.records = {}

    async def require_enabled(self, agent_id):
        if agent_id in self.disabled:
            raise AppError("AGENT_DISABLED", "该智能体已停用", 409)

    async def begin(self, invocation):
        self.records[invocation.invocation_id] = {
            "invocation": invocation, "status": "running", "error_code": None,
        }

    async def finish(self, invocation_id, status, error_code):
        self.records[invocation_id].update(status=status, error_code=error_code)


def test_child_invocations_follow_parent_and_capture_only_metadata():
    async def scenario():
        operations = AgentOperations()
        registry = AgentRegistry()
        runtime = AgentRuntime(registry, operations=operations)
        session_id, run_id = uuid4(), uuid4()

        class Child:
            async def invoke(self, payload, context):
                assert payload["content"] == "private content"
                return "private result"

        class Parent:
            async def invoke(self, payload, context):
                return (await runtime.invoke("child", payload)).output

        registry.register("parent", Parent())
        registry.register("child", Child())
        with bind_observation_attributes({
            "session_id": str(session_id), "run_id": str(run_id), "request_id": "request-id",
        }):
            result = await runtime.invoke("parent", {"content": "private content"})
        parent, child = operations.records.values()
        assert str(parent["invocation"].invocation_id) == result.invocation_id
        assert parent["invocation"].entry == "conversation"
        assert child["invocation"].parent_invocation_id == parent["invocation"].invocation_id
        assert child["invocation"].entry == "child"
        assert child["invocation"].session_id == session_id
        assert child["invocation"].run_id == run_id
        assert child["invocation"].request_id == "request-id"
        assert child["status"] == parent["status"] == "succeeded"
        assert "private" not in repr(operations.records)

    asyncio.run(scenario())


def test_disabled_agent_fails_before_invoking_adapter():
    async def scenario():
        operations = AgentOperations()
        operations.disabled.add("disabled")
        registry = AgentRegistry()
        runtime = AgentRuntime(registry, operations=operations)

        class Adapter:
            async def invoke(self, payload, context):
                pytest.fail("a disabled agent ran")

        registry.register("disabled", Adapter())
        with pytest.raises(AppError) as rejected:
            await runtime.invoke("disabled", {})
        assert (rejected.value.code, rejected.value.status_code) == ("AGENT_DISABLED", 409)
        assert operations.records == {}

    asyncio.run(scenario())


def test_failed_child_and_parent_share_the_call_chain():
    async def scenario():
        operations = AgentOperations()
        registry = AgentRegistry()
        runtime = AgentRuntime(registry, operations=operations)

        class Child:
            async def invoke(self, payload, context):
                raise AppError("MODEL_ERROR", "模型调用失败", 502)

        class Parent:
            async def invoke(self, payload, context):
                return await runtime.invoke("child", payload)

        registry.register("parent", Parent())
        registry.register("child", Child())
        with pytest.raises(AppError, match="模型调用失败"):
            await runtime.invoke("parent", {})
        parent, child = operations.records.values()
        assert child["invocation"].parent_invocation_id == parent["invocation"].invocation_id
        assert parent["status"] == child["status"] == "failed"
        assert parent["error_code"] == child["error_code"] == "MODEL_ERROR"

    asyncio.run(scenario())


def test_monitoring_records_cancellation_and_preserves_it():
    async def scenario():
        operations = AgentOperations()
        registry = AgentRegistry()
        runtime = AgentRuntime(registry, operations=operations)
        entered = asyncio.Event()

        class Waiting:
            async def invoke(self, payload, context):
                entered.set()
                await asyncio.sleep(60)

        registry.register("waiting", Waiting())
        task = asyncio.create_task(runtime.invoke("waiting", {}))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        record, = operations.records.values()
        assert record["status"] == "cancelled"

    asyncio.run(scenario())


def test_monitoring_database_failure_preserves_agent_result():
    async def scenario():
        class UnavailableOperations(AgentOperations):
            async def begin(self, invocation):
                raise RuntimeError("private database error")

        registry = AgentRegistry()
        runtime = AgentRuntime(registry, operations=UnavailableOperations())

        class Adapter:
            async def invoke(self, payload, context):
                return "ok"

        registry.register("agent", Adapter())
        assert (await runtime.invoke("agent", {})).output == "ok"

    asyncio.run(scenario())
