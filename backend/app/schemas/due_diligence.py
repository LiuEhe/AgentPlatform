"""Contracts for the credit due diligence workbench."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

AGENT_ID = "due_diligence"
MIB = 1024 * 1024
MAX_MATERIALS = 64
MAX_MATERIAL_BYTES = 32 * MIB
MAX_CASE_BYTES = 128 * MIB
MATERIAL_SUFFIXES = frozenset({"docx", "jpg", "pdf", "xlsx"})
TemplateCode = Literal["template1", "template2", "template3"]
LOAN_TYPE = "流动资金贷款"
LoanType = Literal["流动资金贷款"]
MaterialType = Annotated[str, StringConstraints(pattern=r"^M[0-9]{2}$")]
Revision = Annotated[int, Field(ge=0)]


def template_for(amount: Decimal) -> TemplateCode:
    if not amount.is_finite() or not 0 < amount <= 1000 or amount.as_tuple().exponent < -2:
        raise ValueError("申请金额须大于 0 且不超过 1,000 万元，最多两位小数")
    if amount <= 50:
        return "template1"
    return "template2" if amount <= 200 else "template3"


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CaseDetails(RequestModel):
    company_name: str = Field(min_length=2, max_length=150)
    amount_wan: str = Field(pattern=r"^[0-9]{1,4}(?:\.[0-9]{1,2})?$")
    loan_type: LoanType

    @field_validator("amount_wan")
    @classmethod
    def validate_amount(cls, value: str) -> str:
        template_for(Decimal(value))
        return value

    @field_validator("company_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("客户名称包含不支持的字符")
        return value


class CaseCreate(CaseDetails):
    client_request_id: UUID


class CaseUpdate(CaseDetails):
    revision: Revision


class MockCreditAccount(BaseModel):
    institution: str
    kind: str
    status: Literal["正常", "逾期"]
    balance_yuan: Decimal = Field(ge=0)
    overdue_yuan: Decimal = Field(ge=0)


class MockShareholder(BaseModel):
    name: str
    share_percent: Decimal = Field(ge=0, le=100)


class MockOwnership(BaseModel):
    actual_controller: str
    shareholders: tuple[MockShareholder, ...]


class MockCreditLookup(BaseModel):
    source: Literal["mock"] = "mock"
    subject_name: str
    report_date: date
    accounts: tuple[MockCreditAccount, ...]
    ownership: MockOwnership


class MaterialUpdate(RequestModel):
    revision: Revision
    type_id: MaterialType | None = None
    included: bool | None = None


class RunRequest(RequestModel):
    revision: Revision
    client_request_id: UUID
    action: Literal["recognize", "retry", "reassess"]
    model_id: str | None = Field(default=None, max_length=64)
    material_ids: list[UUID] = Field(default_factory=list, max_length=MAX_MATERIALS)


class ReviewField(RequestModel):
    field_key: str = Field(min_length=1, max_length=150)
    value: str = Field(min_length=1, max_length=5000)
    evidence_ids: list[str] = Field(max_length=32)


class ReviewUpdate(RequestModel):
    revision: Revision
    fields: list[ReviewField] = Field(min_length=1, max_length=318)


class AnalysisEdit(RequestModel):
    revision: Revision
    kind: Literal["question", "chapter", "transaction"]
    key: str = Field(min_length=1, max_length=180)
    text: str = Field(default="", max_length=3000)
    status: Literal["待核实", "已说明", "已补件", "已解决"] = "待核实"
    confirmed: bool = False


class ReportConfirmation(RequestModel):
    revision: Revision
    client_request_id: UUID
    kind: Literal["draft", "formal"]
    reviewed: Literal[True]
