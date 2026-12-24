import asyncio
import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.agents.due_diligence.subagents.credit_report.calculations.reconcile import check
from app.agents.due_diligence.subagents.credit_report.graph import graph
from app.agents.due_diligence.subagents.credit_report.schemas import COMPANY, CONTROL, OWNER
from app.core.errors import AppError
from app.schemas.due_diligence import CreditQuery, DraftUpdate
from app.services.client.due_diligence_credit import page_for
from app.services.client.due_diligence_service import apply_draft

NAME = "示例授信企业"
CASE = dict(company_name=NAME, phase="review", amount_wan="100")
AUTH = dict(
    reference="TEST-1",
    agency="合成银行",
    scope="本案征信报告",
    purpose="信用核验",
    opinion="已核对",
    since="2020-01-01",
    until="2099-01-01",
)


def material(text, mid="m", kind="M21"):
    blocks = [dict(locator="第1页", text=text)]
    return dict(
        id=mid,
        file_name=mid + ".pdf",
        blocks=blocks,
        type_id=kind,
        status="complete",
        included=True,
        evidence=extract_evidence(mid, kind, blocks),
    )


def report(extra="", mid="m", amount=1500, issued="2026-01-20"):
    return material(
        f"企业信用报告\n主体名称：{NAME}\n"
        f"报告日期：{issued}\n数据截至日：2025-12-31\n"
        f"账户编号：A10001 机构：甲行 贷款余额：{amount}万元 "
        "授信额度：2000万元 已用额度：1000万元\n" + extra,
        mid,
    )


def change(mats, previous, op, index=0, **kwargs):
    sid = subject(previous, index)["id"]
    payload = DraftUpdate(
        revision=1, review_actions=[dict(kind="credit_" + op, subject_id=sid, **kwargs)]
    )
    return apply_draft(CASE, previous, mats, payload, {}, user="test")


def subject(result, i=0):
    return result["modules"]["credit_report"]["subjects"][i]


def authorize(mats, **extra):
    return change(mats, reviewed_case_result(CASE, mats, {}), "authorize", **(AUTH | extra))


def test_authority_expiry_and_semantic_isolation():
    mats = [report("当前逾期金额：3200元\n第1页 共3页")]
    before = reviewed_case_result(CASE, mats, {})
    assert not before["modules"]["credit_report"]["slots"]
    assert before["evidence"] == []
    result = authorize(mats)
    s = subject(result)
    assert s["metrics"]["balance"] == "15000000.00"
    assert s["metrics"]["usage"] == "50.00"
    assert "高风险·待复核" in result["modules"]["credit_report"]["slots"][COMPANY]
    assert any("缺少页码" in w for w in s["warnings"])
    result = change(mats, result, "policy", enterprise_days=1)
    if (date.today() - date(2026, 1, 20)).days > 1:
        s = subject(result)
        assert s["expired"] and not s["eligible"]
        result = change(
            mats,
            result,
            "accept_stale",
            report_id=s["report_id"],
            opinion="核对采用",
            basis_version=s["expiry_basis"],
        )
        assert subject(result)["eligible"]
    revoked = change(mats, result, "revoke")
    assert not revoked["modules"]["credit_report"]["slots"]
    assert not subject(revoked)["metrics"]


def test_ocr_account_lines_stay_on_their_page():
    text = f"企业信用报告\n主体名称：{NAME}\n报告日期：2025-12-31\n"
    m = material(
        text + "账户编号：A1001\n授信机构：甲行\n余额：120万元\n账户编号：A1002\n余额：30万元"
    )
    result = authorize([m])
    s = subject(result)
    accounts = result["credit_detail"][s["id"]]["accounts"]
    assert len(accounts) == 2 and accounts[0]["institution"] == "甲行"
    assert s["metrics"]["balance"] == "1500000.00"


def test_same_day_correction_and_manual_version():
    a = report("报告编号：A")
    b = report("报告编号：B", "b", 1650)
    mats = [a, b]
    r = authorize(mats)
    assert subject(r)["version_conflict"] and subject(r)["metrics"]["balance"] is None
    selected = change(
        mats, r, "select_report", report_id=subject(r)["reports"][1]["id"], opinion="已核实采用版本"
    )
    assert subject(selected)["metrics"]["balance"] == "16500000.00"
    mats[1] = report("报告编号：B\n替代报告编号：A", "b", 1650)
    assert subject(authorize(mats))["metrics"]["balance"] == "16500000.00"


