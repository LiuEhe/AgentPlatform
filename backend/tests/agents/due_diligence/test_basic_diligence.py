import pytest

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.core.errors import AppError
from app.schemas.due_diligence import DiligenceReview
from app.services.client.due_diligence_review import apply_review

CASE = dict(company_name="示例有限公司", amount_wan="300")


def doc(kind, text):
    blocks = [dict(locator="第 1 页", text=text)]
    return dict(
        id=kind,
        type_id=kind,
        blocks=blocks,
        file_name=kind + ".pdf",
        included=True,
        status="complete",
        evidence=extract_evidence(kind, kind, blocks),
    )


def test_share_rows_same_amount_are_distinct():
    charter = doc(
        "M04",
        "公司名称：示例有限公司\n注册资本：1000万元\n股东名称\t认缴出资额\t出资比例\n甲\t500万元\t50%\n乙\t500万元\t50%",
    )
    result = reviewed_case_result(CASE, [charter], {})
    totals = result["modules"]["basic_diligence"]["totals"]
    assert totals[0]["ratio"] == "100" and totals[0]["capital"] == "10000000"
    assert "实际控制人" not in result["fields"]
    assert "实缴出资额" not in result["basic_details"]["basic_shareholders"][0]


def test_role_expires_and_requires_independent_identity():
    charter = doc("M04", "公司名称：示例有限公司\n实际控制人：甲乙")
    person = doc("M05", "姓名：甲乙\n公民身份号码：110101199001010017\n有效期限：长期")
    result = reviewed_case_result(CASE, [charter, person], {})
    role = next(r for r in result["basic_details"]["fields"] if r["key"] == "实际控制人")
    action = DiligenceReview(
        op="basic.bind_role",
        id=role["id"],
        version=role["version"],
        evidence_id=role["options"][0]["id"],
        reason="已核对",
    )
    apply_review(action, result, result, "user", 1)
    assert reviewed_case_result(CASE, [charter, person], result)["fields"]["实际控制人"][
        "confirmed"
    ]
    changed = reviewed_case_result(CASE, [charter], result)
    assert not changed["fields"]["实际控制人"]["confirmed"]
    assert changed["basic_details"]["fields"][-1]["review"] == "已失效"
    expired = doc(
        "M05", "姓名：甲乙\n公民身份号码：110101199001010017\n有效期限：2010-01-01至2019-01-01"
    )
    result = reviewed_case_result(CASE, [charter, expired], {})
    with pytest.raises(AppError):
        apply_review(
            action.model_copy(
                update={
                    "version": next(
                        r["version"]
                        for r in result["basic_details"]["fields"]
                        if r["key"] == "实际控制人"
                    )
                }
            ),
            result,
            result,
            "user",
            1,
        )


@pytest.mark.parametrize("status,allowed", [("查询失败", False), ("已完成", True)])
def test_judicial_scope_and_failed_search(status, allowed):
    judicial = doc(
        "M49",
        f"查询主体：示例有限公司\n查询日期：2025-08-10\n查询范围：执行信息\n查询状态：{status}\n查询结果：无记录",
    )
    fields = reviewed_case_result(CASE, [judicial], {})["fields"]
    assert ("借款人涉诉情况" in fields) == allowed
    if allowed:
        assert "执行信息" in fields["借款人涉诉情况"]["value"]


def test_no_approval_as_request_or_other_subject():
    approval = doc("M31", "申请人：示例有限公司\n审批额度：300万元\n审批利率：3%")
    other = doc("M03", "名称：其他企业\n注册资本：50万元")
    result = reviewed_case_result(CASE, [approval, other], {})
    assert "注册资本" not in result["fields"]
    assert "申请授信额度" not in result["fields"]
    assert next(r for r in result["validation_items"] if r["code"] == "F01")["difference"] is None


def test_foreign_application_excluded_from_yuan_comparison():
    request = doc("M31", "申请人：示例有限公司\n币种：美元\n申请授信额度：300万元")
    result = reviewed_case_result(CASE, [request], {})
    assert "申请授信额度" not in result["fields"]
    assert next(r for r in result["validation_items"] if r["code"] == "F01")["difference"] is None
    assert any("币种" in warning for warning in result["modules"]["basic_diligence"]["warnings"])
