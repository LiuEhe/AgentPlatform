import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from ..schemas import day, fmt, key, mask, money


def total(vals):
    vals = list(vals)
    return sum(vals, Decimal()) if vals and None not in vals else None


def ratio(n, d):
    return fmt(100 * n / d) if n is not None and d and d > 0 else None


def scan(report, source, edits, policy):
    rid = report["id"]
    lists = {
        k: []
        for k in ("accounts", "months", "guarantees", "inquiries", "risks", "evidence", "payments")
    }
    warnings = list(report["warnings"])
    by_account = {}
    pools = defaultdict(set)
    used = defaultdict(set)
    sums = defaultdict(set)
    bad = set()
    seen = set()

    def risk(rule, level, text, refs):
        fid = key(rid, rule, refs, text)
        if not any(x["id"] == fid for x in lists["risks"]):
            lists["risks"].append(
                dict(id=fid, rule=rule, severity=level, label=text, evidence_ids=refs)
            )

    anchors = report["as_of"] or report["issued"]
    window = []
    if anchors:
        d = date.fromisoformat(anchors)
        for j in range(23, -1, -1):
            y, m = divmod(d.year * 12 + d.month - 1 - j, 12)
            window.append(f"{y:04d}-{m + 1:02d}")
    for row in source:
        eid = row["id"]
        v = dict(row["values"])
        if eid in edits:
            v.update(edits[eid])
        ref = [eid]
        unit = v.get("单位") or report.get("unit") or ""

        def amount(k, v=v, unit=unit):
            raw = v.get(k, "")
            if not raw:
                return None
            if v.get("币种", report.get("currency")) not in ("", "人民币", "CNY", "人民币元", "元"):
                warnings.append("币种不可比，未汇总外币金额")
                return None
            return money(raw if raw.endswith("元") else raw + unit)

        raw_account = v.get("账户", "")
        acc = key(rid, raw_account) if raw_account else eid
        display = "••••" + raw_account[-4:] if len(raw_account) > 4 else "账户待核"
        loc = row["locator"]
        clean = {
            k: (
                display
                if k == "账户"
                else mask(x)
                if k in {"名称", "姓名", "证件", "被担保人", "编号"}
                else re.sub(r"\d{8,}", "••••", x)
            )
            for k, x in v.items()
            if k not in {"流水号", "额度组"}
        }
        lists["evidence"].append(dict(id=eid, locator=loc, fields=clean, edited=eid in edits))
        common = dict(id=eid, account_id=acc, account=display, locator=loc, evidence_ids=ref)
        if "流水号" in v and amount("本金") is not None:
            lists["payments"].append(
                dict(
                    id=eid,
                    serial=v["流水号"],
                    date=day(v.get("交易日期", "")),
                    principal=fmt(amount("本金")),
                    interest=fmt(amount("利息")),
                    fee=fmt(amount("费用") or Decimal()),
                )
            )
        for field in ["汇总余额", "授信合计"]:
            if amount(field) is not None:
                sums[field].add(amount(field))
        if "查询原因" in v:
            q = (day(v.get("查询日", "")), v.get("查询机构", ""), v["查询原因"])
            if q not in seen or not all(q):
                lists["inquiries"].append(dict(**common, date=q[0], institution=q[1], reason=q[2]))
                seen.add(q)
        if "月份" in v and "还款状态" in v:
            period = day(v["月份"].replace("年", "-").replace("月", "") + "-01")[:7]
            status = v["还款状态"]
            if period:
                lists["months"].append(
                    dict(
                        **common,
                        month=period,
                        status=status,
                        due=fmt(amount("应还")),
                        paid=fmt(amount("实还")),
                        overdue=fmt(amount("逾期")),
                    )
                )
        if "担保余额" in v or "被担保人" in v or "担保金额" in v:
            item = (v.get("被担保人"), raw_account, v.get("担保余额"), v.get("担保金额"))
            if item not in seen:
                lists["guarantees"].append(
                    dict(
                        **common,
                        party=mask(item[0]),
                        balance=fmt(amount("担保余额")),
                        limit=fmt(amount("担保金额")),
                        end=day(v.get("到期日", "")),
                        method=v.get("担保方式", ""),
                    )
                )
                seen.add(item)
            continue
        status = v.get("状态", "")
        current = amount("当前逾期")
        if status in ("逾期", "当前逾期", "逾期未结清") or current and current > 0:
            risk("H01", "high", "当前逾期" + (f" {fmt(current)} 元" if current else ""), ref)
        if (
            v.get("分类") in ("次级", "可疑", "损失", "不良")
            or status in ("呆账", "代偿", "垫款")
            or v.get("特殊交易") in ("代偿", "垫款", "呆账")
        ):
            risk("H02", "high", "不良分类或特殊状态，请核对原件", ref)
        if money(v.get("历史逾期", "")):
            risk("M01", "medium", "历史逾期记录", ref)
        if amount("逾期") and not current or "结论" in v:
            risk("I02", "info", "核对原报告中逾期期间及结论", ref)
        if not raw_account and not {"余额", "额度", "已用"} & v.keys():
            continue
        if not {"余额", "额度", "已用", "状态", "分类", "当前逾期"} & v.keys():
            continue
        if (
            not raw_account
            and "余额" in v
            and not any(k in v for k in ("机构", "业务", "状态", "分类"))
        ):
            if amount("余额") is not None:
                sums["汇总余额"].add(amount("余额"))
            continue
        end = day(v.get("到期日", ""))
        group = v.get("额度组") or raw_account or eid
        if amount("额度") is not None:
            pools[group].add(amount("额度"))
        if amount("已用") is not None:
            used[group].add(amount("已用"))
        bucket = "未披露"
        if end and report["as_of"]:
            days = (date.fromisoformat(end) - date.fromisoformat(report["as_of"])).days
            bucket = next(
                (
                    name
                    for lim, name in [
                        (0, "已到期"),
                        (30, "1–30天"),
                        (90, "31–90天"),
                        (180, "91–180天"),
                        (365, "181–365天"),
                    ]
                    if days <= lim
                ),
                "一年以上",
            )
            if 0 < days <= 90 and status != "结清":
                risk("I01", "info", "90 天内合同到期，请核对计划本金", ref)
        item = dict(
            **common,
            institution=v.get("机构", ""),
            business=v.get("业务", ""),
            balance=fmt(amount("余额")),
            limit=fmt(amount("额度")),
            used=fmt(amount("已用")),
            status=status,
            classification=v.get("分类", ""),
            end=end,
            bucket=bucket,
            overdue=fmt(current),
            as_of=day(v.get("截至日", "")) or report["as_of"],
        )
        if acc in by_account:
            prior = by_account[acc]
            for k in (
                "balance",
                "limit",
                "used",
                "status",
                "institution",
                "business",
                "classification",
                "end",
                "as_of",
                "overdue",
            ):
                if prior[k] and item[k] and item[k] != prior[k]:
                    bad.add(acc)
                prior[k] = prior[k] or item[k]
            prior["evidence_ids"].append(eid)
        else:
            by_account[acc] = item
    for acc in bad:
        by_account[acc].update(balance=None, limit=None, used=None, status="冲突待核")
    lists["accounts"] = list(by_account.values())
    if bad or any(len(v) > 1 for v in sums.values()):
        warnings.append("同一账户或合计存在冲突，请核实")
    active = [a for a in by_account.values() if a["status"] not in ("结清", "已结清", "销户")]
    comparable = [a for a in active if not re.search("票据|担保|信用证|共同|承兑", a["business"])]
    balance = total(money(a["balance"]) for a in comparable)
    if len(sums["汇总余额"]) == 1:
        stated = next(iter(sums["汇总余额"]))
        if balance != stated:
            warnings.append("汇总与明细未核齐")
        balance = stated
    if bad or len(sums["汇总余额"]) > 1:
        balance = None
    limit = total(next(iter(x)) if len(x) == 1 else None for x in pools.values())
    if len(sums["授信合计"]) == 1:
        limit = next(iter(sums["授信合计"]))
    if bad or len(sums["授信合计"]) > 1 or any(len(x) > 1 for x in pools.values()):
        limit = None
        warnings.append("授信额度存在冲突")
    use = (
        total(next(iter(x)) if len(x) == 1 else None for x in used.values())
        if not bad and used.keys() == pools.keys()
        else None
    )
    inst = Counter()
    maturity = Counter()
    for a in comparable:
        if a["balance"] is not None:
            inst[a["institution"]] += Decimal(a["balance"])
            maturity[a["bucket"]] += Decimal(a["balance"])
    history = defaultdict(set)
    due_by_month = defaultdict(dict)
    ledger = {}
    for x in lists["months"]:
        link = (x["account_id"], x["month"])
        if link in ledger and any(
            ledger[link][col] != x[col] for col in ("status", "overdue", "paid", "due")
        ):
            x["evidence_ids"] = [*ledger[link]["evidence_ids"], x["id"]]
            x["status"] = "冲突待核"
            x["due"] = None
            warnings.append("账户月度还款状态冲突")
        ledger[link] = x
    lists["months"] = list(ledger.values())
    accounts = {a["account_id"]: a["account"] for a in lists["accounts"] + lists["months"]}
    lists["grid"] = [
        dict(
            id=acc,
            account_id=acc,
            account=display,
            cells=[
                dict(month=mo, status=entry["status"], evidence_ids=entry["evidence_ids"])
                if (entry := ledger.get((acc, mo)))
                else dict(month=mo, status="未披露", evidence_ids=[])
                for mo in window
            ],
        )
        for acc, display in accounts.items()
    ]
    for x in lists["months"]:
        due_by_month[x["month"]][x["account_id"]] = money(x["due"])
    for entry in lists["months"]:
        if entry["month"] in window and entry["status"] in {
            "正常",
            "逾期",
            "已结清",
            "结清",
            "历史逾期",
            "按时还款",
        }:
            history[entry["month"]].add(entry["status"])
    current_ids = {
        x["account_id"]
        for x in lists["accounts"]
        if x["status"] in ("逾期", "当前逾期", "逾期未结清") or money(x["overdue"])
    }
    for x in lists["months"]:
        if (
            x["month"] in window
            and x["status"] in ("逾期", "历史逾期")
            and not (x["month"] == anchors[:7] and x["account_id"] in current_ids)
        ):
            risk(
                "M01",
                "medium",
                x["account"] + " " + x["month"] + " 历史逾期记录",
                x["evidence_ids"],
            )
    overdue = 0
    streak = longest = 0
    for month in window:
        if {"逾期", "历史逾期"} & history.get(month, set()):
            streak += 1
            overdue += 1
        else:
            streak = 0
        longest = max(streak, longest)
    if report["person"] and len(history) < 24:
        warnings.append(f"近24个月中有{len(history)}个月有记录，{24 - len(history)}个月未覆盖")
    if balance is None:
        warnings.append("借款余额未核实")
    admissions = [x for x in lists["inquiries"] if x["reason"] in ("贷款审批", "信用卡审批")]
    if anchors:
        admissions = [
            x
            for x in admissions
            if x["date"]
            and 0
            <= (date.fromisoformat(anchors) - date.fromisoformat(x["date"])).days
            < policy["window"]
        ]
    if policy["queries"] and len(admissions) >= policy["queries"]:
        risk(
            "M02",
            "medium",
            f"{policy['window']} 天内审批查询 {len(admissions)} 次，达到配置次数",
            [a["id"] for a in admissions],
        )
    if policy["institutions"] and len(set(inst) - {""}) >= policy["institutions"]:
        risk(
            "M02",
            "medium",
            f"融资机构 {len(set(inst) - {''})} 家，达到配置值",
            [a["id"] for a in comparable],
        )
    overdue_records = [
        e for e in lists["months"] if e["month"] in window and e["status"] in ("逾期", "历史逾期")
    ]
    metrics = dict(
        balance=fmt(balance),
        limit=fmt(limit),
        used=fmt(use),
        usage=ratio(use, limit),
        count=len(active),
        institutions=len(set(inst) - {""}),
        concentration=ratio(max(inst.values()), balance)
        if inst and "" not in inst and sum(inst.values()) == balance
        else None,
        guarantees=len(lists["guarantees"]),
        months=len(history),
        overdue_months=overdue if history else None,
        longest=longest if history else None,
        inquiries=len(lists["inquiries"]),
        queries_by_type=dict(Counter(x["reason"] for x in lists["inquiries"])),
        repayment_due={m: fmt(total(v.values())) for m, v in due_by_month.items()},
        overdue_accounts=len({e["account_id"] for e in overdue_records}) if history else None,
        overdue_account_months=len(overdue_records) if history else None,
        top_three=ratio(sum(v for _, v in inst.most_common(3)), balance)
        if inst and "" not in inst and sum(inst.values()) == balance
        else None,
        maturity={k: fmt(v) for k, v in maturity.items()},
        classes=dict(Counter(a["classification"] or "未披露" for a in active)),
    )
    if (
        policy["concentration"]
        and metrics["concentration"]
        and Decimal(metrics["concentration"]) >= policy["concentration"]
    ):
        bank = inst.most_common(1)[0][0]
        risk(
            "M03",
            "medium",
            f"{bank} 借款占比 {metrics['concentration']}%，达到配置值",
            [a["id"] for a in comparable],
        )
    return dict(lists=lists, metrics=metrics, warnings=list(dict.fromkeys(warnings)))