def test_person_roles_shared_limits_and_sections():
    personal = material(
        "个人信用报告\n姓名：合成人\n证件号码：123456789012345678\n"
        "报告日期：2025-12-31\n"
        "账户编号：C12345 共享额度编号：P 额度：8000元 余额：1000元\n"
        "账户编号：C23456 共享额度编号：P 额度：8000元 余额：3000元\n"
        "账户编号：C12345 还款月份：2025-03 还款状态：逾期\n"
        "账户编号：C23456 还款月份：2025-03 还款状态：逾期"
    )
    mats = [personal]
    r = reviewed_case_result(CASE, mats, {})
    assert not subject(r)["bound"]
    r = change(mats, r, "bind_subject", roles=["实际控制人", "自然人股东"], opinion="章程核实")
    r = change(mats, r, "authorize", **AUTH)
    s = subject(r)
    grid = page_for(r, CreditQuery(kind="credit_grid", subject_id=s["id"], revision=1))["items"]
    assert len(grid) == 2 and len(grid[0]["cells"]) == 24
    assert grid[0]["cells"][-10]["status"] == "逾期"
    assert grid[1]["cells"][-1]["status"] == "未披露"
    assert s["metrics"]["overdue_months"] == 1
    assert s["metrics"]["overdue_account_months"] == 2
    assert s["metrics"]["limit"] == "8000.00"
    assert s["metrics"]["balance"] == "4000.00"
    out = r["modules"]["credit_report"]
    assert CONTROL in out["slots"] and OWNER not in out["slots"]
    assert "123456789012345678" not in json.dumps(out)
    r = change(mats, r, "confirm_section", basis_version=s["basis_version"], text="需核对")
    assert subject(r)["confirmed"]
    evidence = next(x for x in r["credit_detail"][s["id"]]["evidence"] if "余额" in x["fields"])
    r = change(
        mats,
        r,
        "correct_fact",
        basis_version=s["basis_version"],
        field="余额",
        value="500元",
        evidence_id=evidence["id"],
        opinion="对照第1页",
    )
    assert subject(r)["stale"] and not r["modules"]["credit_report"]["sections"]


def test_risk_transactions_and_pages():
    mats = [report("当前逾期金额：300元\n历史逾期次数：2")]
    r = authorize(mats)
    s = subject(r)
    q = CreditQuery(kind="credit_risks", subject_id=s["id"], revision=1)
    items = [dict(id=x["id"], basis_version=x["basis_version"]) for x in page_for(r, q)["items"]]
    assert len(items) == 2
    with pytest.raises(AppError):
        change(mats, r, "review_risks", items=items, opinion="核实")
    with pytest.raises(AppError):
        change(mats, r, "review_risks", items=items[:1])
    r = change(mats, r, "review_risks", items=items[:1], opinion="已核实")
    assert subject(r)["pending"] == {"medium": 1}


def test_manual_credit_text_is_invalidated_on_revoke():
    mats = [report("当前逾期金额：300元")]
    state = authorize(mats)
    updated = apply_draft(
        CASE,
        state,
        mats,
        DraftUpdate(revision=1, changes={COMPANY: "已对照核实"}),
        {COMPANY: "text"},
        user="test",
    )
    assert updated["scope_overrides"][COMPANY] == "已对照核实"
    assert any("待复核" in n for n in updated["modules"]["credit_report"]["notes"])
    revoked = change(mats, updated, "revoke")
    assert COMPANY not in revoked["scope_overrides"]
    assert COMPANY in revoked["modules"]["credit_report"]["stale_slots"]


def test_conflicting_enterprise_ids_do_not_share_authorization():
    mats = [
        report(),
        report("统一社会信用代码：A12345678901234567", "b", issued="2025-01-01"),
        report("统一社会信用代码：B12345678901234567", "c", issued="2024-01-01"),
    ]
    assert subject(reviewed_case_result(CASE, mats, {}))["conflict"]
    with pytest.raises(AppError):
        authorize(mats)


