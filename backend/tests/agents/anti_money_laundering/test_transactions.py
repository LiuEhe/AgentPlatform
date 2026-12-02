import json
from datetime import date

import pytest
from openpyxl.utils import get_column_letter

from app.agents.anti_money_laundering.nodes.transactions import infer_ledger_scope, reconcile_ledger
from app.agents.anti_money_laundering.schemas import AmlScope
from app.agents.anti_money_laundering.turn_inputs import parse_aml_command
from app.schemas.conversation_turn import MaterialReference, TurnMaterial

HEADERS = (
    "账户余额", "交易日期", "账号", "交易时间", "资金收付标识", "币种",
    "原币种交易金额", "折人民币交易金额", "业务流水号", "交易摘要", "冲账标识",
    "交易对方户名", "业务名称",
)
OPTIONAL = ("账户名称", "卡号")
SCOPE = {
    "account": "000100", "start": "2026-03-01", "end": "2026-03-31", "timezone": "Asia/Shanghai",
}
ROWS = (
    (900, 20260303, "000100", "09:00:00", "付", "CNY", 100, 100,
     "R1", "消费", "否", "店铺", "消费"),
    (1000, "2026-03-03", "000100", "09:10:00", "收", "CNY", 100, 100, "R2",
     "关联冲正（参考号 R1）", "是", "店铺", "冲正"),
)


def ledger_material(rows=ROWS, *, opening=True, missing_cache=False):
    cells = ["## 工作表 交易流水"]
    if opening:
        cells.append('- A2 "期初余额 1,000.00 元"')
    for row, values in enumerate(((*HEADERS, *OPTIONAL), *rows), 3):
        for col, value in enumerate(values, 1):
            address = f"{get_column_letter(col)}{row}"
            if address == "H4" and missing_cache:
                cells.append("- H4 公式 =G4，缓存 缺少缓存，待核验")
            else:
                cells.append(f"- {address} {json.dumps(value, ensure_ascii=False)}")
    return TurnMaterial(ref=MaterialReference(kind="document", id="ledger"),
                        title="流水.xlsx", content="\n".join(cells))


def test_reconcile_reordered_columns():
    result = reconcile_ledger(ledger_material(), AmlScope(**SCOPE))
    assert not result.issues
    balances = (
        result.opening_cents, result.received_cents, result.paid_cents, result.closing_cents,
    )
    assert balances == (100000, 10000, 10000, 100000)
    assert result.rows[0].day == date(2026, 3, 3)
    assert result.rows[1].source.row == 5


def test_named_review_command_preserves_customer_without_manual_scope():
    command = parse_aml_command("发起反洗钱审核\n材料类别：合成\n客户名称：顾临溪")
    assert command.action == "start"
    assert command.fields["客户名称"] == "顾临溪"


def test_named_scope_rejects_different_owner_and_multiple_accounts():
    first = (*ROWS[0], "顾临溪（模拟）", "000010")
    second = (*ROWS[1], "顾临溪（模拟）", "000020")
    assert infer_ledger_scope(ledger_material((first, second)), "顾临溪").account == "000100"
    with pytest.raises(ValueError, match="户名"):
        infer_ledger_scope(ledger_material((first, second)), "另一个客户")
    second = (*second[:2], "000200", *second[3:])
    with pytest.raises(ValueError, match="多个主账户"):
        infer_ledger_scope(ledger_material((first, second)), "顾临溪")


def test_counterparty_totals_reconcile_and_keep_source_rows():
    result = reconcile_ledger(ledger_material(), AmlScope(**SCOPE))
    source, = result.fund_sources
    destination, = result.fund_destinations
    assert (source.label, source.cents, source.count) == ("店铺", 10000, 1)
    assert source.evidence_ids == (result.rows[1].source.id,)
    assert destination.evidence_ids == (result.rows[0].source.id,)


@pytest.mark.parametrize(("index", "bad"), [(2, 100), (2, "000200"), (4, "未知")])
def test_reject_invalid_direction_or_unreliable_account(index, bad):
    row = list(ROWS[0])
    row[index] = bad
    result = reconcile_ledger(ledger_material((row, *ROWS[1:])), AmlScope(**SCOPE))
    assert result.issues
    assert result.issues[0].source.row == 4


@pytest.mark.parametrize("options", [{"opening": False}, {"missing_cache": True}])
def test_reject_missing_formula_cache_or_opening_balance(options):
    assert reconcile_ledger(ledger_material(**options), AmlScope(**SCOPE)).issues


def test_distinguish_refund_and_reversal():
    refund = (1050, 20260304, "000100", "12:00:00", "收", "CNY", 50, 50, "R3",
              "普通退款", "否", "另一商户", "商户原路退款")
    result = reconcile_ledger(ledger_material((*ROWS, refund)), AmlScope(**SCOPE))
    assert [item.kind for item in result.rows] == ["ordinary", "reversal", "refund"]
    assert result.rows[1].matched_row == 4
    assert result.reversal_net_cents == 0


def test_same_day_concentration_can_occur_before_later_deposits():
    rows = (
        (1100, 20260304, "000100", "09:00:00", "收", "CNY", 100, 100,
         "A1", "", "否", "甲", "转账"),
        (1200, 20260304, "000100", "10:00:00", "收", "CNY", 100, 100,
         "B1", "", "否", "乙", "转账"),
        (1050, 20260304, "000100", "11:00:00", "付", "CNY", 150, 150,
         "C1", "", "否", "丙", "转账"),
        (1150, 20260304, "000100", "12:00:00", "收", "CNY", 100, 100,
         "D1", "", "否", "丁", "转账"),
    )
    outcome = reconcile_ledger(ledger_material(rows), AmlScope(**SCOPE))
    assert not outcome.issues and len(outcome.findings) == 1
    assert len(outcome.findings[0].evidence_ids) == 3
    pay_back = (*rows[2][:11], "甲", "转账")
    assert not reconcile_ledger(
        ledger_material((*rows[:2], pay_back, rows[3])), AmlScope(**SCOPE),
    ).findings


def test_refunds_cannot_consume_the_same_payment_twice():
    refund1 = (980, 20260303, "000100", "10:00:00", "收", "CNY", 80, 80,
               "R3", "参考号 R1", "否", "店铺", "商户退款")
    refund2 = (1060, 20260303, "000100", "11:00:00", "收", "CNY", 80, 80,
               "R4", "参考号 R1", "否", "店铺", "商户退款")
    result = reconcile_ledger(ledger_material((ROWS[0], refund1, refund2)), AmlScope(**SCOPE))
    assert [item.matched_row for item in result.rows] == [None, 4, None]
    assert len(result.findings) == 1


def test_row_limit_is_enforced_after_preview_decoding():
    result = reconcile_ledger(ledger_material((ROWS[0],) * 501), AmlScope(**SCOPE))
    assert "1 至 500 条" in result.issues[0].message
    assert not result.rows


def test_duplicate_serial_is_blocked_but_different_cards_on_one_account_are_valid():
    first = (*ROWS[0], "同一客户", "000010")
    second = (*ROWS[1], "同一客户", "000020")
    assert not reconcile_ledger(ledger_material((first, second)), AmlScope(**SCOPE)).issues
    duplicate = (*second[:8], first[8], *second[9:])
    result = reconcile_ledger(ledger_material((first, duplicate)), AmlScope(**SCOPE))
    assert any("业务流水号重复" in issue.message for issue in result.issues)
