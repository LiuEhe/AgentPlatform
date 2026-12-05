"""Application operations for review and execution."""

from app.agents.due_diligence.credit import assess_case, scoped_sources, validate_review_value
from app.core.errors import AppError


class DueDiligenceService:
    def __init__(self, store, conversations):
        self.store = store
        self.conversations = conversations

    async def start_run(self, actor, case_id, request):
        return await self.conversations.submit_diligence(actor, str(case_id), request)

    async def save_review(self, actor, case_id, request):
        return await self.store.save_review(actor, case_id, request, self._review)

    @staticmethod
    def _review(case, previous, materials, edits):
        fields = dict(previous.get("fields", {}))
        evidence = scoped_sources(previous.get("evidence", []), case["company_name"])
        if len({edit.field_key for edit in edits}) != len(edits):
            raise AppError("INVALID_CONVERSATION_INPUT", "一次只能修改同一字段一次", 422)
        for edit in edits:
            if edit.field_key not in fields or not validate_review_value(
                edit.field_key,
                edit.value,
                edit.evidence_ids,
                evidence,
            ):
                raise AppError("INVALID_CONVERSATION_INPUT", "修订字段和所选证据不一致", 422)
            old = fields.get(edit.field_key, {})
            fields[edit.field_key] = {
                "value": edit.value,
                "reason": edit.reason,
                "evidence_ids": edit.evidence_ids,
                "source": "manual",
                "confirmed": True,
                "original_value": old.get("original_value", old.get("value")),
            }
        return {**previous, "fields": fields, **assess_case(case, materials, fields)}
