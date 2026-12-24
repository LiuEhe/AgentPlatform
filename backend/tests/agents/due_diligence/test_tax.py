import asyncio
import json
from copy import deepcopy
from datetime import date
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document
from pydantic import ValidationError

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.agents.due_diligence.graph.credit_workflow import TAX, recognize
from app.agents.due_diligence.nodes.routing import professional_route
from app.agents.due_diligence.subagents.tax.nodes.analysis import recalculate_tax
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import assets, layout, render_document
from app.schemas.due_diligence import DraftUpdate
from app.services.client.due_diligence_service import apply_draft, draft_view
from app.services.client.due_diligence_tax import review_items

CASE = dict(
    company_name="示例制造有限公司",
    amount_wan="80",
    loan_type="流动资金贷款",
    customer_manager="调查人",
    revision=3,
)
YEAR = date.today().year - 1
SLOT = "上年纳税额"
NOTE = "对销售收入真实性的调查和判断"
SLOTS = {SLOT: "text", NOTE: "text"}
TITLE = "税收完税证明"
VAT = "增值税纳税申报表"
CIT = "企业所得税年度纳税申报表"
HEADER = "原凭证号\t税种\t品目名称\t税款所属期\t入(退)库日期\t实缴(退)金额"


def doc(mid, body, title=TITLE, company=CASE["company_name"], tin="91330100EXAMPLE001"):
    kind = "M10" if title == TITLE else "M38"
    blocks = [
        {
            "text": f"{title}\n纳税人名称：{company}\n纳税人识别号：{tin}\n" + body,
            "locator": "第 1 页",
        }
    ]
    return dict(
        id=mid,
        type_id=kind,
        included=True,
        file_name=mid + ".pdf",
        suffix="pdf",
        status="complete",
        blocks=blocks,
        evidence=extract_evidence(mid, kind, blocks),
    )


def receipt(mid="a", amount=860000, extra="", **kw):
    return doc(
        mid, f"{HEADER}\n{mid}\t增值税\t一般\t{YEAR}年\t{YEAR}-09-10\t{amount}\n" + extra, **kw
    )


def view(docs, previous=None):
    return reviewed_case_result(CASE, docs, previous or {})


def tax(result):
    return result["modules"]["tax"]


def draft(result, docs):
    case = deepcopy(dict(CASE, **result, materials=docs))
    case["overrides"].update(case["scope_overrides"])
    return draft_view(case, SLOTS)["draft"]


def confirm(t):
    return DraftUpdate(
        revision=3,
        review_actions=[
            dict(
                op="tax.confirm_partial", selection=t["selection"], field=SLOT, version=t["version"]
            )
        ],
    )


def test_cross_year_credits_duplicates_fees_and_scope():
    assert professional_route("M18") == "business"
    assert professional_route("M10") == professional_route("M38") == "tax"
    docs = [
        receipt(
            amount=1000000,
            extra=f"b\t增值税\t一般\t{YEAR}年\t{YEAR + 1}-01-31\t-100000\n"
            f"c\t教育费附加\t附加\t{YEAR}年\t{YEAR}-05-01\t300\n"
            f"d\t个人所得税\t代扣\t{YEAR}年\t{YEAR}-05-02\t400",
        ),
        doc("copy", f"{HEADER}\na\t增值税\t一般\t{YEAR}年\t{YEAR}-09-10\t1000000"),
    ]
    result = view(docs)
    t = tax(result)
    assert t["amount"] == "1000000.00"
    assert t["payments"][-1]["excluded"] == "重复凭证"
    assert t["selection"]["tax_kinds"] == ["增值税"]
    selection = dict(t["selection"], date_basis="period")
    assert recalculate_tax(result, docs, result, selection)["amount"] == "900000.00"
    selection.update(amount_basis="gross")
    assert recalculate_tax(result, docs, result, selection)["amount"] == "1000000.00"
    selection.update(tax_kinds=["增值税", "教育费附加"])
    assert recalculate_tax(result, docs, result, selection)["amount"] == "1000300.00"


def test_subjects_and_reclassification():
    docs = [
        receipt("a", 800000),
        receipt("b", 500000, company="乙公司", tin="91330100EXAMPLE002"),
        receipt("c", 300000, company="丙公司", tin="91330100EXAMPLE003"),
    ]
    result = view(docs)
    t = tax(result)
    assert t["amount"] == "800000.00"
    ids = [s["id"] for s in t["subjects"]]
    for n, expected in [(2, "1300000.00"), (3, "1600000.00")]:
        assert (
            recalculate_tax(result, docs, result, dict(t["selection"], subject_ids=ids[:n]))[
                "amount"
            ]
            == expected
        )
    docs[0].update(type_id="M18", status="pending")
    assert tax(view(docs, result))["amount"] is None
    assert not tax(view(docs[1:]))["adopted"]


