"""显式执行的下载原件验收。评分数据不进入模型或图。"""

import asyncio
import json
import os
import re
from pathlib import Path

import pytest

from app.agents.due_diligence.graph.graph import build_due_diligence_graph
from app.agents.due_diligence.graph.state import DueDiligenceContext
from app.agents.due_diligence.schemas import DueDiligenceInput
from app.nodes.document.pdf import read_pages
from app.nodes.document.xlsx import parse_xlsx

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_DUE_DILIGENCE_SAMPLE_CHECKS") != "1",
    reason="显式开启本地下载样本验收",
)
DATA = Path(__file__).parents[3] / "data" / "due-diligence"
CALDERGATE = "Caldergate Distribution Group Ltd"
MIDEA = "美的集团股份有限公司"


def _material(path, category, available_on=None):
    assert path.is_file(), f"缺少样本 {path.name}"
    data = path.read_bytes()
    content = (
        read_pages(data, max_chars=50000).markdown
        if path.suffix == ".pdf"
        else parse_xlsx(data, max_chars=50000)
    )
    return {
        "id": path.stem,
        "title": path.name,
        "content": content,
        "category": category,
        "confirmed_available_on": available_on,
        "confirmed_entity": category == "synthetic",
    }


def _run(fake_model_factory, request, handler):
    model = fake_model_factory(handler)
    graph = build_due_diligence_graph()
    result = asyncio.run(
        graph.ainvoke(
            {"request": DueDiligenceInput.model_validate(request)},
            context=DueDiligenceContext(model),
        )
    )["outcome"]
    assert len(model.calls) <= 12
    assert result.kind == "report"
    return result.markdown


def _fact(segment, metric, locator, quote, value, period, *, currency="GBP", unit=1000, **extra):
    return {
        "segment_id": segment["id"],
        "metric": metric,
        "locator": locator,
        "quote": quote,
        "amount": value,
        "period": period,
        "currency": currency,
        "unit": unit,
        **extra,
    }


def test_public_disclosures_with_project_parsers(fake_model_factory):
    root = DATA / "public-disclosures"
    materials = [
        _material(root / f"midea-{name}-report-summary.pdf", "public")
        for name in ("2025-annual", "2026-interim")
    ]

    async def handler(schema, messages):
        data = json.loads(messages[-1][1])
        if schema.__name__ == "MaterialHeader":
            annual = "2025" in data["title"]
            release = "2026-03-31" if annual else "2026-08-29"
            quote = "2026年3月31日" if annual else "2026年8月29日"
            return {
                "entity": MIDEA,
                "identifier": "000333",
                "available_on": release,
                "date_quote": quote,
                "role": "financial_statement",
            }
        facts = []
        for segment in data["segments"]:
            assert "2025-annual" in segment["material_id"]
            if segment["location"] != "第 5 页":
                continue
            for metric, label, values in (
                ("revenue", "营业收入 456,451,731", (456451731, 407149600)),
                ("cash_flow", "经营活动产生的现金流量净额 53,345,930", (53345930, 60511572)),
            ):
                line = next(text for text in segment["text"].splitlines() if text.startswith(label))
                for year, value in zip(("2025", "2024"), values, strict=True):
                    facts.append(_fact(segment, metric, "5", line, value, year, currency="CNY"))
        return {"facts": facts}

    output = _run(
        fake_model_factory,
        {
            "entity": MIDEA,
            "identifier": "000333",
            "jurisdiction": "中国",
            "purpose": "交易初筛",
            "as_of": "2026-04-01",
            "timezone": "Asia/Shanghai",
            "materials": materials,
        },
        handler,
    )
    for expected in ("晚于调查截止日", "456,451,731", "53,345,930", "+12.11%", "-11.84%"):
        assert expected in output


def _row(text, number):
    return "\n".join(
        line for line in text.splitlines() if re.match(rf"^- [A-Z]{{1,3}}{number} ", line)
    )


