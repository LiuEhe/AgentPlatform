"""All inputs are material evidence. No model or storage dependency."""

from decimal import ROUND_HALF_UP, Decimal, localcontext


def decimal_text(value):
    with localcontext() as ctx:
        ctx.prec = 48
        return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def metric(label, period, formula, unit, inputs, value=None, reason=""):
    return dict(
        label=label,
        period=period,
        formula=formula,
        unit=unit,
        value=decimal_text(value) if value is not None else None,
        reason=reason or ("缺少科目、期间不可比或分母为零" if value is None else ""),
        evidence_ids=list(dict.fromkeys(i for x in inputs for i in x["evidence_ids"])),
        inputs=[{k: x[k] for k in ("label", "period", "value", "unit")} for x in inputs],
    )
