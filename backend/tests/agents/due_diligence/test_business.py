from copy import deepcopy
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.agents.due_diligence.nodes.routing import professional_route
from app.agents.due_diligence.subagents.business.graph.graph import build_business_graph
from app.agents.due_diligence.subagents.business.nodes.analysis import inputs
from app.agents.due_diligence.subagents.business.schemas import SLOTS
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import assets, layout, render_document
from app.schemas.due_diligence import BusinessQuery, DraftUpdate
from app.services.client.due_diligence_business import page_for
from app.services.client.due_diligence_service import apply_draft, draft_view

CO = "制造厂有限公司"
CASE = dict(company_name=CO, amount_wan="200", loan_type="流贷", customer_manager="调查人")
TABLE = "发票号码\t开票日期\t销方名称\t购方名称\t不含税金额\t税额\t合同编号\t发票状态\t原发票号码"


def doc(kind, text, key=None):
    mid = key or kind
    blocks = [dict(locator="第 1 页", text=text)]
    return dict(
        id=mid,
        blocks=blocks,
        suffix="pdf",
        file_name=mid + ".pdf",
        included=True,
        status="complete",
        type_id=kind,
        evidence=extract_evidence(mid, kind, blocks, company_name=CO),
    )


def contract(num="XS-001", value="含税总金额：100万元", parties=None):
    return doc(
        "M01",
        f"销售合同\n合同编号：{num}\n"
        + (parties or f"供方：{CO}\n需方：客户甲")
        + "\n签订日期：2025年1月1日\n货物名称：传感器\n付款条件：验收后付款\n"
        + value,
        num,
    )


def bank(value=600000, memo="货款 合同XS-001", owner=CO):
    return doc(
        "M11",
        f"银行流水\n户名：{owner}\n账号：6225888899990000\n交易日期\t交易金额\t对方户名\t摘要\t流水号\n2025-02-03\t{value}\t客户甲\t{memo}\t100",
    )


def invoice():
    return doc(
        "M18",
        f"增值税发票\n销售方名称：{CO}\n购买方名称：客户甲\n开票日期：2025-02-02\n发票号码：01\n金额合计：750000\n税额合计：50000\n合同号：XS-001",
    )


def run(docs, prior=None):
    return reviewed_case_result(CASE, docs, prior or {})


def review(result, docs, op, **kwargs):
    return apply_draft(
        CASE,
        deepcopy(result),
        docs,
        DraftUpdate(revision=1, review_actions=[dict(op=op, **kwargs)]),
        {},
    )


def split(result, docs, *values, version=None):
    data = result["business_review"]
    src = data["items"][0]
    return review(
        result,
        docs,
        "business.allocate",
        source_kind=src["source_kind"],
        source_id=src["id"],
        source_version=version or src["version"],
        allocations=[
            dict(contract_id=data["contracts"][i]["id"], amount_yuan=str(v))
            for i, v in enumerate(values)
        ],
        reason="核对结算清单",
    )


def test_three_way_progress_and_real_template():
    docs = [contract(), invoice(), bank()]
    result = run(docs)
    data = result["business_review"]
    c = data["contracts"][0]
    assert (c["invoiced_pct"], c["paid_pct"], c["difference"]) == ("80.00", "60.00", "200000.00")
    assert c["fulfilment"] == "履约条件待核实" and len(c["links"]) == 2
    assert all(r["method"] == "自动" for r in data["items"])
    form = assets(Path(__file__).parents[3] / "data/due-diligence/bank-forms")
    slots = layout(*form)["slots"]
    assert SLOTS <= slots.keys()
    draft = draft_view(dict(CASE, **deepcopy(result), materials=docs), slots)["draft"]
    xml = Document(BytesIO(render_document(*form, draft["values"], {}))).element.xml
    assert "传感器" in xml and "客户甲" in xml and "可按含税口径核对票款" in xml
    override = apply_draft(
        CASE,
        deepcopy(result),
        docs,
        DraftUpdate(revision=2, changes={"主要产品": "核定文本"}),
        slots,
    )
    revoked = split(override, docs)
    assert revoked["business_review"]["contracts"][0]["invoiced"] == "0.00"
    assert (
        revoked["scope_overrides"]["主要产品"] == "核定文本"
        and "主要产品" in revoked["modules"]["business"]["stale"]
    )


