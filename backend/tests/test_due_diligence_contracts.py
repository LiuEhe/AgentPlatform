from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0.01", "template1"),
        ("50", "template1"),
        ("50.01", "template2"),
        ("200", "template2"),
        ("200.01", "template3"),
        ("1000", "template3"),
    ],
)
def test_credit_template_boundaries(amount, expected):
    from app.schemas import due_diligence

    assert due_diligence.template_for(Decimal(amount)) == expected


@pytest.mark.parametrize("amount", ["0", "-1", "1000.01", "0.001", "NaN", "Inf"])
def test_credit_template_rejects_invalid_amounts(amount):
    from app.schemas import due_diligence

    with pytest.raises(ValueError):
        due_diligence.template_for(Decimal(amount))


def test_v7_schema_declares_material_classification_and_template_codes():
    sql = (Path(__file__).parents[1] / "database/schema_v7.sql").read_text(encoding="utf-8")
    assert "type_manual boolean NOT NULL DEFAULT false" in sql
    assert "template_code IN ('template1', 'template2', 'template3')" in sql


def test_intake_accepts_only_the_current_loan_type():
    from pydantic import ValidationError

    from app.schemas.due_diligence import CaseCreate

    payload = {"company_name": "合成公司", "amount_wan": "100", "client_request_id": uuid4()}
    assert CaseCreate(**payload, loan_type="流动资金贷款").loan_type == "流动资金贷款"
    with pytest.raises(ValidationError):
        CaseCreate(**payload, loan_type="普惠小微流动资金贷款")
