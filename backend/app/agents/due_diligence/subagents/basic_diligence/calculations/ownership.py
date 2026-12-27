import re
from datetime import date
from decimal import Decimal

from ..schemas import SHARE_FIELDS


def amount(value):
    match = re.fullmatch(
        r"([0-9]+(?:\.[0-9]+)?)(万)?元(?:整)?", value.replace(",", "").replace("人民币", "").strip()
    )
    return Decimal(match[1]) * (10000 if match[2] else 1) if match else None


def end_date(value):
    if "长期" in value:
        return None
    days = re.findall(r"(\d{4})[-年./](\d{1,2})[-月./](\d{1,2})", value)
    if days:
        try:
            return date(*map(int, days[-1]))
        except ValueError:
            return None
    return None


def ownership(rows, warnings):
    grouped = {}
    current = {}
    for r in rows:
        label = r["source_field"]
        if r["type_id"] != "M04" or label not in SHARE_FIELDS:
            continue
        mid = r["material_id"]
        if label == "股东名称":
            current[mid] = grouped.setdefault(
                (mid, r["value"]), {"file": r["file_name"], "ids": []}
            )
        if mid not in current:
            warnings.append("未能定位出资对应的股东，请核实章程。")
            continue
        row = current[mid]
        row["ids"].append(r["id"])
        if label in row and row[label] != r["value"]:
            row[label] = "待核实"
            warnings.append("同一股东出资记录有冲突。")
        else:
            row[label] = r["value"]
    totals = []
    for mid in dict.fromkeys(k[0] for k in grouped):
        members = [v for (m, _), v in grouped.items() if mid == m]
        ratios = []
        shares = []
        for row in members:
            ratio = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[%％]", row.get("出资比例", ""))
            if ratio:
                ratios.append(Decimal(ratio[1]))
            due = end_date(row.get("出资期限", ""))
            paid = amount(row.get("实缴出资额", ""))
            share = amount(row.get("认缴出资额", ""))
            if share is not None:
                shares.append(share)
            if due and due <= date.today() and (paid is None or share is None or paid < share):
                warnings.append(row["股东名称"] + " 出资期限已到，请核实实缴依据。")
        total = sum(ratios) if len(ratios) == len(members) else None
        capital = sum(shares) if len(shares) == len(members) else None
        registered = {
            amount(r["value"])
            for r in rows
            if r["material_id"] == mid and r["source_field"] == "注册资本"
        }
        if total != 100:
            warnings.append(members[0]["file"] + " 股权比例缺失或合计不为 100%，请核实。")
        if capital is None or registered != {capital}:
            warnings.append(members[0]["file"] + " 请核实认缴合计与同版注册资本。")
        totals.append(
            dict(
                file=members[0]["file"],
                material_id=mid,
                ratio=str(total) if total is not None else None,
                capital=str(capital) if capital is not None else None,
            )
        )
    return list(grouped.values()), totals
