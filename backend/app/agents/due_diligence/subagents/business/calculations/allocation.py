import re
from collections import defaultdict
from decimal import Decimal

from ....credit import normalize_name as norm
from ..schemas import fmt, identity, signature


def sources(invoices, flow, memos):
    for r in invoices:
        if r.get("excluded"):
            continue
        yield dict(
            r,
            source_kind="invoice",
            available=r["gross"] or r["amount"],
            basis="含税" if r["gross"] else "不含税",
            personal=False,
        )
    personal = {a["id"] for a in flow["summary"]["accounts"] if a["role"] == "personal"}
    for r in flow["transactions"]:
        if not r["included"]:
            continue
        amount = Decimal(r["effective"])
        ref = {k: r[k] for k in ("material_id", "file_name", "locator", "id")}
        yield dict(
            ref,
            refs=[ref],
            source_kind="transaction",
            direction="销售" if amount > 0 else "采购",
            available=fmt(abs(amount)),
            basis="含税",
            personal=r["account_id"] in personal,
            linked_ids=r["linked_ids"],
            quality=r["quality"],
            number=r["number"],
            date=r["date"],
            other=r["other"],
            memo=r["memo"],
            raw_memo=memos.get(r["id"], r["memo"]),
        )


def eligible(c, s):
    if c["issue"] or c["direction"] != s["direction"]:
        return False
    if s["source_kind"] == "invoice":
        if norm(c["other"]) != norm(s["other"]):
            return False
        if c["basis"] != "待核实" and s["basis"] != c["basis"]:
            return False
        for field in ("seller_id", "buyer_id"):
            if c.get(field) and s.get(field) and norm(c[field]) != norm(s[field]):
                return False
    return True


def automatic(s, candidates, memo):
    if (
        s["personal"]
        or s["quality"] in {"ocr", "vision", "partial"}
        or re.search("预付|预收|代收|代付|关联方|垫付", memo)
    ):
        return [], "个人、代付、预收付或图像来源须人工确认"
    identified = []
    for c in candidates:
        number = norm(c["number"])
        pattern = r"(?<![a-z0-9_-])" + re.escape(number) + r"(?![a-z0-9_-])"
        if s.get("contract"):
            matched = norm(s["contract"]) == number
        else:
            # A date, amount or reference suffix alone cannot identify a contract.
            matched = bool(re.search(pattern, memo.casefold())) and (
                "合同" in memo
                or (len(number) > 2 and re.search("[a-z]", number) and re.search("[0-9]", number))
            )
        if matched:
            identified.append(c)
    if not identified:
        return [], "缺少唯一可核实的合同编号"
    if any(
        c["basis"] != s["basis"] or c["quality"] in {"ocr", "vision", "partial"} or c.get("change")
        for c in identified
    ):
        return [], "计价口径、合同变更或原件待核对"
    if (
        s["source_kind"] == "transaction"
        and len(identified) == 1
        and re.search(r"[,，、;；]", memo)
    ):
        refs = re.findall(r"(?:合同(?:编号|号)?\s*[:：]?\s*)?([A-Za-z]+[-_]?\d+)", memo)
        if len(set(refs)) > 1:
            return [], "摘要涉及多个编号，需核对其余合同"
    if len(identified) == 1:
        if not s.get("contract") and re.search(r"[:：]\s*\d+(?:\.\d+)?元", memo):
            parts = re.findall(r"[:：]\s*(\d+(?:\.\d+)?)元", memo)
            if len(parts) != 1 or Decimal(parts[0]) != Decimal(s["available"]):
                return [], "摘要分项与可分配余额不一致"
        return [(identified[0], s["available"])], "合同编号、交易双方、方向和口径一致"
    parts = []
    for c in identified:
        matches = re.findall(
            r"(?<![a-zA-Z0-9_-])"
            + re.escape(c["number"])
            + r"\s*[:：]\s*(\d+(?:\.\d{1,2})?)元(?=$|[、，,;；\s])",
            memo,
        )
        if len(matches) != 1 or Decimal(matches[0]) <= 0:
            return [], "同笔涉及多份合同，需确认拆分"
        parts.append((c, fmt(Decimal(matches[0]))))
    if sum(Decimal(v) for _, v in parts) != Decimal(s["available"]):
        return [], "拆分金额与来源不符"
    return parts, "摘要逐项列明合同号及金额，合计与来源一致"


def allocate(contracts, items, decisions):
    by_id = {c["id"]: c for c in contracts}
    by_party = defaultdict(list)
    for c in contracts:
        by_party[c["direction"], norm(c["other"])].append(c)
    manual = decisions.get("allocations", {})
    stale = []
    active = set()
    for s in items:
        sid = s["id"]
        active.add(sid)
        memo = s.pop("raw_memo", s.get("memo", ""))
        candidates = [c for c in by_party[s["direction"], norm(s["other"])] if eligible(c, s)]
        s["candidates"] = [c["id"] for c in candidates]
        s["version"] = signature(
            sid,
            s["source_kind"],
            s["available"],
            s["basis"],
            s["linked_ids"],
            s["personal"],
            s["direction"],
        )
        edit = manual.get(sid)
        s["method"] = "人工" if edit else "自动"
        if edit:
            pairs = [(by_id.get(a["contract_id"]), a["amount_yuan"]) for a in edit["allocations"]]
            if (
                edit.get("invalid")
                or edit["source_version"] != s["version"]
                or any(not c or not eligible(c, s) for c, _ in pairs)
            ):
                stale.append(edit)
                pairs, reason = [], "原分配依据已变化，需重新确认"
                s["method"] = "失效"
            else:
                reason = edit["reason"]
        else:
            pairs, reason = automatic(s, candidates, memo)
        s.update(reason=reason, allocations=[], remaining=s["available"])
        for c, value in pairs:
            part = dict(
                id=identity(sid, c["id"]),
                contract_id=c["id"],
                number=c["number"],
                amount_yuan=value,
            )
            s["allocations"].append(part)
            s["remaining"] = fmt(Decimal(s["remaining"]) - Decimal(value))
            key = "invoiced" if s["source_kind"] == "invoice" else "paid"
            c[key] = fmt(Decimal(c[key]) + Decimal(value))
            c["links"].append(
                dict(
                    part,
                    source_id=sid,
                    source_kind=s["source_kind"],
                    basis=s["basis"],
                    reason=reason,
                    method=s["method"],
                )
            )
    stale.extend(edit for sid, edit in manual.items() if sid not in active and edit["allocations"])
    return stale
