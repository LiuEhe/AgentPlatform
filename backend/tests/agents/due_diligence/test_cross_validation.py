import pytest

from app.agents.due_diligence.credit import extract_evidence, reviewed_case_result
from app.core.errors import AppError
from app.schemas.due_diligence import DiligenceReview
from app.services.client.due_diligence_review import apply_review

CASE = dict(company_name="示例有限公司", amount_wan="300")


def analyze(amount="980", scope="单体", old=None, period="2025年"):
    docs = []
    for kind, body in (
        ("M31", "申请人：示例有限公司\n申请金额：300万元"),
        (
            "M39",
            f"企业名称：示例有限公司\n报表口径：{scope}\n报表期间：2025年\n营业收入：1000万元\n净利润：300万元",
        ),
        (
            "M38",
            f"增值税纳税申报表\n纳税人名称：示例有限公司\n纳税人识别号：91330100EXAMPLE001\n申报期间：{period}\n金额单位：万元\n项目\t本期数\n销售额\t{amount}",
        ),
    ):
        blocks = [dict(text=body, locator="第一页")]
        docs.append(
            dict(
                id=kind,
                type_id=kind,
                blocks=blocks,
                file_name=kind + ".pdf",
                included=True,
                status="complete",
                evidence=extract_evidence(kind, kind, blocks),
            )
        )
    return reviewed_case_result(CASE, docs, old or {})


def find(result, code):
    return next(r for r in result["validation_items"] if r["code"] == code)


def confirm(result, code):
    row = find(result, code)
    action = DiligenceReview(
        op="validation.confirm",
        reason="已核对收入范围",
        id=row["id"],
        version=row["version"],
        aligned=code == "B01",
    )
    apply_review(action, result, result, "user", 1)


def test_aligned_basis_recalculation_and_invalidation():
    initial = analyze()
    assert len(set(r["code"] for r in initial["validation_items"])) == 30
    assert not initial["modules"]["cross_validation"]["findings"]
    assert find(initial, "B01")["difference"] is None
    confirm(initial, "B01")
    confirm(initial, "F01")
    reviewed = analyze(old=initial)
    row = find(reviewed, "B01")
    assert row["difference"] == "200000.00" and row["rate"] == "2.04" and row["review"] == "已核实"
    changed = analyze("970", old=reviewed)
    assert find(changed, "B01")["review"] == "已失效"
    assert find(changed, "F01")["review"] == "已核实"
    assert not find(analyze(old=changed), "B01")["reason"]


@pytest.mark.parametrize("scope,period", [("合并", "2025年"), ("单体", "2025年3月")])
def test_reject_incomparable(scope, period):
    result = analyze(scope=scope, period=period)
    assert not find(result, "B01")["alignable"]
    with pytest.raises(AppError):
        confirm(result, "B01")


def test_no_restricted_credit_or_unsupported_ratio():
    result = analyze("0")
    assert all(
        r["status"] == "资料不足" for r in result["validation_items"] if r["category"] == "D"
    )
    if find(result, "B01")["alignable"]:
        confirm(result, "B01")
    assert find(analyze("0", old=result), "B01")["rate"] is None


def test_model_priority_is_restricted_to_known_references(monkeypatch):
    import asyncio
    import json
    from types import SimpleNamespace

    from app.agents.due_diligence.subagents import review_guidance

    result = analyze()
    before = str(result["validation_items"])

    async def invoke(model, schema, instruction, payload):
        assert "示例有限公司" not in payload and "9800000" not in payload
        ids = list(json.loads(payload))
        return schema(references=[ids[0] if model == "valid" else "unknown"])

    monkeypatch.setattr(review_guidance, "call_material_model", invoke)

    async def run():
        context = SimpleNamespace(model="invalid", model_slots=asyncio.Semaphore(1))
        await review_guidance.guide(result, context)
        assert "evaluation" not in result["modules"]["cross_validation"]
        context.model = "valid"
        await review_guidance.guide(result, context)
        assert "优先核实" in result["modules"]["cross_validation"]["evaluation"]

    asyncio.run(run())
    assert str(result["validation_items"]) == before
