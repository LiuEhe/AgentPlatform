"""公共 Prompt 解析会话、编译与模型调用；不包含 Agent 策略。"""

import asyncio
import json
import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_function
from langgraph.runtime import get_runtime

from app.core.observability import observation_attributes
from app.nodes.llm.context import ContextBudgetError

logger = logging.getLogger(__name__)
_active = ContextVar("prompt_resolver", default=None)
_session = ContextVar("prompt_session", default=None)


@dataclass(frozen=True)
class PromptSpec:
    name: str
    messages: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ResolvedPrompt:
    template: ChatPromptTemplate
    name: str
    version: int | None = None
    fallback: bool = True


class PromptResolver:
    @asynccontextmanager
    async def session(self, *, versions: Mapping[str, int] | None = None, strict=False):
        if _active.get() is self and _session.get() is not None:
            yield
            return
        active = _active.set(self)
        state = _session.set(({}, versions, strict))
        try:
            yield
        finally:
            cache, _, _ = _session.get()
            pending = [task for task in cache.values() if not task.done()]
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            _session.reset(state)
            _active.reset(active)

    async def resolve(self, spec: PromptSpec) -> ResolvedPrompt:
        state = _session.get() if _active.get() is self else None
        if state is None:
            return await self._resolve(spec, version=None, strict=False)
        cache, versions, strict = state
        if strict and (versions is None or spec.name not in versions):
            raise ValueError("PROMPT_VERSION_UNAVAILABLE")
        if spec.name not in cache:
            cache[spec.name] = asyncio.create_task(
                self._resolve(
                    spec,
                    version=versions.get(spec.name) if versions else None,
                    strict=strict,
                )
            )
        return await asyncio.shield(cache[spec.name])

    async def _resolve(self, spec, *, version, strict):
        if strict:
            raise ValueError("PROMPT_VERSION_UNAVAILABLE")
        template = ChatPromptTemplate.from_messages(spec.messages)
        template.metadata = {"prompt_name": spec.name, "fallback": True}
        return ResolvedPrompt(template=template, name=spec.name)


async def invoke_prompt(
    model, spec: PromptSpec, variables, *, output_schema=None, max_input_chars: int | None = None,
):
    try:
        context = get_runtime().context
    except RuntimeError:
        context = None
    selected_model = getattr(context, "model", None)
    if selected_model is not None:
        model = selected_model
    resolver = _active.get() or PromptResolver()
    resolved = await resolver.resolve(spec)

    async def call(prompt):
        messages = [
            ("human" if m.type == "human" else m.type, m.content) for m in prompt.to_messages()
        ]
        json_mode = output_schema is not None and (
            getattr(model, "structured_output_method", None) == "json_mode"
        )
        if json_mode:
            schema = convert_to_openai_function(output_schema)["parameters"]
            instruction = (
                "仅输出符合下列定义的 JSON 对象。未知字段按定义省略或置为 null，"
                "日期使用 YYYY-MM-DD。字段定义："
                + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
            )
            if messages and messages[0][0] == "system" and isinstance(messages[0][1], str):
                messages[0] = ("system", messages[0][1] + "\n\n" + instruction)
            else:
                messages.insert(0, ("system", instruction))
        if max_input_chars is not None and len(json.dumps(
            messages, ensure_ascii=False, separators=(",", ":"),
        )) > max_input_chars:
            raise ContextBudgetError("模型请求超过序列化预算")
        if output_schema is None:
            return await model.ainvoke(messages)
        try:
            options = {"method": "json_mode"} if json_mode else {}
            target = model.with_structured_output(output_schema, **options)
            return await target.ainvoke(messages)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            logger.warning(
                "结构化模型调用失败 | Prompt=%s | 运行 ID=%s | 异常类型=%s | 上游 HTTP=%s",
                spec.name, observation_attributes.get().get("run_id", "-"), type(exc).__name__,
                status if isinstance(status, int) else "-",
            )
            raise

    # 保留真实 Prompt Runnable，回调可将版本关联到其后代 generation。
    return await (resolved.template | RunnableLambda(call)).ainvoke(variables)
