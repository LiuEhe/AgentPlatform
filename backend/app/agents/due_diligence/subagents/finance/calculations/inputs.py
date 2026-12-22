import re
from collections import defaultdict
from decimal import Decimal

from ..schemas import MONEY, STATEMENTS

PERIOD_SUFFIXES = ("（本期）", "（上期）", "（上两期）")
TITLES = {
    "营业成本": "减：营业成本",
    "短期借款": "短期贷款",
    "其他流动负债": "其他短期债务",
    "营业外收入": "加：营业外收入",
    "营业外支出": "减：营业外支出",
    "所得税费用": "减：所得税",
}
SCOPED_TEXT = {
    "主要财务科目",
    "财务经营状况整体评价",
    "分析主营业务收入与上年变化及原因",
    "第一还款来源评价",
    "风险分析",
    "经营情况总体分析及评价（应有明确的结论）",
    "对销售收入真实性的调查和判断",
    "需求合理性分析",
    "资产负债率",
    "流动比率",
    "速动比率",
}


def scoped_slot(key):
    return key in SCOPED_TEXT or key.endswith(PERIOD_SUFFIXES)


def slot(label, suffix):
    return TITLES.get(label, label) + suffix


def yuan(value):
    m = re.fullmatch(MONEY, value)
    return Decimal(m[1]) * (10000 if m[2] == "万元" else 1)


def choose(rows):
    if not rows:
        return "", [], "缺少"

    def rank(e):
        return (e["audited"], e["type_id"] != "M15", e["restated"])

    priority = max(map(rank, rows))
    top = [e for e in rows if rank(e) == priority]
    if len({yuan(e["value"]) for e in top}) > 1:
        return "", [e["id"] for e in top], "冲突"
    value = top[0]["value"]
    return (
        value,
        [e["id"] for e in rows if yuan(e["value"]) == yuan(value)],
        "审计" if priority[0] else "原件",
    )


def period_order(label):
    year, *parts = map(int, re.findall(r"\d+", label))
    end = parts[0] if parts else 12
    if "季度" in label:
        end *= 3
    return (year, end, parts[1] if len(parts) > 1 else 31, not parts, "累计" in label, label)


def collect(scope, rows, decisions):
    groups = defaultdict(list)
    for item in rows:
        if item["field_key"]:
            groups[item["period"], item["field_key"]].append(item)
    periods = sorted({p for p, _ in groups}, key=period_order, reverse=True)
    cells = []
    data = defaultdict(dict)
    for p in periods:
        manual = decisions.get(scope, {}).get(p, {})
        for statement, labels in STATEMENTS.items():
            for key in sorted(labels):
                candidates = groups[p, key]
                auto, ids, origin = choose(candidates)
                value = auto
                if key in manual:
                    value = manual[key] + "万元" if manual[key] else ""
                    origin = "人工" if value else "已清空"
                    ids = [f"manual:{scope}/{p}/{key}"]
                sources = [r["id"] for r in candidates]
                cells.append(
                    dict(
                        period=p,
                        statement=statement,
                        label=key,
                        automatic=auto,
                        value=value,
                        origin=origin,
                        evidence_ids=sources,
                        selected_ids=ids,
                    )
                )
                if value:
                    data[p][key] = dict(
                        label=key, period=p, value=str(yuan(value)), unit="元", evidence_ids=ids
                    )
                elif candidates or key in manual:
                    data[p][key] = None
    return periods, cells, data


def manual_data(edits):
    result = defaultdict(dict)
    for n, suffix in enumerate(PERIOD_SUFFIXES):
        p = ("本期", "上期", "上两期")[n]
        for labels in STATEMENTS.values():
            for name in labels:
                key = slot(name, suffix)
                raw = edits.get(key, "").strip().removesuffix("万元")
                if raw:
                    result[p][name] = dict(
                        label=name,
                        period=p,
                        unit="元",
                        value=str(Decimal(raw) * 10000),
                        evidence_ids=["manual:" + key],
                    )
    return result


def project(finance, fields, edits):
    """Only project the selected scope to relative template slots."""
    selected = finance["scopes"].get(finance["report_scope"])
    if not selected:
        return
    periods = selected["periods"][:3]
    for cell in selected["cells"]:
        if cell["period"] not in periods:
            continue
        suffix = PERIOD_SUFFIXES[periods.index(cell["period"])]
        key = cell["label"]
        if cell["origin"] in {"人工", "已清空"}:
            edits[slot(key, suffix)] = cell["value"].removesuffix("万元")
        if cell["automatic"] or cell["origin"] == "冲突":
            fields[key + suffix] = dict(
                value=cell["automatic"],
                source="evidence" if cell["automatic"] else "conflict",
                alternatives=cell.get("alternatives", []),
                evidence_ids=cell["evidence_ids"],
            )