def test_partial_confirmation_real_word_and_material_change():
    docs = [receipt()]
    result = view(docs)
    assert not tax(result)["adopted"]
    assert SLOT not in draft(result, docs)["values"]
    req = confirm(tax(result))
    accepted = apply_draft(CASE, result, docs, req, SLOTS)
    fields = draft(accepted, docs)["values"]
    assert fields[SLOT] == "860000.00元" and "资料不全" in fields[NOTE]
    data = assets(Path(__file__).parents[3] / "data/due-diligence/bank-forms")
    assert SLOTS.keys() <= layout(*data)["slots"].keys()
    xml = Document(BytesIO(render_document(*data, fields, {}))).element.xml
    assert "860000.00元" in xml and "资料不全" in xml
    docs.append(receipt("b", 1000))
    assert SLOT not in draft(view(docs, accepted), docs)["values"]
    with pytest.raises(AppError):
        apply_draft(CASE, accepted, docs, req, SLOTS)
    with pytest.raises(ValidationError):
        DraftUpdate.model_validate(
            {
                **req.model_dump(),
                "review_actions": [dict(req.review_actions[0].model_dump(), amount="9000")],
            }
        )


def test_manual_amount_preserved_flagged_and_released():
    docs = [receipt()]
    result = apply_draft(
        CASE, view(docs), docs, DraftUpdate(revision=3, changes={SLOT: "人工金额"}), SLOTS
    )
    docs.append(receipt("b"))
    after = view(docs, result)
    assert tax(after)["manual_stale"] and draft(after, docs)["values"][SLOT] == "人工金额"
    assert (
        SLOT
        not in reviewed_case_result(dict(CASE, company_name="其他公司"), docs, after)[
            "scope_overrides"
        ]
    )
    released = apply_draft(CASE, after, docs, DraftUpdate(revision=4, changes={SLOT: None}), SLOTS)
    assert SLOT not in draft(released, docs)["values"]


def test_corrections_and_quarterly_delta():
    def filing(mid, q, value, mode):
        return doc(
            mid,
            f"申报类型：{mode}\n税款所属期：2025年第{q}季度\n金额单位：万元\n项目\t本期数\t本年累计\n销售额\t\t{value}",
            VAT,
        )

    docs = [
        filing("first", 1, 100, "原申报"),
        filing("second", 2, 250, "原申报"),
        filing("new", 2, 240, "更正申报"),
    ]
    t = tax(view(docs))
    assert t["amount"] is None and t["filings"][1]["excluded"] == "已更正"
    assert [r["value"] for r in t["indicators"]] == ["1400000.00"]
    assert t["filings"][2]["amount"] == "2400000.00"


@pytest.mark.parametrize(
    ("scope", "span", "difference"),
    [("母公司", "2025年", "10000.00"), ("合并", "2025年", None), ("母公司", "2025年1-9月", None)],
)
def test_comparable_profit(scope, span, difference):
    docs = [doc("cit", f"申报期间：{span}\n利润总额：100万元", CIT)]
    blocks = [
        dict(
            locator="页 1",
            text=f"企业名称：示例制造有限公司\n报表口径：{scope}\n报表期间：2025年\n利润表\n利润总额：101万元",
        )
    ]
    docs.append(
        dict(
            docs[0],
            type_id="M39",
            id="fin",
            blocks=blocks,
            evidence=extract_evidence("fin", "M39", blocks),
        )
    )
    row = tax(view(docs))["checks"][0]
    assert row["difference"] == difference
    assert bool(row["reason"]) == (difference is None)


def test_tax_graph_classification_and_paging():
    asyncio.run(run_graph_and_page())


async def run_graph_and_page():
    material = receipt()

    async def parse(_):
        return material["blocks"]

    runtime = SimpleNamespace(
        context=SimpleNamespace(
            resources=SimpleNamespace(parse_diligence=parse), model=None, stage=lambda *_: None
        )
    )
    output = await recognize(
        {"input": (CASE, [dict(material, type_id=None)], ["a"], "recognize")}, runtime
    )
    assert output["changed"][0]["type_id"] == "M10"
    assert output["changed"][0]["status"] == "complete"
    docs = [material, receipt("b", 10)]
    previous = view(docs)
    before = deepcopy(previous)

    class Store:
        async def read(self, actor, case_id, review):
            assert actor == "actor" and case_id == "id"
            return review(CASE, docs, previous)

    page = await review_items(
        Store(), "actor", "id", 3, "payments", 2, 1, json.dumps(tax(previous)["selection"])
    )
    assert page["total"] == 2 and page["items"][0]["number"] == "b"
    assert "payments" not in page["summary"] and previous == before
    with pytest.raises(AppError):
        await review_items(Store(), "actor", "id", 1, "payments", 2, 1, None)