def _caldergate_header(data):
    title = data["title"]
    if "Apr-26" in title:
        revised = "v2" in title
        day = 18 if revised else 14
        result = {
            "entity": CALDERGATE,
            "role": "monthly_report",
            "period": "2026-04",
            "available_on": f"2026-05-{day}",
            "date_quote": f"issued {day} May 2026",
        }
        if revised:
            result.update(
                replaces_on="2026-05-14",
                replacement_quote=(
                    "Revised 18 May 2026 — supersedes the version issued 14 May 2026."
                ),
            )
        return result
    for marker, role in (
        ("Annual Report", "financial_statement"),
        ("Year-End", "financial_statement"),
        ("Monthly", "monthly_report"),
        ("GL Detail", "ledger"),
        ("Opex by Department", "working_export"),
    ):
        if marker in title:
            return {"role": role, "entity": CALDERGATE}
    return {}


def _caldergate_candidates(segment):
    title, text, location = segment["material_id"], segment["text"], segment["location"]
    if "Annual Report" in title and "Total revenue 260,593" in text:
        line = next(value for value in text.splitlines() if "Total revenue 260,593" in value)
        return [_fact(segment, "revenue", "1", line, 260593, "2025")]
    if "Year-End" in title and location == "工作表 P&L by Month" and "- N9 " in text:
        return [_fact(segment, "revenue", "N9", _row(text, 9), 260593, "2025")]
    if "Apr-26" in title and "Contract & framework" in text:
        display, value = ("1,867", 1867) if "v2" in title else ("2,487", 2487)
        line = next(
            value
            for value in text.splitlines()
            if (value.startswith("Industrial Consumables") and display in value)
        )
        return [_fact(segment, "spot_revenue", "1", line, value, "2026-04")]
    if "Reporting Pack" in title and location == "工作表 Opex by Department" and "- B9 336" in text:
        return [_fact(segment, "carrier_expense", "B9", _row(text, 9), 336, "2026-05")]
    if (
        "Opex by Department" in title
        and location == "工作表 Warehouse & Logistics"
        and "- B9 51" in text
    ):
        return [_fact(segment, "carrier_expense", "B9", _row(text, 9), 51, "2026-05")]
    if "GL Detail" in title and "- I20 285000" in text:
        return [
            _fact(
                segment,
                "carrier_accrual",
                "I20",
                _row(text, 20),
                285000,
                "2026-05",
                unit=1,
                posted_on="2026-06-10",
            )
        ]
    return []


def test_synthetic_pack_with_project_parsers(fake_model_factory):
    root = DATA / "caldergate-v1.0.1" / "evidence"
    assert root.is_dir()
    paths = sorted(root.iterdir())
    assert len(paths) == 8
    materials = [
        _material(path, "synthetic", "2026-05-01" if "FY25" in path.name else "2026-06-11")
        for path in paths
    ]

    async def handler(schema, messages):
        data = json.loads(messages[-1][1])
        if schema.__name__ == "MaterialHeader":
            return _caldergate_header(data)
        return {
            "facts": [
                fact for segment in data["segments"] for fact in _caldergate_candidates(segment)
            ]
        }

    output = _run(
        fake_model_factory,
        {
            "entity": CALDERGATE,
            "jurisdiction": "英国",
            "purpose": "交易初筛",
            "as_of": "2026-06-15",
            "timezone": "Europe/London",
            "materials": materials,
        },
        handler,
    )
    for expected in (
        "跨材料勾稽",
        "260,593",
        "历史披露",
        "1,867",
        "修订差额 620,000",
        "费用差额 285,000",
        "记账日 2026-06-10",
        "客户集中度证据不足",
    ):
        assert expected in output
    earlier = _run(fake_model_factory, {
        "entity": CALDERGATE, "jurisdiction": "英国", "purpose": "核对修订前披露",
        "as_of": "2026-05-16", "timezone": "Europe/London",
        "materials": [item for item in materials if "Apr-26" in item["title"]],
    }, handler)
    assert "2,487" in earlier and "1,867" not in earlier
    assert "晚于调查截止日" in earlier
