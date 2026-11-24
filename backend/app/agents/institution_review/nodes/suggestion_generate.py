"""根据冲突和术语审查章节生成修改建议。"""

from langchain_core.language_models.chat_models import BaseChatModel

from app.agents.institution_review.graph.state import ReviewState
from app.agents.institution_review.nodes._llm import invoke_markdown
from app.agents.institution_review.prompts import REVIEW_INPUT_FORMATS, REVIEW_PROMPTS


def create_suggestion_node(model: BaseChatModel):
    """创建第四部分修改建议报告节点。"""

    async def generate(state: ReviewState) -> dict[str, str]:
        body = await invoke_markdown(
            model,
            REVIEW_PROMPTS["suggestions"],
            REVIEW_INPUT_FORMATS["suggestions"].format(
                title=state["title"],
                conflicts=state.get("conflict_markdown", ""),
                terminology=state.get("terminology_markdown", ""),
            ),
        )
        return {"suggestion_markdown": f"## 四. 修改建议\n\n{body}"}

    return generate