def test_tax_ai_references_and_staleness(monkeypatch):
    asyncio.run(run_ai(monkeypatch))


async def run_ai(monkeypatch):
    docs = [receipt()]
    r = view(docs)
    saved = apply_draft(CASE, r, docs, confirm(tax(r)), SLOTS)

    async def call(model, schema, prompt, payload):
        assert "91330100" not in payload
        ref = json.loads(payload)["metrics"][-1]["id"]
        return {
            "paragraphs": [
                dict(chapter="税务分析", text="实缴净额为{{" + ref + "}}，请核对覆盖期间。")
            ]
        }

    monkeypatch.setattr(
        "app.agents.due_diligence.subagents.tax.nodes.narrative.call_material_model", call
    )
    output = await TAX.ainvoke(
        dict(sources=dict(result=saved, materials=docs, previous=saved), update_ai=True),
        context=SimpleNamespace(model=object(), model_slots=asyncio.Semaphore(1)),
    )
    saved["modules"]["tax"] = output["tax"]
    assert "860000.00元" in tax(saved)["text"]
    t = tax(view([receipt(amount=500)], saved))
    assert t["stale"] and not t["text"]


def test_only_explicit_treasury_date_and_own_tax_default():
    proof = doc(
        "payer",
        f"税种：增值税\n原凭证号：V12\n税款所属期：{YEAR}年\n缴款日期：{YEAR}-09-01\n实缴金额：100\n"
        f"税种：企业所得税\n征收方式：代扣代缴\n原凭证号：V13\n入库日期：{YEAR}-09-02\n实缴金额：200",
    )
    t = tax(view([proof]))
    assert t["selection"]["tax_kinds"] == ["增值税"]
    assert t["amount"] is None and any("日期缺失" in s for s in t["missing"])


def test_vat_main_columns_exclude_components_and_match_period():
    body = (
        "申报期间：2025年\n项目\t本期数\n适用税率计税销售额\t500\n按简易办法计税销售额\t100\n"
        "免抵退办法出口销售额\t200\n免税销售额\t200\n其中：未开票销售额\t100\n应纳税额合计\t80"
    )
    t = tax(view([doc("vat", body, VAT)]))
    assert [(m["value"], m["unit"]) for m in t["indicators"]] == [("1000.00", "元"), ("8.00", "%")]
    assert t["amount"] is None
    assert len(t["indicators"][1]["evidence_ids"]) == 5


def test_income_tax_rate_never_uses_amount_multiplier():
    body = "申报期间：2025年\n金额单位：万元\n行次\t项目\t金额\n1\t营业收入\t83\n2\t税率\t25%"
    t = tax(view([doc("annual", body, CIT)]))
    assert [(r["amount"], r["unit"]) for r in t["filings"]] == [("830000.00", "元"), ("25.00", "%")]


def test_cross_sheet_and_malformed_date_do_not_borrow_context():
    blocks = [
        dict(locator="Sheet1!A1", text="税收完税证明\n纳税人名称：示例制造有限公司\n" + HEADER),
        dict(locator="Sheet1!A5", text=f"x\t增值税\t\t{YEAR}年\t{YEAR}-04-21\t20"),
        dict(locator="Sheet2!A1", text=f"y\t增值税\t\t{YEAR}年\t{YEAR}-01-01\t100"),
    ]
    rows = extract_evidence("sheet", "M10", blocks)
    assert len(rows) == 1 and rows[0]["locator"] == "Sheet1!A5"
    broken = doc("cross", f"{HEADER}\nx\t增值税\t\t{YEAR}-01-01至未知\t{YEAR}-02-30\t100")
    assert not broken["evidence"][0]["tax"]["start"]
    assert tax(view([broken]))["amount"] is None


def test_full_coverage_conflict_and_broken_receipt():
    body = f"证明期间：{YEAR}年\n{HEADER}\nA\t增值税\t一般\t{YEAR}年\t{YEAR}-02-01\t300"
    full = doc("one", body)
    assert tax(view([full]))["adopted"]
    assert tax(view([full, doc("two", body[:-3] + "400")]))["amount"] is None
    broken = doc("broken", body + f"\nB\t增值税\t一般\t{YEAR}年\t{YEAR}-02-01\t未知")
    assert not tax(view([broken]))["adopted"]
