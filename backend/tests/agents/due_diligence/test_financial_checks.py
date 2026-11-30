from datetime import date
from decimal import Decimal

from app.agents.due_diligence.nodes.evidence import validate_findings
from app.agents.due_diligence.schemas import CandidateFact, Segment


def test_ledger_amount_and_posting_date_are_verified_together():
    source = Segment(
        id="ledger:1",
        material_id="ledger",
        location="工作表 GL Extract",
        text='- I1 "Amount (£)"\n- B20 "2026-06-10"\n- C20 "May-26"\n'
        '- E20 "Carrier & freight charges"\n- H20 "Accrual"\n- I20 285000',
    )
    fact = CandidateFact(
        metric="carrier_accrual",
        segment_id=source.id,
        locator="I20",
        period="2026-05",
        currency="GBP",
        unit=1,
        amount=Decimal("285000"),
        quote=source.text.split("\n", 1)[1],
        posted_on=date(2026, 6, 10),
    )
    (verified,) = validate_findings((fact,), {source.id: source})
    assert verified.amount == Decimal("285000")
    assert verified.fact.posted_on == date(2026, 6, 10)
    assert (
        validate_findings(
            (fact.model_copy(update={"posted_on": date(2026, 6, 11)}),), {source.id: source}
        )
        == ()
    )


def test_period_must_match_the_cited_column():
    for source, locator, quote in (
        (
            Segment(
                id="pdf",
                material_id="report",
                location="第 1 页",
                text="2025 2024\n人民币 千元\n营业收入 100 90\n",
            ),
            "1",
            "人民币 千元\n营业收入 100 90",
        ),
        (
            Segment(
                id="sheet",
                material_id="report",
                location="工作表 P&L",
                text='- A3 "人民币 千元"\n- B4 "2025"\n- C4 "2024"\n'
                '- A5 "营业收入"\n- B5 100\n- C5 90',
            ),
            "B5",
            '- A5 "营业收入"\n- B5 100\n- C5 90',
        ),
    ):
        fact = CandidateFact(
            metric="revenue",
            segment_id=source.id,
            locator=locator,
            period="2025",
            currency="CNY",
            unit=1000,
            amount=Decimal("100"),
            quote=quote,
        )
        assert validate_findings((fact,), {source.id: source})
        wrong = fact.model_copy(update={"period": "2024"})
        assert validate_findings((wrong,), {source.id: source}) == ()
