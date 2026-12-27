import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.agents.due_diligence.nodes.routing import professional_route
from app.schemas.due_diligence import DraftUpdate
from app.services.client.due_diligence_service import apply_draft

CASE = dict(company_name="示例制造有限公司", amount_wan="80")


def doc(kind, body, mid="doc", scope="母公司", year=2025):
    blocks = [
        {
            "text": f"企业名称：示例制造有限公司\n报表口径：{scope}\n报表期间：{year}年\n" + body,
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


def module(docs, previous=None):
    return reviewed_case_result(CASE, docs, previous or {})["modules"]["finance"]


def metrics(scope):
    return {(m["label"], m["period"]): m["value"] for m in scope["metrics"]}


@pytest.mark.parametrize("kind", ["M41", "M42", "M43", "M99", "M04", "M11", "M21"])
def test_non_finance_material_is_not_promoted(kind):
    assert professional_route(kind) == {
        "M04": "basic_diligence",
        "M11": "bank_flow",
        "M21": "credit_report",
    }.get(kind, "general")
    assert not module([doc(kind, "合并利润表\n营业收入：800万元")])["scopes"]


def test_notes_cash_and_average_balances():
    sheets = [
        doc(
            "M39",
            "资产负债表\n单位：万元\n项目\t2025年\t2024年\n资产总计\t1000\t800\n所有者权益合计\t400\t320\n存货\t40\t60\n应收账款\t110\t90\n利润表\n营业收入：1200万元\n营业成本：800万元\n净利润：90万元\n利润总额：110万元",
        ),
        doc("M15", "财务报表附注\n营业收入：900万元\n利息支出：10万元\n受限资产：厂房抵押", "note"),
        doc(
            "M22",
            "现金流量表\n经营活动产生的现金流量净额：(200)万元\n投资活动产生的现金流量净额：20万元\n筹资活动产生的现金流量净额：190万元\n汇率影响：0元\n现金净增加额：5万元\n期初现金及现金等价物余额：10万元\n期末现金及现金等价物余额：15万元",
            "cash",
        ),
    ]
    scope = module(sheets)["scopes"]["母公司"]
    m = metrics(scope)
    for k, v in {
        "ROE": "25.00",
        "ROA": "10.00",
        "利息保障倍数": "12.00",
        "应收账款周转率": "12.00",
        "存货周转率": "16.00",
        "营业收入": "12000000.00",
    }.items():
        assert m[k, "2025"] == v
    assert not any("2025" in x for x in scope["missing"])
    assert any("方向背离" in r["message"] for r in scope["risks"])
    assert any("5 万元" in r["message"] for r in scope["risks"])


def test_equal_priority_conflict_and_unverified_sources():
    docs = [
        doc("M39", "营业收入：100万元"),
        doc("M39", "营业收入：110万元", "other"),
        doc("M40", "审计意见：保留意见\n营业收入：200万元", "audit"),
        doc("M39", "币种：美元\n营业收入：900万元", "usd"),
    ]
    result = module(docs)
    scope = result["scopes"]["母公司"]
    assert metrics(scope)["营业收入", "2025"] is None
    assert len(result["unassigned"]) == 2
    assert "保留意见" in scope["summary"]
    docs[1]["included"] = False
    assert metrics(module(docs)["scopes"]["母公司"])["营业收入", "2025"] == "1000000.00"


def test_scoped_override_stays_on_real_period_and_revoke_does_not_switch():
    docs = [doc("M39", "营业收入：50万元"), doc("M39", "营业收入：200万元", "other", "合并")]
    previous = reviewed_case_result(CASE, docs, {})
    select = DraftUpdate(revision=1, report_scope="母公司")
    result = apply_draft(CASE, previous, docs, select, {})
    value = DraftUpdate(revision=2, changes={"营业收入（本期）": "80", "风险分析": "已复核"})
    result = apply_draft(CASE, result, docs, value, value.changes)
    docs.append(doc("M39", "营业收入：70万元", "new", year=2026))
    result = reviewed_case_result(CASE, docs, result)
    assert result["scope_overrides"] == {"营业收入（上期）": "80", "风险分析": "已复核"}
    docs[0]["included"] = docs[2]["included"] = False
    after = reviewed_case_result(CASE, docs, result)
    assert after["modules"]["finance"]["report_scope"] is None
    assert not after["scope_overrides"]


def test_separate_sheets_and_partial_continuation():
    blocks = []
    for title, n in [("合并利润表", "12,000"), ("母公司利润表", "8,000")]:
        for i, line in enumerate(
            ["编制单位\t示例制造有限公司", "单位\t万元", "项目\t2025年度", "营业收入\t" + n], 1
        ):
            blocks.append(dict(locator=f"{title}!A{i}:B{i}", text=line))
    blocks.append(dict(locator="第 3 页", text="", quality="partial"))
    item = doc("M39", "")
    item.update(blocks=blocks, evidence=extract_evidence(item["id"], "M39", blocks))
    f = module([item])
    assert f["report_scope"] is None and "第 3 页" in f["warnings"][0]
    assert metrics(f["scopes"]["合并"])["营业收入", "2025"] == "120000000.00"
    assert metrics(f["scopes"]["母公司"])["营业收入", "2025"] == "80000000.00"
    assert any(e["locator"] == "母公司利润表!B4" for e in item["evidence"])


def test_verified_scope_narrative_and_manual_invalidation(monkeypatch):
    from app.agents.due_diligence.subagents.finance.nodes import narrative

    docs = [
        doc("M39", "营业收入：100万元\n营业成本：60万元"),
        doc("M39", "营业收入：200万元\n营业成本：150万元", "other", "合并"),
    ]
    result = reviewed_case_result(CASE, docs, {})
    finance = result["modules"]["finance"]
    other = finance["scopes"]["合并"]["metrics"][0]["id"]

    async def invoke(model, schema, instruction, payload):
        data = json.loads(payload)
        key = "盈利能力分析"
        refs = data["modules"][key]
        ref = next(iter(refs))
        if data["scope"] == "母公司":
            assert other not in refs
            ref = other
        return schema.model_validate(
            {
                "paragraphs": [
                    {"chapter": key, "text": "请关注{{" + ref + "}}"},
                    {"chapter": "综合评价", "text": "金额 380 万元{{" + ref + "}}"},
                ]
            }
        )

    monkeypatch.setattr(narrative, "call_material_model", invoke)

    async def run():
        await narrative.interpret(
            finance, SimpleNamespace(model=object(), model_slots=asyncio.Semaphore(2))
        )

    asyncio.run(run())
    assert finance["scopes"]["合并"]["modules"][2]["text"]
    assert not finance["scopes"]["母公司"]["modules"][2]["text"]
    assert not finance["scopes"]["合并"]["modules"][-1]["text"]
    result["finance_decisions"] = {
        CASE["company_name"]: {"values": {"合并": {"2025": {"营业收入": "230"}}}}
    }
    renewed = module(docs, result)["scopes"]["合并"]["modules"][2]
    assert renewed["stale"] and not renewed["text"]


def test_cash_bridge_and_independent_scope_and_period():
    sheet = doc(
        "M22",
        "现金流量表\n单位：万元\n项目 2025年 2024年\n"
        "期初现金及现金等价物余额 12 3\n期末现金及现金等价物余额 14 10",
    )
    assert any(
        "现金期初与上年期末相差 2 万元" in r["message"]
        for r in module([sheet])["scopes"]["母公司"]["risks"]
    )
    docs = [
        doc("M39", "营业收入：20万元", scope="未标明"),
        doc("M39", "营业成本：10万元", "second", scope="未标明"),
    ]
    finance = module(docs)
    assert len(finance["scopes"]) == 2
    assert all(metrics(s)["毛利率", "2025"] is None for s in finance["scopes"].values())


def test_subject_edit_does_not_transfer_manual_decisions():
    first = doc("M39", "营业收入：100万元")
    changes = DraftUpdate(revision=0, changes={"营业收入（本期）": "200", "风险分析": "原企业说明"})
    result = apply_draft(CASE, {}, [first], changes, changes.changes)
    second = doc("M39", "营业收入：300万元", "second")
    blocks = second["blocks"]
    blocks[0]["text"] = blocks[0]["text"].replace(CASE["company_name"], "另一企业")
    second["evidence"] = extract_evidence("second", "M39", blocks)
    after = reviewed_case_result({**CASE, "company_name": "另一企业"}, [first, second], result)
    assert not after["scope_overrides"]
    assert (
        metrics(after["modules"]["finance"]["scopes"]["母公司"])["营业收入", "2025"] == "3000000.00"
    )
    restored = reviewed_case_result(CASE, [first, second], after)
    assert restored["scope_overrides"] == changes.changes