def test_invoice_sheet_duplicate_and_red_credit_only_once():
    row = f"01\t2025-02-02\t{CO}\t客户甲\t750000\t50000\tXS-001\t正常"
    red = f"02\t2025-03-02\t{CO}\t客户甲\t150000\t10000\tXS-001\t红字\t01"
    docs = [contract(), invoice(), doc("M16", "\n".join([TABLE, row, red, red]))]
    result = run(docs)
    data = result["business_review"]
    assert len(data["items"]) == 1 and len(data["items"][0]["refs"]) == 4
    assert data["contracts"][0]["invoiced_pct"] == "64.00"
    assert (
        next(
            m["value"] for m in result["analysis"]["metrics"] if m["label"] == "销项开票不含税金额"
        )
        == "600000.00"
    )
    conflict = doc("M69", TABLE + "\n" + row.replace("750000", "760000"))
    assert not run([*docs, conflict])["business_review"]["items"]


def test_split_and_revoke():
    docs = [contract(), contract("XS-002"), contract("XS-003"), bank(800000, "货款")]
    base = run(docs)
    src = base["business_review"]["items"][0]
    assert len(src["candidates"]) == 3 and not src["allocations"]
    first = split(base, docs, 500000, 200000)
    assert first["business_review"]["items"][0]["remaining"] == "100000.00"
    with pytest.raises(AppError, match="50000.00"):
        split(first, docs, 500000, 200000, 150000)
    with pytest.raises(AppError):
        split(first, docs, 1, version="0" * 64)
    partial = split(first, docs, 500000)
    assert partial["business_review"]["items"][0]["remaining"] == "300000.00"
    assert partial["modules"]["bank_flow"]["income"] == "800000.00"
    excluded = review(
        first,
        docs,
        "bank_flow.classify",
        transaction_ids=[src["id"]],
        mode="exclude",
        reason="个人往来",
    )
    assert all(c["paid"] == "0.00" for c in excluded["business_review"]["contracts"])
    assert excluded["modules"]["business"]["invalid"] == 1
    assert not excluded["business_review"]["items"]
    restored = review(
        excluded,
        docs,
        "bank_flow.classify",
        transaction_ids=[src["id"]],
        mode="include",
        reason="重新核对",
    )
    assert restored["business_review"]["items"][0]["remaining"] == "800000.00"


def test_personal_confirmation_is_not_contract_approval():
    docs = [contract(), bank(owner="张三")]
    result = run(docs)
    aid = result["modules"]["bank_flow"]["accounts"][0]["id"]
    auth = review(
        result, docs, "bank_flow.select_accounts", account_ids=[aid], personal={aid: "授权代收"}
    )
    assert not auth["business_review"]["items"]
    confirmed = review(
        auth,
        docs,
        "bank_flow.classify",
        transaction_ids=[auth["details"]["transactions"][0]["id"]],
        mode="include",
        reason="核实代收",
    )
    assert confirmed["business_review"]["items"][0]["remaining"] == "600000.00"
    assert split(confirmed, docs, 500000)["business_review"]["contracts"][0]["paid"] == "500000.00"


def test_direction_framework_unknown_and_query():
    docs = [
        contract("X", parties=f"甲方：{CO}\n乙方：客户甲"),
        contract("B", "", f"需方：{CO}\n供方：客户甲"),
        bank(-500, "采购款 合同 B"),
    ]
    base = run(docs)
    c1, c2 = base["business_review"]["contracts"]
    assert c1["issue"] and c2["direction"] == "采购"
    assert c2["paid_pct"] is None
    with pytest.raises(AppError):
        split(base, docs, 100)
    page = page_for(
        base["business_review"], BusinessQuery(kind="contracts", search="采购", revision=1)
    )
    assert page["total"] == 1 and page["items"][0]["number"] == "B"


