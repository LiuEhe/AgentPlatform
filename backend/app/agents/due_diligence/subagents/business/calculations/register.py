"""Build the only invoice register used by both the ledger and contract verification."""

from collections import defaultdict
from decimal import Decimal

from ....credit import normalize_name as norm
from ..schemas import fmt, signature


def fact(e, company):
    row = dict(e.get("contract") or e["detail"])
    refs = [
        dict(material_id=e["material_id"], file_name=e["file_name"], locator=p, id=e["id"])
        for p in e.get("locations", [e["locator"]])
    ]
    seller, buyer = norm(row.get("seller", "")), norm(row.get("buyer", ""))
    direction = ""
    if seller and buyer and seller != buyer:
        if seller == company:
            direction = "销售"
        if buyer == company:
            direction = "采购"
    other = row.get("buyer" if direction == "销售" else "seller", "") if direction else ""
    issue = row.get("issue", "")
    if not direction:
        issue = "申请人买卖角色不明，请核对双方"
    if e.get("incomplete"):
        issue = "材料不完整或字段冲突"
    row.update(
        **refs[0],
        refs=refs,
        quality=e.get("quality", ""),
        direction=direction,
        other=other,
        other_id=row.get("buyer_id" if direction == "销售" else "seller_id", ""),
        issue=issue,
    )
    return row


def contracts(evidence, company):
    groups = defaultdict(list)
    for e in evidence:
        if not e.get("contract"):
            continue
        c = fact(e, company)
        c["number"] = c.get("contract", "")
        if not c["number"]:
            c["issue"] = "缺合同编号，无法分配"
        groups[norm(c["number"]) or c["id"], norm(c["other"]), c["direction"]].append(c)
    rows = []
    for group in groups.values():
        seen = {}
        for c in group:
            key = signature(
                {
                    k: v
                    for k, v in c.items()
                    if k not in {"refs", "file_name", "id", "material_id", "locator", "quality"}
                }
            )
            if key in seen:
                seen[key]["refs"].extend(c["refs"])
            else:
                seen[key] = c
        for c in seen.values():
            if len(seen) > 1:
                c["issue"] = "同号合同存在冲突或变更"
            c.update(invoiced="0.00", paid="0.00", links=[])
            rows.append(c)
    return rows


def invoices(evidence, company):
    groups = defaultdict(list)
    for e in evidence:
        if not e.get("detail"):
            continue
        r = fact(e, company)
        r.update(category="销项" if r["direction"] == "销售" else "进项", linked_ids=[])
        groups[norm(r["seller"]), norm(r["number"])].append(r)
    rows = []
    for group in groups.values():
        r = group[0]
        r["refs"] = [ref for part in group for ref in part["refs"]]
        for k in (
            "buyer",
            "buyer_id",
            "seller_id",
            "code",
            "date",
            "amount",
            "tax",
            "gross",
            "contract",
            "original",
            "issue",
        ):
            values = {norm(x[k]) for x in group if x.get(k)}
            if len(values) > 1:
                r["issue"] = "同号发票字段冲突"
            if not r.get(k) and values:
                r[k] = next(x[k] for x in group if x.get(k))
        r["lines"] = next((x["lines"] for x in group if x.get("lines")), [])
        r["product"] = "、".join(
            dict.fromkeys(name for x in group for name in x.get("product", "").split("、") if name)
        )
        r["other_id"] = r.get("buyer_id" if r["direction"] == "销售" else "seller_id", "")
        if not r["amount"] and not r["issue"]:
            r["issue"] = "仅有价税合计，缺少税额和不含税金额"
        if r["issue"]:
            r["excluded"] = r["issue"]
        r["linked_ids"] = [x["id"] for x in group[1:]]
        r["face_amount"] = r["amount"]
        r["face_gross"] = r["gross"]
        rows.append(r)
    originals = {
        (norm(r["seller"]), norm(r["number"])): r
        for r in rows
        if not r.get("excluded") and Decimal(r["amount"]) > 0
    }
    offsets = defaultdict(list)
    for r in rows:
        if r.get("excluded") or Decimal(r["amount"]) > 0:
            continue
        key = norm(r["seller"]), norm(r.get("original", ""))
        o = originals.get(key)
        if (
            not o
            or norm(r["buyer"]) != norm(o["buyer"])
            or r["date"] < o["date"]
            or Decimal(r["amount"]) == 0
        ):
            r["excluded"] = "红字原票、日期或金额待核实"
            continue
        offsets[key].append(r)
    for key, group in offsets.items():
        target = originals[key]
        fields = ("amount", "gross", "tax")
        net = {
            k: sum(Decimal(r[k]) for r in [target, *group])
            if all(r[k] for r in [target, *group])
            else None
            for k in fields
        }
        if any(v is not None and v < 0 for v in net.values()) or (
            not net["amount"] and net["gross"]
        ):
            for r in [target, *group]:
                r["excluded"] = "冲红金额与原票不符"
            continue
        for r in group:
            target["linked_ids"].extend([r["id"], *r["linked_ids"]])
            target["refs"].extend(r["refs"])
            r["excluded"] = "已冲减原票 " + target["number"]
        target.update({k: fmt(v) if v is not None else "" for k, v in net.items()})
        if not net["amount"]:
            target["excluded"] = "已全额冲红"
    return rows