def test_page_identity_and_negated_values():
    blocks = [
        {"locator": f"图 1 OCR 行 {i}", "quality": "ocr", "text": v}
        for i, v in enumerate(["企业信用报告", "主体名称：示例"])
    ]
    assert graph.page_blocks(blocks) == [
        dict(locator="图 1", quality="ocr", text="企业信用报告\n主体名称：示例")
    ]
    assert not graph.supported("逾期", "无逾期")
    assert not graph.supported("500", "金额1500元")
    assert not graph.supported("1500", "金额1500万元")


def test_parameterized_concentration_does_not_invalidate_high_risk_review():
    mats = [report("当前逾期金额：50元")]
    result = authorize(mats)
    sid = subject(result)["id"]
    item = result["credit_detail"][sid]["risks"][0]
    result = change(
        mats,
        result,
        "review_risks",
        items=[dict(id=item["id"], basis_version=item["basis_version"])],
        opinion="核实原件",
    )
    result = change(mats, result, "policy", concentration=60)
    assert subject(result)["pending"] == {"medium": 1}
    assert [r["rule"] for r in result["credit_detail"][sid]["risks"]] == ["H01", "M03"]


def test_withdrawn_authorization_document_invalidates_use():
    form = material("征信查询授权书\n授权人：" + NAME, "authorization", "M32")
    mats = [report(), form]
    reference = form["evidence"][0]["credit"]["id"]
    result = authorize(mats, reference="", document=reference)
    assert subject(result)["authorized"]
    form["included"] = False
    assert not subject(reviewed_case_result(CASE, mats, result))["authorized"]


def test_payment_split_bridge():
    finance = {
        "report_scope": "单体",
        "scopes": {
            "单体": {
                "periods": ["2025"],
                "cells": [
                    dict(period="2025", label=k, value=v)
                    for k, v in [("短期借款", "1000万元"), ("长期借款", "500万元")]
                ],
            }
        },
    }
    flow = {
        "summary": {
            "accounts": [
                dict(
                    selected=True,
                    role="corporate",
                    id="a",
                    start="2025-12-01",
                    end="2026-01-31",
                    warnings=[],
                )
            ]
        },
        "transactions": [
            dict(
                account_id="a",
                id=i,
                date="2026-01-04",
                amount=v,
                number=i,
                category=c,
                start="2026-01-01",
                end="2026-01-31",
            )
            for i, v, c in [("1", "4000000", "贷款入账"), ("2", "-1050000", "融资还款")]
        ],
    }
    source = dict(id="r", as_of="2026-01-20", multiple_dates=False)
    data = dict(metrics=dict(balance="18000000"), warnings=[], lists=dict(payments=[]))
    before = check(finance, flow, source, data, {})
    assert before["difference"] is None
    changes = {
        x["id"]: {"principal": v}
        for x, v in zip(before["changes"], ["4000000", "1000000"], strict=True)
    }
    assert check(finance, flow, source, data, changes)["difference"] == "0.00"
    auto = {before["changes"][0]["id"]: {"principal": "4000000"}}
    data["lists"]["payments"] = [
        dict(id="s", serial="2", date="2026-01-04", principal="1000000", interest="50000", fee="0")
    ]
    assert check(finance, flow, source, data, auto)["difference"] == "0.00"
    for t in flow["transactions"]:
        t["start"] = "2026-01-04"
    assert check(finance, flow, source, data, auto)["difference"] is None


def test_authorized_model_fallback_and_unverified_exclusion(monkeypatch):
    mats = [report(), material("个人信用报告\n姓名：合成未授权\n报告日期：2025-12-31", "x")]
    state = authorize(mats, external=True)
    calls = []

    async def factory(external):
        return external, True, "fake"

    async def probe(model, schema, prompt, content):
        calls.append((model, content))
        if not model:
            raise TimeoutError()
        return {"entries": []}

    monkeypatch.setattr(graph, "call_material_model", probe)

    async def run():
        context = SimpleNamespace(
            resources=SimpleNamespace(credit_models=factory),
            stage=lambda _: None,
            model_slots=asyncio.Semaphore(2),
        )
        await graph.recognize_reports(
            {**CASE, "result": json.dumps(state)}, mats, {"m", "x"}, context
        )

    asyncio.run(run())
    assert [c[0] for c in calls] == [False, True]
    assert all("合成未授权" not in c[1] for c in calls)
