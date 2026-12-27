"""Contracts for the credit due diligence workbench."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

AGENT_ID = "due_diligence"
MIB = 1024 * 1024
MAX_MATERIALS = 64
MAX_MATERIAL_BYTES = 32 * MIB
MAX_CASE_BYTES = 128 * MIB
IMAGE_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}
MATERIAL_SUFFIXES = frozenset({"docx", *IMAGE_FORMATS, "pdf", "xlsx"})
MATERIAL_FORMAT_HINT = "只支持 DOCX、XLSX、PDF、JPG、JPEG 和 PNG"
LOAN_TYPE = "流动资金贷款"
LoanType = Literal["流动资金贷款"]
MaterialType = Annotated[str, StringConstraints(pattern=r"^M[0-9]{2}$")]
Revision = Annotated[int, Field(ge=0)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CaseDetails(RequestModel):
    company_name: str = Field(min_length=2, max_length=150)
    amount_wan: str = Field(pattern=r"^[0-9]{1,4}(?:\.[0-9]{1,2})?$")
    loan_type: LoanType
    customer_manager: str = Field(min_length=1, max_length=80)

    @field_validator("amount_wan")
    @classmethod
    def validate_amount(cls, value: str) -> str:
        if not 0 < Decimal(value) <= 1000:
            raise ValueError("申请金额须大于 0 且不超过 1000 万元")
        return value

    @field_validator("company_name", "customer_manager")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("名称包含不支持的字符")
        return value


class CaseCreate(CaseDetails):
    client_request_id: UUID


class CaseUpdate(CaseDetails):
    revision: Revision


class MaterialUpdate(RequestModel):
    revision: Revision
    type_id: MaterialType | None = None
    included: bool | None = None


class RunRequest(RequestModel):
    revision: Revision
    client_request_id: UUID
    action: Literal["recognize", "retry", "analyze"]
    model_id: str | None = Field(default=None, max_length=64)
    material_ids: list[UUID] = Field(default_factory=list, max_length=MAX_MATERIALS)


class FinanceEdit(RequestModel):
    scope: str = Field(min_length=1, max_length=80)
    statement: Literal["资产负债表", "利润表", "现金流量表"]
    period: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    operation: Literal["set", "clear", "reset"]
    value: str | None = Field(default=None, pattern=r"^-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,4})?$")

    @model_validator(mode="after")
    def check_operation(self):
        if (self.operation == "set") != (self.value is not None):
            raise ValueError("仅填值操作需要金额（万元）")
        return self


class TaxSelection(RequestModel):
    year: int = Field(ge=1900, le=2199, strict=True)
    date_basis: Literal["treasury", "period"]
    amount_basis: Literal["net", "gross"]
    subject_ids: list[Annotated[str, Field(pattern=r"^[0-9a-f]{24}$")]] = Field(
        min_length=1, max_length=64
    )
    tax_kinds: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(max_length=64)

    @field_validator("subject_ids", "tax_kinds")
    @classmethod
    def distinct(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("选择范围重复")
        return sorted(values)


class TaxAction(RequestModel):
    op: Literal["tax.select", "tax.confirm_partial"]
    field: Literal["上年纳税额"]
    selection: TaxSelection
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


BankId = Annotated[str, Field(pattern=r"^[a-f0-9-]{36}$")]
ReviewReason = Annotated[str, Field(min_length=1, max_length=180)]


class BankScope(RequestModel):
    op: Literal["bank_flow.select_accounts"]
    account_ids: list[BankId] = Field(max_length=128)
    personal: dict[BankId, ReviewReason] = Field(default_factory=dict, max_length=128)
    own_ids: list[BankId] = Field(default_factory=list, max_length=128)
    flow_basis: Literal["receipts", "inflow", "both"] | None = None


class BankClassify(RequestModel):
    op: Literal["bank_flow.classify"]
    transaction_ids: list[BankId] = Field(min_length=1, max_length=500)
    mode: Literal["include", "exclude", "reset"]
    category: (
        Literal[
            "经营回款", "经营支出", "贷款入账", "融资还款", "关联往来", "个人消费", "非经营收支"
        ]
        | None
    ) = None
    reason: ReviewReason


class BankLink(RequestModel):
    op: Literal["bank_flow.link"]
    kind: Literal["transfer", "refund", "reset"]
    source: BankId
    target: BankId
    reason: ReviewReason


class BankQuery(RequestModel):
    revision: Revision
    kind: Literal["transactions"]
    page: int = Field(default=1, ge=1, le=10000000)
    size: int = Field(default=25, ge=1, le=100)
    account_id: BankId | None = None
    state: Literal["pending", "included", "excluded", "linked", "blocked", "outside"] | None = None
    search: str = Field(default="", max_length=100)
    start: date | None = None
    end: date | None = None
    minimum: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    maximum: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    direction: Literal["income", "expense"] | None = None

    @model_validator(mode="after")
    def ordered(self):
        if (self.start and self.end and self.start > self.end) or (
            self.minimum is not None and self.maximum is not None and self.minimum > self.maximum
        ):
            raise ValueError("请核对起止日期及金额范围")
        return self


BusinessId = Annotated[str, Field(pattern=r"^[a-f0-9-]{36}$")]


class Allocation(RequestModel):
    contract_id: BusinessId
    amount_yuan: Annotated[str, Field(pattern=r"^(?:0|[1-9][0-9]{0,18})(?:\.[0-9]{1,2})?$")]


class BusinessAllocate(RequestModel):
    op: Literal["business.allocate"]
    source_kind: Literal["transaction", "invoice"]
    source_id: BusinessId
    source_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    allocations: list[Allocation] = Field(max_length=200)
    reason: ReviewReason
    evidence_ids: list[BusinessId] = Field(default_factory=list, max_length=200)


class BusinessRank(RequestModel):
    op: Literal["business.rank"]
    basis: Literal["invoice", "contract", "transaction"]
    year: str = Field(pattern=r"^(?:[0-9]{4})?$")


class BusinessQuery(RequestModel):
    kind: Literal["contracts", "invoices", "allocations", "invalid"]
    revision: Revision
    page: int = Field(default=1, ge=1, le=10000000)
    size: int = Field(default=25, ge=1, le=100)
    search: str = Field(default="", max_length=100)
    contract_id: BusinessId | None = None
    source_id: BusinessId | None = None
    unassigned: bool = False


CreditId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
CreditText = Annotated[str, Field(max_length=500, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")]


class DiligenceQuery(RequestModel):
    kind: Literal[
        "basic_shareholders",
        "basic_identities",
        "basic_judicial",
        "basic_evidence",
        "validation_items",
        "validation_evidence",
    ]
    revision: Revision
    id: CreditId | None = None
    category: Literal["", "A", "B", "C", "D", "E", "F"] = ""
    period: str = Field(default="", max_length=50)
    status: Literal["", "一致", "存在差异", "待核实", "资料不足", "不可比"] = ""
    review: Literal["", "未复核", "已核实", "待补件", "不适用", "已失效"] = ""
    page: int = Field(default=1, ge=1, le=10000000)
    size: int = Field(default=25, ge=1, le=100)


class DiligenceReview(RequestModel):
    op: Literal[
        "basic.confirm_field",
        "basic.correct_field",
        "basic.bind_role",
        "basic.review_judicial",
        "basic.reset",
        "validation.confirm",
        "validation.request_material",
        "validation.not_applicable",
        "validation.reopen",
    ]
    id: CreditId
    version: CreditId
    evidence_id: BusinessId | None = None
    value: CreditText = ""
    reason: CreditText = ""
    aligned: bool = False


class CreditQuery(RequestModel):
    kind: Literal[
        "credit_reports",
        "credit_accounts",
        "credit_months",
        "credit_grid",
        "credit_guarantees",
        "credit_inquiries",
        "credit_checks",
        "credit_risks",
        "credit_evidence",
    ]
    subject_id: CreditId
    report_id: CreditId | None = None
    account_id: CreditId | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=1000)
    severity: Literal["high", "medium", "info"] | None = None
    state: Literal["pending", "confirmed", "info"] | None = None
    period: str = Field(default="", max_length=10)
    revision: Revision
    page: int = Field(default=1, ge=1, le=1000000)
    size: int = Field(default=25, ge=1, le=100)


class CreditRiskItem(RequestModel):
    id: CreditId
    basis_version: CreditId


class CreditAction(RequestModel):
    kind: Literal[
        "credit_bind_subject",
        "credit_authorize",
        "credit_revoke",
        "credit_select_report",
        "credit_accept_stale",
        "credit_correct_fact",
        "credit_split_payment",
        "credit_review_risks",
        "credit_confirm_section",
        "credit_revoke_section",
        "credit_policy",
    ]
    subject_id: CreditId
    report_id: CreditId | None = None
    target: CreditId | None = None
    roles: list[Literal["申请企业", "实际控制人", "法定代表人", "自然人股东", "自然人保证人"]] = (
        Field(default_factory=list, max_length=4)
    )
    document: CreditId | None = None
    reference: CreditText = ""
    agency: CreditText = ""
    purpose: CreditText = ""
    scope: CreditText = ""
    since: date | None = None
    until: date | None = None
    external: bool = False
    basis_version: CreditId | None = None
    items: list[CreditRiskItem] = Field(default_factory=list, max_length=100)
    opinion: CreditText = ""
    evidence_id: CreditId | None = None
    field: CreditText = ""
    value: CreditText = ""
    principal: CreditText = ""
    interest: CreditText = ""
    fee: CreditText = "0"
    text: str = Field(default="", max_length=3000, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")
    enterprise_days: int = Field(default=0, ge=0, le=3650)
    personal_days: int = Field(default=0, ge=0, le=3650)
    window: int = Field(default=90, ge=1, le=3650)
    concentration: int = Field(default=0, ge=0, le=100)
    tolerance_cents: int = Field(default=0, ge=0, le=1000000000)
    institutions: int = Field(default=0, ge=0, le=10000)
    queries: int = Field(default=0, ge=0, le=10000)


class DraftUpdate(RequestModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    revision: Revision
    # null releases an override, whereas an empty string explicitly clears a slot.
    changes: dict[str, Annotated[str, Field(max_length=5000)] | None] = Field(
        default_factory=dict, max_length=400
    )
    report_scope: str | None = Field(default=None, min_length=1, max_length=80)
    review_actions: list[
        TaxAction
        | BankScope
        | BankClassify
        | BankLink
        | BusinessAllocate
        | DiligenceReview
        | BusinessRank
        | CreditAction
    ] = Field(default_factory=list, max_length=1)
    finance_edits: list[FinanceEdit] = Field(default_factory=list, max_length=400)

    @model_validator(mode="after")
    def require_edit(self):
        if self.review_actions:
            if self.changes or self.report_scope or self.finance_edits:
                raise ValueError("请单独提交专业复核")
            return self
        if not (self.changes or self.report_scope or self.finance_edits):
            raise ValueError("至少提交一项修改")
        return self


class ReportRequest(RequestModel):
    revision: Revision
    client_request_id: UUID
