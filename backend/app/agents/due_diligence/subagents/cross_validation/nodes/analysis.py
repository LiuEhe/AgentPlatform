from collections import Counter
from copy import deepcopy
from decimal import Decimal

from ...review_basis import invalidate_missing, review, signature
from ..calculations.rules import calculate
from ..schemas import CATEGORIES, RULES


def investigate(case, result, previous, flow, metrics):
    company = result["subject_key"]
    decisions = deepcopy(previous.get("validation_decisions", {}))
    saved = decisions.setdefault(company, {})
    rows = []
    seen = set()

    def add(
        code,
        sources,
        period="",
        *,
        target="",
        status="",
        reason="",
        basis=None,
        compare=False,
        parallel=False,
        alignable=False,
    ):
        seen.add(code)
        title, advice = RULES[code]
        key = signature([company, code, period, target])
        complete = sources and all(s["value"] is not None for s in sources)
        ids = list(dict.fromkeys(i for s in sources for i in s["evidence_ids"]))
        sources = [s.copy() for s in sources]
        versions = [s.pop("basis") for s in sources]
        item = dict(
            id=key,
            code=code,
            category=code[0],
            title=title,
            period=period,
            sources=sources,
            evidence_ids=ids,
            reason_hint=reason,
            advice=advice,
            alignable=bool(alignable and complete),
        )
        edit = review(item, saved, [1, basis, versions])
        aligned = edit and edit.get("aligned") and alignable
        item.update(difference=None, rate=None, formula="")
        if complete and (compare or aligned):
            left, right = [Decimal(s["value"]) for s in sources]
            diff = left - right
            status = "存在差异" if diff else "一致"
            item.update(
                difference=f"{diff:.2f}",
                rate=f"{diff * 100 / right:.2f}" if right > 0 else None,
                formula="左值 − 右值，差异率以正的右值为基准",
            )
            if aligned:
                item["reason_hint"] = "调查人已核实可比范围"
        item["status"] = status or (
            "资料不足" if not complete else "不可比" if parallel or alignable else "待核实"
        )
        rows.append(item)

    calculate(case, result, flow, metrics, add)
    for code in RULES.keys() - seen:
        add(code, [])
    rows.sort(key=lambda r: (r["code"], r["period"], r["id"]))
    invalidate_missing(saved, rows)
    version = signature([(r["version"], r["review"], r["status"], r["reason"]) for r in rows])
    counts = Counter(r["status"] for r in rows)
    summary = dict(
        status="待复核" if any(r["review"] not in ("已核实", "不适用") for r in rows) else "已复核",
        overview=dict(
            rule_count=len(RULES),
            total=len(rows),
            counts=dict(counts),
            periods=sorted({r["period"] for r in rows if r["period"]}, reverse=True),
        ),
        categories=CATEGORIES,
        review_summary=dict(Counter(r["review"] for r in rows)),
        version=version,
        missing=[r["title"] for r in rows if r["review"] == "待补件"],
        warnings=list(dict.fromkeys(r["title"] for r in rows if r["review"] == "已失效")),
        findings=[
            {
                k: r[k]
                for k in (
                    "code",
                    "period",
                    "title",
                    "reason",
                    "status",
                    "evidence_ids",
                    "difference",
                    "rate",
                )
            }
            for r in rows
            if r["review"] == "已核实"
        ],
    )
    return dict(validation_items=rows, validation_decisions=decisions, summary=summary)
