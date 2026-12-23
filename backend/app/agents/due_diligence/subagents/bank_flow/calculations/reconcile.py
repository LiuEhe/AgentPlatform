"""Keep book movements independent from reviewed business amounts."""

import re
from collections import defaultdict
from decimal import Decimal

from ....credit import normalize_name
from ..schemas import IN, OUT, REFUND, TRANSFER, classify, clean_text, masked, stable


def bucket(bank):
    if re.search("工商银行|工行", bank):
        return "工行公账"
    if re.search("农业银行|农行", bank):
        return "农行公账"
    return "其他" if bank else ""


def accounts_for(evidence, company, decision):
    accounts = {}
    rows = []
    authorized = decision.get("personal", {})
    by_number = defaultdict(set)
    for e in evidence:
        detail = e["detail"]
        owner = e["subject"]
        number = normalize_name(detail["account"])
        bank = detail.get("bank", "")
        ambiguous = bool(re.search(r"[*•…]|尾号|x{3,}|^\d{4}$", number))
        aid = stable(
            normalize_name(owner),
            normalize_name(bank),
            number,
            "CNY",
            e["material_id"] if ambiguous else "",
        )
        kind = detail.get("kind", "")
        if ambiguous:
            role = "unverified"
        elif normalize_name(owner) == company and "个人" not in kind:
            role = "corporate"
        elif re.search("公司|企业|中心|银行|合作社|事务所|商行|厂$", owner) or re.search(
            "对公|企业|单位", kind
        ):
            role = "unverified"
        else:
            role = "personal"
        account = accounts.setdefault(
            aid,
            dict(
                id=aid,
                owner=owner,
                bank=bank,
                masked=masked(number),
                role=role,
                relationship=authorized.get(aid, ""),
                own=aid in decision.get("own_ids", []),
                currency="CNY",
                sources=[],
                warnings=[],
                selected=False,
            ),
        )
        if account["role"] != role:
            account["role"] = "unverified"
        if e["file_name"] not in account["sources"]:
            account["sources"].append(e["file_name"])
        by_number[number].add(aid)
        suggested = classify(detail)
        row = dict(
            detail,
            id=e["id"],
            account_id=aid,
            account=number,
            file_name=e["file_name"],
            locator=e["locator"],
            material_id=e["material_id"],
            quality=e.get("quality", ""),
            category=suggested,
            suggested=suggested,
            review_state="pending",
            included=False,
            linked_ids=[],
            manual=False,
            reason="",
            other_account=normalize_name(detail.get("other_account", "")),
        )
        if e.get("incomplete"):
            row["excluded"] = "明细存在未读取行"
        rows.append(row)
    for ids in by_number.values():
        if len(ids) > 1:
            for aid in ids:
                accounts[aid]["role"] = "unverified"
                accounts[aid]["warnings"].append("同账号对应多组账户信息，请核实原件")
    for aid, a in accounts.items():
        if a["role"] == "unverified":
            a["warnings"].append("账号不完整或主体无法核实，未参与经营汇总")
        eligible = a["role"] == "corporate" or (a["role"] == "personal" and bool(a["relationship"]))
        a["selected"] = bool(
            eligible
            and (
                aid in decision["account_ids"]
                if "account_ids" in decision
                else a["role"] == "corporate"
            )
        )
    return accounts, rows


