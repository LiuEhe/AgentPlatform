from copy import deepcopy
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from docx import Document
from pydantic import ValidationError

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.agents.due_diligence.subagents.bank_flow.calculations.report import SLOTS
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import assets, layout, render_document
from app.schemas.due_diligence import BankQuery, DraftUpdate
from app.services.client.due_diligence_bank import unpublished_page
from app.services.client.due_diligence_service import apply_draft, draft_view

COMPANY = "测试制造有限公司"
CASE = dict(
    company_name=COMPANY, amount_wan="100", customer_manager="调查人", loan_type="流动资金贷款"
)
CORP = "1234567890123456"
PERSON = "8765432112345678"
HEADER = "交易日期\t交易金额\t对方户名\t摘要\t交易流水号\t对方账号\t余额"


def doc(lines, owner=COMPANY, number=CORP, mid="corp", meta="", header=HEADER):
    body = (
        f"中国工商银行对账单\n户名：{owner}\n账号：{number}\n{meta}\n"
        + header
        + "\n"
        + "\n".join(lines)
    )
    blocks = [dict(locator="第 1 页", text=body)]
    return dict(
        id=mid,
        type_id="M11",
        status="complete",
        included=True,
        suffix="pdf",
        file_name=mid + ".pdf",
        blocks=blocks,
        evidence=extract_evidence(mid, "M11", blocks),
    )


def row(number, value, other="销售客户", memo="货款", peer="", balance="", day="2025-01-01"):
    return f"{day}\t{value}\t{other}\t{memo}\t{number}\t{peer}\t{balance}"


def run(docs, old=None):
    return reviewed_case_result(CASE, docs, old or {"bank_anchor": "2026-01-15"})


def summary(result):
    return result["modules"]["bank_flow"]


def rows(result):
    return result["details"]["transactions"]


def apply(result, docs, op, **fields):
    request = DraftUpdate(revision=0, review_actions=[dict(op="bank_flow." + op, **fields)])
    return apply_draft(CASE, deepcopy(result), docs, request, {})


def authorize(result, docs, **fields):
    accounts = summary(result)["accounts"]
    return apply(
        result,
        docs,
        "select_accounts",
        account_ids=[a["id"] for a in accounts],
        personal={a["id"]: "已核实经营代收授权" for a in accounts if a["role"] == "personal"},
        **fields,
    )


def classify(result, docs, indices, mode):
    return apply(
        result,
        docs,
        "classify",
        transaction_ids=[rows(result)[i]["id"] for i in indices],
        mode=mode,
        reason="核实原件",
    )


def link(result, docs, i, j, mode):
    return apply(
        result,
        docs,
        "link",
        source=rows(result)[i]["id"],
        target=rows(result)[j]["id"],
        kind=mode,
        reason="核实关联",
    )


def test_personal_confirmation_revoke_and_new_entries():
    docs = [doc([row(i, 100) for i in range(10)], "张三", PERSON)]
    base = run(docs)
    assert summary(base)["income"] == "0.00"
    with pytest.raises(AppError):
        classify(base, docs, [0], "include")
    view = authorize(base, docs)
    assert summary(view)["pending"] == 10 and summary(view)["income"] == "0.00"
    view = classify(view, docs, range(8), "include")
    view = classify(view, docs, [8], "exclude")
    assert summary(view)["income"] == "800.00" and summary(view)["pending"] == 1
    view = classify(view, docs, [0], "include")
    assert summary(view)["income"] == "800.00"
    view = classify(view, docs, [0], "reset")
    assert summary(view)["income"] == "700.00"
    docs.append(doc([row(11, 900)], "张三", PERSON, "new"))
    updated = run(docs, view)
    assert summary(updated)["income"] == "700.00" and summary(updated)["pending"] == 3
    assert not rows(updated)[-1]["included"]
    changed = reviewed_case_result(dict(CASE, company_name="另一企业"), docs, updated)
    assert summary(changed)["income"] == "0.00"
    revoked = apply(updated, docs, "select_accounts", account_ids=[])
    assert summary(authorize(revoked, docs))["income"] == "0.00"


