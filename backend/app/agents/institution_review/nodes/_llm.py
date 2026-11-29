"""制度审核节点共享的结构化模型调用逻辑。"""

import logging

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, ValidationError

from app.core.errors import AppError
from app.core.observability import observation_attributes
from app.nodes.llm.prompts import PromptSpec, invoke_prompt

logger = logging.getLogger(__name__)


class ReviewOutputFormatError(AppError):
    def __init__(self) -> None:
        super().__init__("MODEL_ERROR", "模型服务返回格式无效", 502)


async def invoke_structured[OutputT: BaseModel](
    model: BaseChatModel,
    output_schema: type[OutputT],
    prompt: PromptSpec,
    content: str,
) -> OutputT:
    """以 Pydantic 模型约束模型输出，并避免记录制度原文。"""
    try:
        result = await invoke_prompt(
            model, prompt, {"content": content}, output_schema=output_schema,
        )
        return output_schema.model_validate(result)
    except (OutputParserException, ValidationError) as exc:
        validation = exc if isinstance(exc, ValidationError) else exc.__cause__
        field_path = "<root>"
        issue_types = type(exc).__name__
        if isinstance(validation, ValidationError):
            issues = validation.errors(
                include_input=False, include_context=False, include_url=False,
            )
            issue_types = ",".join(sorted({issue["type"] for issue in issues}))
            schema = output_schema.model_json_schema()
            declared_fields = {
                field for definition in (schema, *schema.get("$defs", {}).values())
                for field in definition.get("properties", {})
            }
            if issues and issues[0]["loc"]:
                field_path = ".".join(
                    str(part) if isinstance(part, int) or part in declared_fields else "?"
                    for part in issues[0]["loc"]
                )
        request_id = observation_attributes.get().get("request_id")
        logger.warning(
            "模型输出未通过格式校验 | 字段=%s | 校验类型=%s | 输出结构=%s%s",
            field_path, issue_types, output_schema.__name__,
            f" | 请求 ID={request_id}" if request_id else "",
        )
        # LangGraph logs the retry exception, so keep model output out of its traceback.
        raise ReviewOutputFormatError() from None
    except Exception as exc:
        logger.warning("模型服务调用失败 | 异常类型=%s", type(exc).__name__)
        raise AppError("MODEL_ERROR", "模型服务调用失败", 502) from exc


async def invoke_markdown(
    model: BaseChatModel,
    prompt: PromptSpec,
    content: str,
    *,
    source_label: str = "知识库",
) -> str:
    """调用模型生成 Markdown，并拒绝空或非文本结果。"""
    try:
        result = await invoke_prompt(
            model, prompt, {"content": content, "source_label": source_label},
        )
    except Exception as exc:
        logger.warning("模型服务调用失败 | 异常类型=%s", type(exc).__name__)
        raise AppError("MODEL_ERROR", "模型服务调用失败", 502) from exc

    value = getattr(result, "content", result)
    if isinstance(value, str):
        markdown = value.strip()
    elif isinstance(value, list):
        markdown = "\n".join(
            item["text"].strip()
            for item in value
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ).strip()
    else:
        markdown = ""

    if not markdown:
        raise AppError("MODEL_ERROR", "模型服务未返回有效 Markdown", 502)
    return markdown
