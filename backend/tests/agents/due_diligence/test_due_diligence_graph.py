import asyncio
import json

from app.agents.due_diligence.graph.graph import build_due_diligence_graph
from app.agents.due_diligence.graph.state import DueDiligenceContext
from app.agents.due_diligence.schemas import DueDiligenceInput


def _investigate(model, payload):
    graph = build_due_diligence_graph()
    state = asyncio.run(
        graph.ainvoke(
            {"request": DueDiligenceInput.model_validate(payload)},
            context=DueDiligenceContext(model),
        )
    )
    return state["outcome"]


def test_public_report_excludes_future_and_recalculates_metrics(fake_model_factory):
    body = (
        "## 第 5 页\n\n测试股份有限公司 000333\n2026-03-31\n"
        "人民币 千元 2025 2024\n营业收入 456,451,731 407,149,600\n"
        "经营活动产生的现金流量净额 53,345,930 60,511,572\n"
    )

    async def answer(schema, messages):
        data = json.loads(messages[-1][1])
        if schema.__name__ == "MaterialHeader":
            return {
                "entity": "测试股份有限公司",
                "identifier": "000333",
                "available_on": data["excerpt"].splitlines()[3],
                "date_quote": data["excerpt"].splitlines()[3],
                "role": "financial_statement",
            }
        assert all(part["material_id"] == "annual" for part in data["segments"])
        return {
            "facts": [
                {
                    "metric": metric,
                    "segment_id": "annual:1",
                    "locator": "5",
                    "period": period,
                    "currency": "CNY",
                    "unit": 1000,
                    "amount": amount,
                    "quote": quote,
                }
                for metric, quote, current, prior in (
                    ("revenue", "营业收入 456,451,731 407,149,600", "456451731", "407149600"),
                    (
                        "cash_flow",
                        "经营活动产生的现金流量净额 53,345,930 60,511,572",
                        "53345930",
                        "60511572",
                    ),
                )
                for period, amount in (("2025", current), ("2024", prior))
            ]
        }

    result = _investigate(
        fake_model_factory(answer),
        {
            "entity": "测试股份有限公司",
            "identifier": "000333",
            "jurisdiction": "中国",
            "purpose": "立项前初筛",
            "as_of": "2026-04-01",
            "timezone": "Asia/Shanghai",
            "materials": [
                {"id": "annual", "title": "年报.pdf", "content": body, "category": "public"},
                {
                    "id": "future",
                    "title": "半年报.pdf",
                    "content": body.replace("2026-03-31", "2026-08-29"),
                    "category": "public",
                },
            ],
        },
    )
    report = result.markdown
    assert result.kind == "report"
    for text in (
        "+12.11%",
        "-11.84%",
        "第 5 页",
        "456,451,731",
        "53,345,930",
        "晚于调查截止日",
        "重大公开披露",
    ):
        assert text in report


def test_disclosure_reports_quoted_notice_with_page(fake_model_factory):
    quote = "公司收到监管问询函，正在准备回复。"
    original = f"## 第 1 页\n\n测试股份有限公司\n2026-03-31\n{quote}\n"

    async def answer(schema, messages):
        if schema.__name__ == "MaterialHeader":
            return {
                "entity": "测试股份有限公司",
                "role": "disclosure",
                "available_on": "2026-03-31",
                "date_quote": "2026-03-31",
            }
        data = json.loads(messages[-1][1])
        return {
            "disclosures": [
                {"segment_id": data["segments"][0]["id"], "quote": quote},
                {"segment_id": data["segments"][0]["id"], "quote": "公司已结案。"},
            ]
        }

    result = _investigate(
        fake_model_factory(answer),
        {
            "entity": "测试股份有限公司",
            "jurisdiction": "中国",
            "purpose": "立项前初筛",
            "as_of": "2026-04-01",
            "timezone": "Asia/Shanghai",
            "materials": [
                {
                    "id": "notice",
                    "title": "公告.pdf",
                    "content": original,
                    "category": "public",
                },
            ],
        },
    )
    assert quote in result.markdown
    assert "第 1 页" in result.markdown
    assert "公司已结案" not in result.markdown