def test_personal_to_company_remittance_is_counted_once():
    docs = [
        doc([row(1, 100000, "张三", "转入", PERSON)]),
        doc([row(2, 100000), row(3, -100000, COMPANY, "转账", CORP)], "张三", PERSON, "person"),
    ]
    view = authorize(run(docs), docs)
    view = classify(view, docs, [1], "include")
    assert rows(view)[0]["linked_id"] == rows(view)[2]["id"]
    assert summary(view)["raw_in"] == "200000.00"
    assert summary(view)["income"] == "100000.00" and summary(view)["corporate_share"] == "0.00"
    assert PERSON not in str(view["modules"]) and CORP not in str(rows(view))
    unlinked = link(view, docs, 0, 2, "reset")
    assert rows(unlinked)[0]["review_state"] == "pending"
    assert link(unlinked, docs, 0, 2, "transfer")["modules"]["bank_flow"]["income"] == "100000.00"


def test_partial_refunds_and_cumulative_limit():
    docs = [
        doc(
            [
                row(1, 100),
                row(2, -30, memo="退款"),
                row(3, -80, memo="退款"),
                row(4, -70, memo="冲正"),
            ]
        )
    ]
    base = run(docs)
    first = link(base, docs, 1, 0, "refund")
    assert summary(first)["income"] == "70.00" and summary(first)["expense"] == "0.00"
    assert (
        next(m["value"] for m in first["analysis"]["metrics"] if m["label"] == "经营回款金额")
        == "70.00"
    )
    with pytest.raises(AppError):
        link(first, docs, 2, 0, "refund")
    final = link(first, docs, 3, 0, "refund")
    assert summary(final)["income"] == "0.00"
    assert summary(link(final, docs, 3, 0, "reset"))["income"] == "70.00"


def test_conflicting_duplicates_missing_coverage_and_direction():
    original = doc([row(1, 100), row(2, 100, memo="贷款货款")])
    copied = doc([row(1, 100)], mid="copy")
    assert summary(run([original, copied]))["income"] == "100.00"
    conflict = doc([row(1, 200)], mid="other")
    v = run([original, copied, conflict])
    assert summary(v)["income"] == "0.00" and len([r for r in rows(v) if r.get("excluded")]) == 3
    malformed = doc(
        ["2025-01-01\t100\t收入\t货款", "2025-01-02\t-10\t收入\t货款"],
        header="交易日期\t金额\t方向\t摘要".replace("方向", "交易方向"),
    )
    bad = run([malformed])
    assert summary(bad)["warning_count"] and summary(bad)["raw_in"] == "0.00"
    assert summary(run([original]))["accounts"][0]["daily_average"] is None
    with pytest.raises(AppError):
        apply(
            v,
            [original, copied, conflict],
            "classify",
            transaction_ids=[rows(v)[1]["id"], str(uuid4())],
            mode="include",
            reason="测试",
        )


def test_monthly_coverage_and_template_values():
    meta = "账单期间：2025-01-01至2025-12-31\n期初余额：100\n期末余额：220"
    docs = [doc([row(1, 120, balance=220, day="2025-07-01")], meta=meta)]
    v = authorize(run(docs), docs, flow_basis="receipts")
    flow = summary(v)
    acc = flow["accounts"][0]
    assert len(acc["complete_months"]) == 12
    assert acc["daily_average"] == "160.49"
    assert acc["avg_in"] == "10.00" and len(flow["monthly"]) == 12
    assert flow["report"]["is_已提供银行流水"] == "1"
    assert flow["report"]["主要结算情况工行公账平均余额1"] == "160.49元"
    assert flow["report"]["收入走公司账户比例"] == "100.00%"
    assert "120.00元" in flow["report"]["流量"]
    data = assets(Path(__file__).parents[3] / "data/due-diligence/bank-forms")
    slots = layout(*data)["slots"]
    assert SLOTS <= slots.keys()
    case = dict(CASE, **deepcopy(v), materials=docs)
    draft = draft_view(case, slots)["draft"]
    xml = Document(BytesIO(render_document(*data, draft["values"], {}))).element.xml
    assert "160.49元" in xml and "120.00元" in xml
    edit = DraftUpdate(
        revision=1, changes={"流量": "调查人核定", "对销售收入真实性的调查和判断": "已经核对客户"}
    )
    manual = apply_draft(CASE, v, docs, edit, slots)
    changed = classify(manual, docs, [0], "exclude")
    assert changed["scope_overrides"]["流量"] == "调查人核定"
    assert {"流量", "对销售收入真实性的调查和判断"} <= set(summary(changed)["stale"])


