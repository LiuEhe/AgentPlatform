import asyncio

import pytest

from app.agents.anti_money_laundering.graph.graph import build_aml_assessment_graph
from app.agents.anti_money_laundering.graph.state import AmlAssessmentContext
from app.agents.anti_money_laundering.nodes import extract, review
from app.agents.anti_money_laundering.schemas import AmlAssessmentInput, AmlScope
from app.core.errors import AppError
from app.schemas.conversation_turn import MaterialReference, TurnMaterial

from .test_transactions import ROWS, SCOPE, ledger_material


def assess(
    monkeypatch, classifier, *, content="开户账号 000100\n\n已经核对退款凭证。",
    rows=ROWS, supporting=(), extracted=(),
):
    async def model_extract(model, prompt, variables, **kwargs):
        return {"facts": list(extracted)}

    async def model_assess(model, prompt, variables, **kwargs):
        return classifier(variables)

    monkeypatch.setattr(extract, "invoke_prompt", model_extract)
    monkeypatch.setattr(review, "invoke_prompt", model_assess)
    source = TurnMaterial(
        ref=MaterialReference(kind="document", id="diligence"),
        title="尽调.pdf", content=content,
    )
    request = AmlAssessmentInput(
        scope=AmlScope(**SCOPE), ledger=ledger_material(rows), diligence=source,
        supporting=supporting,
    )
    graph = build_aml_assessment_graph()
    context = AmlAssessmentContext(object())
    result = asyncio.run(graph.ainvoke({"request": request}, context=context))
    return result["outcome"]


def test_ambiguous_ocr_account_returns_material_request(monkeypatch):
    def unexpected(_):
        pytest.fail("blocking account discrepancy must not invoke assessment")

    result = assess(monkeypatch, unexpected, content="## 第 1 页（OCR）\n开户账号 000190")
    assert result.verdict == "insufficient_evidence"


def test_unknown_or_out_of_scope_evidence_fails(monkeypatch):
    with pytest.raises(AppError) as raised:
        assess(monkeypatch, lambda _: {
            "verdict": "suspected",
            "items": [{"finding_id": "F1", "disposition": "unexplained",
                       "reason": "无法解释", "evidence_ids": ["other-session"]}],
        })
    assert raised.value.code == "AGENT_OUTPUT_INVALID"


def test_audit_opinion_alone_cannot_set_verdict(monkeypatch):
    assert assess(monkeypatch, lambda _: {"verdict": "suspected", "items": []}).verdict == (
        "insufficient_evidence"
    )


def test_clean_ledger_can_be_reviewed(monkeypatch):
    result = assess(monkeypatch, lambda _: {"verdict": "no_clear_suspicion", "items": []})
    assert result.verdict == "no_clear_suspicion"
    assert "1,000.00" in result.markdown


def test_diligence_counterparty_number_does_not_establish_subject(monkeypatch):
    def unexpected(_):
        pytest.fail("counterparty identity must not establish the primary account")

    result = assess(monkeypatch, unexpected, content="调查主体账号 000190\n交易对方账号 000100")
    assert result.verdict == "insufficient_evidence"


def test_verified_subject_gap_blocks_the_model_and_stays_visible(monkeypatch):
    def unexpected(_):
        pytest.fail("a critical gap must block assessment")

    result = assess(
        monkeypatch, unexpected, content="开户账号 000100\n\n客户身份无法核实",
        extracted=({
            "category": "gap", "evidence_id": "diligence:T1", "quote": "客户身份无法核实",
            "value": "待补身份资料",
        },),
    )
    assert result.verdict == "insufficient_evidence"
    assert "客户身份无法核实" in result.markdown


def test_confirmed_support_can_resolve_an_ocr_discrepancy_for_the_same_subject(monkeypatch):
    source = TurnMaterial(
        ref=MaterialReference(kind="document", id="registration"),
        title="核验的开户资料.docx", content="客户姓名 申初\n\n开户账号 000100",
    )
    ledger_rows = tuple((*row, "申初") for row in ROWS)
    result = assess(
        monkeypatch, lambda _: {"verdict": "no_clear_suspicion", "items": []},
        content="## 第 1 页（OCR）\n客户姓名 申初\n开户账号 001000", rows=ledger_rows,
        supporting=(source,),
    )
    assert result.verdict == "no_clear_suspicion"

    def unexpected(_):
        pytest.fail("supporting document belongs to another subject")

    result = assess(
        monkeypatch, unexpected, content="## 第 1 页（OCR）\n客户姓名 陆一\n开户账号 001000",
        rows=ledger_rows, supporting=(source,),
    )
    assert result.verdict == "insufficient_evidence"


def test_budget_exhaustion_stops_complete_verdict(monkeypatch):
    def unexpected(_):
        pytest.fail("incomplete extraction must not invoke assessment")

    result = assess(monkeypatch, unexpected, content="开户账号 000100\n\n" + "材料" * 40_000)
    assert result.verdict == "insufficient_evidence"


def test_missing_finding_blocks_no_clear_suspicion(monkeypatch):
    first = list(ROWS[1])
    first[9] = "没有关联号的原路退款"
    first[10] = "否"
    first[12] = "退款"
    result = assess(
        monkeypatch, lambda _: {"verdict": "no_clear_suspicion", "items": []},
        rows=(ROWS[0], first),
    )
    assert result.verdict == "insufficient_evidence"
