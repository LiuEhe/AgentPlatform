"""合成案件覆盖七个专业模块、复核和征信撤权。"""

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.schemas.due_diligence import DraftUpdate
from app.services.client.due_diligence_service import apply_draft, draft_view

NAME = "示例制造有限公司"
CASE = dict(
    company_name=NAME, amount_wan="300", loan_type="流贷", customer_manager="调查人", phase="review"
)
SLOTS = {"需求合理性分析": "text"}


def material(kind, text):
    blocks = [dict(locator="第1页", text=text)]
    return dict(
        id=kind,
        type_id=kind,
        file_name=kind + ".pdf",
        suffix="pdf",
        included=True,
        status="complete",
        blocks=blocks,
        evidence=extract_evidence(kind, kind, blocks, company_name=NAME),
    )


def test_all_modules_revoke_with_shared_report_slot():
    docs = [
        material("M03", f"营业执照\n名称：{NAME}\n经营范围：设备制造"),
        material("M31", f"申请人：{NAME}\n申请金额：300万元\n用途：采购原料"),
        material(
            "M39",
            f"企业名称：{NAME}\n报表口径：单体\n报表期间：2025年\n营业收入：1000万元\n净利润：300万元",
        ),
        material(
            "M38",
            f"增值税纳税申报表\n纳税人名称：{NAME}\n纳税人识别号：91330100EXAMPLE001\n"
            "申报期间：2025年\n金额单位：万元\n项目\t本期数\n销售额\t980",
        ),
        material(
            "M11",
            f"银行流水\n户名：{NAME}\n账号：6225888899990000\n交易日期\t交易金额\t对方户名\t摘要\t流水号\n"
            "2025-02-03\t600000\t客户甲\t货款\t100",
        ),
        material(
            "M01",
            f"销售合同\n合同编号：XS-001\n供方：{NAME}\n需方：客户甲\n"
            "签订日期：2025年1月1日\n货物名称：设备\n含税总金额：100万元",
        ),
        material(
            "M21",
            f"企业信用报告\n主体名称：{NAME}\n报告日期：2026-01-20\n"
            "数据截至日：2025-12-31\n"
            "账户编号：A10001 机构：甲行 贷款余额：1500万元 授信额度：2000万元",
        ),
    ]

    def change(old, **action):
        return apply_draft(
            CASE, old, docs, DraftUpdate(revision=1, review_actions=[action]), SLOTS, "test"
        )

    def projection(result):
        return draft_view(dict(CASE, materials=docs, **result), SLOTS)["draft"]["values"].get(
            "需求合理性分析", ""
        )

    base = reviewed_case_result(CASE, docs, {})
    assert base["modules"]["bank_flow"]["accounts"]
    assert base["modules"]["business"]["contract_count"] == 1
    assert base["modules"]["finance"]["report_scope"] == "单体"
    assert base["modules"]["tax"]["filings"]
    assert base["modules"]["basic_diligence"]["count"]
    sid = base["modules"]["credit_report"]["subjects"][0]["id"]
    current = change(
        base,
        kind="credit_authorize",
        subject_id=sid,
        reference="TEST-1",
        agency="合成银行",
        scope="本案征信报告",
        purpose="信用核验",
        opinion="已核对",
        since="2020-01-01",
        until="2099-01-01",
    )
    for code, reason in [("F01", "已比照申请金额"), ("F05", "已比照存量债务")]:
        row = next(r for r in current["validation_items"] if r["code"] == code)
        if code == "F05":
            assert row["sources"][1]["value"] == "15000000.00"
        current = change(
            current, op="validation.confirm", id=row["id"], version=row["version"], reason=reason
        )
    assert "已比照存量债务" in projection(current)
    revoked = change(current, kind="credit_revoke", subject_id=sid)
    assert "已比照存量债务" not in projection(revoked)
    assert "已比照申请金额" in projection(revoked)
    assert "15000000.00" not in str(revoked["validation_items"])
    assert "已比照存量债务" not in str(revoked["modules"]["cross_validation"])