def test_reverse_rows_and_broken_balance():
    meta = "交易期间：2025-01-01至2025-01-31\n期初余额：100"
    ordered = doc([row(2, -20, balance=130), row(1, 50, balance=150)], meta=meta)
    assert summary(run([ordered]))["accounts"][0]["daily_average"] == "130.00"
    gap = doc([row(1, 50, balance=150), row(2, -20, balance=110)], meta=meta)
    flow = summary(run([gap]))
    assert flow["accounts"][0]["daily_average"] is None
    assert flow["risks"][0]["message"] == "余额断点"
    assert not flow["report"]


def test_rebuild_page_after_material_selection_changes():
    case = dict(CASE, revision=5)
    docs = [doc([row(i, 100) for i in range(650)] + [row(700, -200)])]
    previous = run(docs)
    query = BankQuery(
        kind="transactions",
        revision=5,
        size=100,
        page=7,
        search="客户",
        start="2025-01-01",
        end="2025-01-01",
        direction="income",
        minimum=100,
        maximum=100,
        state="included",
    )
    page = unpublished_page(case, docs, previous, query)
    assert page["total"] == 650 and len(page["items"]) == 50
    assert page["items"][0]["number"] == "600"
    with pytest.raises(ValidationError):
        classify(previous, docs, range(501), "exclude")
    with pytest.raises(AppError):
        unpublished_page(dict(case, revision=6), docs, previous, query)
    for invalid in (dict(docs[0], included=False), dict(docs[0], type_id="M12")):
        assert unpublished_page(case, [invalid], previous, query)["total"] == 0
    docs.append(doc([row(800, 100)], mid="added"))
    assert unpublished_page(case, docs, previous, query)["total"] == 651


def test_missing_manual_refund_reopens_original_until_review():
    docs = [doc([row(1, 100)]), doc([row(2, -30, memo="退款")], mid="refund")]
    linked = link(run(docs), docs, 1, 0, "refund")
    remaining = docs[:1]
    pending = run(remaining, linked)
    assert summary(pending)["pending"] == 1 and summary(pending)["income"] == "0.00"
    assert summary(classify(pending, remaining, [0], "include"))["income"] == "100.00"


def test_missing_partial_refund_does_not_erase_other_confirmed_refunds():
    docs = [
        doc([row(1, 100)]),
        doc([row(2, -30, memo="退款")], mid="a"),
        doc([row(3, -20, memo="退款")], mid="b"),
    ]
    first = link(run(docs), docs, 1, 0, "refund")
    linked = link(first, docs, 2, 0, "refund")
    assert summary(linked)["income"] == "50.00"
    remaining = docs[:2]
    pending = run(remaining, linked)
    restored = classify(pending, remaining, [0], "include")
    assert summary(restored)["income"] == "70.00"
    assert rows(restored)[1]["linked_ids"] == [rows(restored)[0]["id"]]


def test_refund_cannot_precede_payment_on_same_day():
    docs = [
        doc(
            [row(1, 100, day="2025-01-01 15:00"), row(2, -100, day="2025-01-01 10:00", memo="退款")]
        )
    ]
    result = run(docs)
    assert summary(result)["income"] == "100.00" and summary(result)["pending"] == 1
    with pytest.raises(AppError):
        link(result, docs, 1, 0, "refund")
