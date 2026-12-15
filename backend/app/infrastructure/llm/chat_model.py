"""创建 LangChain 聊天模型客户端。"""

from typing import ClassVar, Literal
from urllib.parse import urlsplit

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI
from openai import APIStatusError

from app.core.config import Settings
from app.core.errors import AppError


class _BailianOmniChatOpenAI(ChatOpenAI):
    structured_output_method: ClassVar[Literal["json_mode"]] = "json_mode"


def model_quota_error(error: BaseException) -> AppError | None:
    """将模型网关的明确额度拒绝转换为可展示的错误。"""
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, APIStatusError) and cause.code == "insufficient_quota":
            return AppError("MODEL_ERROR", "模型网关额度不足，请检查额度后重新发送。", 502)
        cause = cause.__cause__
    return None


def build_chat_model(settings: Settings) -> BaseChatModel:
    """创建 OpenAI 兼容聊天模型，可连接官方服务或兼容网关。"""
    if settings.llm_provider != "openai_compatible":
        raise AppError("MODEL_NOT_CONFIGURED", "当前模型提供方暂不支持", 503)
    if not settings.llm_model or not settings.llm_api_key:
        raise AppError("MODEL_NOT_CONFIGURED", "模型名称或 API Key 未配置", 503)

    host = urlsplit(settings.llm_base_url or "").hostname or ""
    is_bailian_omni = settings.llm_model == "qwen3.8-omni-flash" and (
        host in {
            "dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com", "dashscope-us.aliyuncs.com",
        }
        or host.endswith(".maas.aliyuncs.com")
    )
    is_ollama = settings.llm_base_url == "http://127.0.0.1:11434/v1"
    model_type = _BailianOmniChatOpenAI if is_bailian_omni else ChatOpenAI
    return model_type(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
        reasoning_effort="none" if is_bailian_omni or is_ollama else None,
        extra_body=None if is_bailian_omni or is_ollama else {"enable_thinking": False},
    )
