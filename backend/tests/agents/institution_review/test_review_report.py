import asyncio

import pytest

from app.agents.institution_review.nodes.report_assemble import (
    _report_data,
    create_report_sections_node,
)
from app.agents.institution_review.schemas import (
    Clause,
    ClauseReview,
    ClauseReviewFinding,
    ReviewOverviewOutput,
)
from app.schemas.review import ReviewReference


def test_standard_report_has_source_without_findings(fake_model_factory):
    async def scenario():
        node = create_report_sections_node(fake_model_factory())
        result = await node({
            "title": "草稿", "review_mode": "standard_document", "clauses": [],
            "standard_name": "标准.docx", "standard_content": "标准全文",
        })
        assert "上传标准文档" in result["overview_markdown"]
        assert "标准.docx" in result["overview_markdown"]
        assert "未检索到" not in result["overview_markdown"]
        assert "未发现" in result["conflict_markdown"]
    asyncio.run(scenario())


def test_report_excludes_passed_clause_content_and_keeps_original_location(fake_model_factory):
    async def scenario():
        model = fake_model_factory()
        failing = ClauseReview(
            clause=Clause(sequence=2, chapter="第一章", section="第二节",
                          article="第三条", content="问题原文"),
            findings=[ClauseReviewFinding(category="conflict", description="问题",
                                          reference_indexes=[1])],
            references=[ReviewReference(document_name="标准.docx", content="相关依据")],
        )
        passed = ClauseReview(clause=Clause(sequence=1, content="通过条款唯一标记"))
        rows = _report_data([passed, failing])
        assert len(rows) == 1
        assert rows[0]["section"] == "第二节"
        assert rows[0]["sequence"] == 2
        node = create_report_sections_node(model)
        await node({
            "title": "草稿", "review_mode": "standard_document",
            "standard_name": "标准.docx", "standard_content": "标准全文唯一标记",
            "clauses": [passed.clause, failing.clause], "clause_reviews": [passed, failing],
            "references": failing.references,
        })
        for _, messages in model.calls:
            prompt = messages[-1][1]
            assert "通过条款唯一标记" not in prompt
            assert "标准全文唯一标记" not in prompt
        assert "相关依据" in model.calls[-1][1][-1][1]
    asyncio.run(scenario())


@pytest.mark.parametrize(("name", "overview_text", "conflict_text"), [
    (None, "未检索到", "无法核实"),
    ("知识库|规则.docx", "引用知识库文件", "已完成逐条检索"),
])
def test_kb_report_without_findings_uses_verified_evidence(
    fake_model_factory, name, overview_text, conflict_text,
):
    async def focus(schema, _messages):
        assert schema is ReviewOverviewOutput
        return ReviewOverviewOutput(focus=["冲突", "重复", "术语"])

    async def scenario():
        model = fake_model_factory(focus)
        references = [ReviewReference(document_name=name, content="依据")] if name else []
        result = await create_report_sections_node(model)({
            "title": "草稿", "references": references,
        })
        assert overview_text in result["overview_markdown"]
        assert "关注类别：术语。" in result["overview_markdown"]
        assert conflict_text in result["conflict_markdown"]
        if name:
            assert result["reference_names"] == [name]
            assert r"知识库\|规则.docx" in result["overview_markdown"]
        assert len(model.calls) == 1

    asyncio.run(scenario())