def deduplicate(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get("excluded"):
            continue
        key = row["number"] or (
            row["date"],
            row.get("clock", ""),
            Decimal(row["amount"]),
            row["balance"],
            row["other"],
            row["other_account"],
            row["memo"],
        )
        groups[row["account_id"], key].append(row)
    for group in groups.values():
        if len(group) == 1:
            continue
        if not group[0]["number"]:
            for r in group:
                r["excluded"] = "缺少流水号，疑似重复，需核对原件"
            continue
        signatures = {
            (
                r["date"],
                r.get("clock"),
                Decimal(r["amount"]),
                Decimal(r["balance"]) if r["balance"] else None,
                r["other"],
                r["other_account"],
                r["memo"],
            )
            for r in group
        }
        if len(signatures) > 1:
            for r in group:
                r["excluded"] = "重复编号存在冲突"
        else:
            for r in group[1:]:
                r.update(excluded="重复流水", duplicate_of=group[0]["id"])


def pair(a, b, kind):
    for row, other in ((a, b), (b, a)):
        row["linked_ids"].append(other["id"])
        row.update(linked_id=other["id"], review_state="linked", included=False, link_kind=kind)
        if kind == "transfer":
            row["category"] = TRANSFER


def refund_follows(original, refund):
    if original["date"] != refund["date"]:
        return original["date"] < refund["date"]
    return (
        not original.get("clock") or not refund.get("clock") or original["clock"] <= refund["clock"]
    )


def apply_reviews(accounts, rows, decision):
    selected = {a["id"] for a in accounts.values() if a["selected"]}
    numbers = {r["account"] for r in rows}
    matches = defaultdict(list)
    available = {}
    for r in rows:
        if r.get("excluded"):
            r["review_state"] = "blocked"
            continue
        if r["account_id"] not in selected:
            r["review_state"] = "outside"
            continue
        available[r["id"]] = r
        if edit := decision.get("transactions", {}).get(r["id"]):
            r.update(
                manual=True,
                reason=edit["reason"],
                category=edit["category"],
                review_state=edit["state"],
            )
        if r["id"] in decision.get("unlinked", {}):
            r.update(unlinked=True)
        if r["other_account"] in numbers:
            r["possible_transfer"] = True
            matches[r["account"], r["other_account"], r["date"], Decimal(r["amount"])].append(r)
    for rid, link in decision.get("links", {}).items():
        a, b = available.get(rid), available.get(link["target"])
        if not a or not b:
            if a or b:
                (a or b).update(
                    review_state="pending",
                    reason="原关联已失效，请重新核对",
                    manual=True,
                    orphan=True,
                )
            continue
        if link["kind"] == "transfer":
            pair(a, b, "transfer")
            for r in (a, b):
                r.update(reason=link["reason"], manual=True)
    for (acc, other, day, value), group in matches.items():
        reverse = matches.get((other, acc, day, -value), [])
        if len(group) == len(reverse) == 1 and acc != other:
            a, b = group[0], reverse[0]
            if not (
                a["linked_ids"]
                or b["linked_ids"]
                or a["manual"]
                or b["manual"]
                or a.get("unlinked")
                or b.get("unlinked")
            ):
                pair(a, b, "transfer")
    originals = defaultdict(list)
    refunds = []
    for r in available.values():
        if r["linked_ids"] or r["review_state"] == "excluded" or r.get("orphan"):
            continue
        value = Decimal(r["amount"])
        auto = accounts[r["account_id"]]["role"] == "corporate" and r["quality"] not in {
            "ocr",
            "vision",
            "partial",
        }
        if r["other_account"] in numbers or r["category"] == TRANSFER:
            r.update(reason="疑似内部转账，需核对另一端", review_state="pending")
            continue
        if r["category"] == REFUND or r["id"] in decision.get("links", {}):
            refunds.append(r)
            continue
        if r["category"] in (IN, OUT):
            if r["review_state"] == "included" or (auto and not r["manual"]):
                r.update(included=True, review_state="included", effective=r["amount"])
                if r["other"]:
                    originals[r["account_id"], normalize_name(r["other"]), value].append(r)
        elif r["category"] != "待分类" and auto and not r["manual"]:
            r["review_state"] = "excluded"
    for r in sorted(refunds, key=lambda r: r["id"] not in decision.get("links", {})):
        link = decision.get("links", {}).get(r["id"])
        amount = Decimal(r["amount"])
        target = None
        if link:
            target = available.get(link["target"])
        elif (
            accounts[r["account_id"]]["role"] == "corporate"
            and not r["manual"]
            and not r.get("unlinked")
            and r["quality"] not in {"ocr", "vision", "partial"}
        ):
            group = originals.get((r["account_id"], normalize_name(r["other"]), -amount), [])
            valid = [
                o
                for o in group
                if refund_follows(o, r)
                and not o.get("unlinked")
                and not o["linked_ids"]
                and (
                    not r["other_account"]
                    or not o["other_account"]
                    or r["other_account"] == o["other_account"]
                )
            ]
            if len(valid) == 1:
                target = valid[0]
        if not target or not target["included"] or abs(amount) > abs(Decimal(target["effective"])):
            r.update(reason="退款冲正待匹配原交易", review_state="pending")
            continue
        net = Decimal(target["effective"]) + amount
        pair(target, r, "refund")
        target.update(
            effective=str(net), included=bool(net), review_state="included" if net else "linked"
        )
        r.update(
            category=REFUND,
            manual=bool(link),
            reason=link["reason"] if link else "唯一同额反向交易",
        )


def redact(rows):
    for row in rows:
        row["account"] = masked(row["account"])
        row["other_account"] = masked(row["other_account"]) if row["other_account"] else ""
        for key in ("other", "memo", "number", "reason"):
            row[key] = clean_text(row[key])