def test_business_graph_isolated():
    assert all(professional_route(k) == "business" for k in ["M01", "M16", "M18", "M69"])
    graph = build_business_graph()
    m = invoice()
    task = dict(
        material_id=m["id"],
        type_id=m["type_id"],
        blocks=m["blocks"],
        model_entries=[],
        company_name=CO,
    )
    assert graph.invoke({"task": task})["evidence"] == m["evidence"]
    result = run([m])
    data = inputs(result, [m], {}, dict(transactions=[], summary={"accounts": []}))
    assert (
        graph.invoke({"sources": data})["business"]["summary"]["version"]
        == result["modules"]["business"]["version"]
    )


def test_numbered_invoice_lines_require_a_reconciled_face_total():
    header = TABLE + "\t明细行号\t票面价税合计\t商品名称"
    rows = [
        f"01\t2025-02-02\t{CO}\t客户甲\t{net}\t{tax}\tXS-001\t正常\t\t{i}\t800000\t零件{i}"
        for i, net, tax in [(1, 500000, 30000), (2, 250000, 20000)]
    ]
    sheet = "\n".join([header, *rows])
    docs = [contract(), invoice(), doc("M16", sheet)]
    result = run(docs)["business_review"]
    assert len(result["invoices"]) == 1 and len(result["invoices"][0]["lines"]) == 2
    assert len(result["items"][0]["refs"]) == 3
    assert result["contracts"][0]["invoiced"] == "800000.00"
    incomplete = run([contract(), doc("M16", sheet.replace("800000", "900000"))])["business_review"]
    assert not incomplete["items"] and incomplete["invoices"][0]["excluded"]


def test_no_bank_input_and_explicit_split_listing():
    docs = [contract(value="合同总额：100万元（含税）"), invoice()]
    result = run(docs)
    graph = build_business_graph()
    data = graph.invoke({"sources": inputs(result, docs, {}, None)})["business"]
    assert data["contracts"][0]["invoiced_pct"] == "80.00"
    statement = bank(800000, "货款 合同XS-001:500000元、XS-002:300000元")
    base = run([contract(), contract("XS-002"), statement])
    assert [c["paid"] for c in base["business_review"]["contracts"]] == ["500000.00", "300000.00"]
    missing = run([contract(), statement])
    assert missing["business_review"]["items"][0]["remaining"] == "800000.00"


def test_ranking_period_wrong_party_and_overpayment_warning():
    docs = [contract(value="含税总金额：50万元"), invoice(), bank()]
    result = run(docs)
    c = result["business_review"]["contracts"][0]
    assert c["paid_pct"] == "120.00" and any("超过" in warning for warning in c["warnings"])
    ranked = review(result, docs, "business.rank", basis="transaction", year="2025")
    assert ranked["modules"]["business"]["leaders"]["销售"][0]["amount"] == "600000.00"
    with pytest.raises(AppError):
        review(result, docs, "business.rank", basis="invoice", year="2024")
    changed = reviewed_case_result(dict(CASE, company_name="其他公司"), docs, ranked)
    assert not changed["business_review"]["items"]


def test_gross_without_tax_is_retained_but_not_treated_as_revenue():
    partial = doc(
        "M69",
        f"销售方名称：{CO}\n购买方名称：客户甲\n开票日期：2025-02-02\n发票号码：01\n价税合计：800000",
    )
    result = run([partial])
    row = result["business_review"]["invoices"][0]
    assert (
        row["face_gross"] == "800000.00"
        and row["excluded"]
        and not result["business_review"]["items"]
    )
    combined = run([partial, invoice()])["business_review"]
    assert len(combined["items"]) == 1
    assert combined["items"][0]["amount"] == "750000.00"
