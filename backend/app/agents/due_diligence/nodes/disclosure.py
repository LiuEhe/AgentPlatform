"""Call the configured model without tracing or callbacks that carry material contents."""

import asyncio
import json
from contextvars import Context

from langchain_core.utils.function_calling import convert_to_openai_function
from langsmith import tracing_context


async def call_material_model(model, schema, instruction, payload):
    async def invoke():
        json_mode = getattr(model, "structured_output_method", None) == "json_mode"
        options = {"method": "json_mode"} if json_mode else {}
        system = instruction
        if json_mode:
            definition = convert_to_openai_function(schema)["parameters"]
            system += "\nJSON 字段定义：" + json.dumps(definition, ensure_ascii=False)
        with tracing_context(enabled=False):
            target = model.with_structured_output(schema, **options)
            return await target.ainvoke(
                [("system", system), ("human", payload)],
                config={"callbacks": [], "metadata": {}, "tags": []},
            )

    return await asyncio.create_task(invoke(), context=Context())