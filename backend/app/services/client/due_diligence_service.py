"""Application operations for review and execution."""

from datetime import date
from decimal import Decimal

from app.agents.due_diligence.credit import (
    recognized_evidence,
    reviewed_case_result,
    scoped_sources,
    validate_review_value,
)
from app.agents.due_diligence.nodes.analysis import apply_analysis_edit
from app.agents.due_diligence.nodes.credit_review import MANUAL_FIELD_KEYS
from app.core.errors import AppError
from app.schemas.due_diligence import (
    MockCreditAccount,
    MockCreditLookup,
    MockOwnership,
    MockShareholder,
)


def lookup_mock_credit(subject_name: str) -> MockCreditLookup:
    return MockCreditLookup(
        subject_name=subject_name,
        report_date=date(2026, 12, 1),
        ownership=MockOwnership(
            actual_controller="示例控制人甲",
            shareholders=(
                MockShareholder(name="示例控制人甲", share_percent=Decimal("70.00")),
                MockShareholder(name="示例股东乙", share_percent=Decimal("30.00")),
            ),
        ),
        accounts=(
            MockCreditAccount(
                institution="示例银行甲",
                kind="流动资金贷款",
                status="正常",
                balance_yuan=Decimal("120000.00"),
                overdue_yuan=Decimal("0.00"),
            ),
            MockCreditAccount(
                institution="示例银行乙",
                kind="经营贷款",
                status="逾期",
                balance_yuan=Decimal("35000.00"),
                overdue_yuan=Decimal("1200.00"),
            ),
        ),
    )


class DueDiligenceService:
    def __init__(self, store, conversations):
        self.store = store
        self.conversations = conversations

    async def read_case(self, actor, case_id):
        case = await self.store.read(actor, case_id, reviewed_case_result)
        if case["phase"] != "archived" and case["company_name"]:
            case["credit_lookup"] = lookup_mock_credit(case["company_name"]).model_dump(mode="json")
        return case

    async def start_run(self, actor, case_id, request):
        return await self.conversations.submit_diligence(actor, str(case_id), request)

    async def save_review(self, actor, case_id, request):
        return await self.store.save_review(
            actor,
            case_id,
            request,
            lambda case, old, materials, payload: self._review(
                case, old, materials, payload.fields
            ),
            reviewed_case_result,
        )

    async def edit_analysis(self, actor, case_id, request):
        return await self.store.save_review(
            actor,
            case_id,
            request,
            apply_analysis_edit,
            reviewed_case_result,
        )

    @staticmethod
    def _review(case, previous, materials, edits):
        fields = dict(previous.get("fields", {}))
        evidence = scoped_sources(recognized_evidence(materials), case["company_name"])
        if len({edit.field_key for edit in edits}) != len(edits):
            raise AppError("INVALID_CONVERSATION_INPUT", "一次只能修改同一字段一次", 422)
        for edit in edits:
            if edit.field_key not in fields and edit.field_key not in MANUAL_FIELD_KEYS:
                raise AppError("INVALID_CONVERSATION_INPUT", "该字段不在案件审阅范围内", 422)
            if edit.evidence_ids and not validate_review_value(
                edit.field_key,
                edit.value,
                edit.evidence_ids,
                evidence,
            ):
                raise AppError("INVALID_CONVERSATION_INPUT", "修订字段和所选证据不一致", 422)
            old = fields.get(edit.field_key, {})
            fields[edit.field_key] = {
                "value": edit.value,
                "evidence_ids": edit.evidence_ids,
                "source": "manual",
                "confirmed": True,
                "original_value": old.get("original_value", old.get("value")),
            }
        result = {**previous, "fields": fields}
        if case["phase"] == "collecting":
            return result
        return reviewed_case_result(case, materials, result)
