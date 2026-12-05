from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0.01", "template2"),
        ("50", "template2"),
        ("50.01", "puhui"),
        ("200", "puhui"),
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


def test_credit_schema_initialization_and_upgrade_have_same_case_tables():
    database = Path(__file__).parents[1] / "database"
    start = (database / "schema_v6.sql").read_text(encoding="utf-8")
    upgrade = (database / "upgrade_v5_to_v6.sql").read_text(encoding="utf-8")
    assert start.split("CREATE TABLE due_diligence_cases", 1)[1].strip() in upgrade
    assert "'archived'" in upgrade and "agent_id = 'due_diligence'" in upgrade


def test_intake_accepts_only_the_current_loan_type():
    from pydantic import ValidationError

    from app.schemas.due_diligence import CaseCreate

    payload = {"company_name": "合成公司", "amount_wan": "100", "client_request_id": uuid4()}
    assert CaseCreate(**payload, loan_type="流动资金贷款").loan_type == "流动资金贷款"
    with pytest.raises(ValidationError):
        CaseCreate(**payload, loan_type="普惠小微流动资金贷款")
