from pathlib import Path
from uuid import uuid4

import pytest

from app.schemas.due_diligence import CaseDetails


@pytest.mark.parametrize("amount", ["0.01", "50", "50.01", "200", "200.01", "1000"])
def test_credit_amount(amount):
    details = CaseDetails(
        company_name="示例公司",
        customer_manager="李经理",
        loan_type="流动资金贷款",
        amount_wan=amount,
    )
    assert details.amount_wan == amount and "template_code" not in details.model_dump()


@pytest.mark.parametrize("amount", ["0", "-1", "1000.01", "0.001", "NaN", "Inf"])
def test_credit_template_rejects_invalid_amounts(amount):
    from app.schemas import due_diligence

    with pytest.raises(ValueError):
        due_diligence.CaseDetails(
            company_name="示例公司",
            customer_manager="李经理",
            loan_type="流动资金贷款",
            amount_wan=amount,
        )


def test_v8_schema_declares_material_classification_and_manager():
    sql = (Path(__file__).parents[1] / "database/schema_v8.sql").read_text(encoding="utf-8")
    assert "type_manual boolean NOT NULL DEFAULT false" in sql
    assert "customer_manager text NOT NULL" in sql and "template_code" not in sql


def test_intake_accepts_only_the_current_loan_type():
    from pydantic import ValidationError

    from app.schemas.due_diligence import CaseCreate

    payload = {
        "customer_manager": "李经理",
        "company_name": "合成公司",
        "amount_wan": "100",
        "client_request_id": uuid4(),
    }
    assert CaseCreate(**payload, loan_type="流动资金贷款").loan_type == "流动资金贷款"
    with pytest.raises(ValidationError):
        CaseCreate(**payload, loan_type="普惠小微流动资金贷款")
