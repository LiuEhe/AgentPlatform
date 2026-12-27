"""所有来源在专业模块选定后取数。无可比依据时仅列示。"""

from datetime import date, timedelta
from decimal import Decimal

from ....calculations.business_checks import allocated, invoiced
from ....credit import normalize_name
from ...basic_diligence.calculations.ownership import amount
from ...review_basis import mask


def source(label, value=None, refs=(), unit="", basis=""):
    return dict(
        label=label,
        value=(str(value) if unit else mask(str(value)))
        if value is not None and value != ""
        else None,
        unit=unit,
        evidence_ids=list(dict.fromkeys(refs)),
        basis=basis,
    )


def yuan(label, value=None, refs=(), basis=""):
    return source(label, value, refs, "元", basis)


def describe(label, rows, key):
    values = list(dict.fromkeys(str(r[key]) for r in rows if r.get(key)))
    visible = "、".join(values[:12])
    if len(values) > 12:
        visible += f" 等 {len(values)} 项"
    return source(label, visible, [r["id"] for r in rows if r.get(key)], basis=values)


def annual_sales(rows, year):
    if not year or not rows or len({(r["subject_id"], r["scope"]) for r in rows}) != 1:
        return None
    ordered = sorted(rows, key=lambda r: r["start"])
    start = year + "-01-01"
    total = Decimal()
    for r in ordered:
        if (
            r["end"][:4] != year
            or r["start"] != start
            or r["quality"] in {"ocr", "vision", "partial"}
            or not r["tax_id"]
        ):
            return None
        start = (date.fromisoformat(r["end"]) + timedelta(days=1)).isoformat()
        total += Decimal(r["amount"])
    return total if ordered[-1]["end"] == year + "-12-31" else None


def calculate(case, result, flow, metrics, add):
    modules = result["modules"]
    company = result["subject_key"]
    fields = result["basic_details"]["fields"]

    def field(label):
        rows = [r for r in fields if label in (r["label"], r["key"]) and not r["approval"]]
        if len(rows) != 1:
            return source(label)
        r = rows[0]
        return source(
            label,
            r["value"],
            [r["selected"]] if "selected" in r else [o["id"] for o in r["options"]],
            basis=r["version"] + r["review"],
        )

    eids = {e["id"] for e in result["basic_details"]["basic_evidence"] if e["eligible"]}
    basic = [e for e in result["evidence"] if e["id"] in eids]
    tax = modules["tax"]
    filings = [
        r
        for r in tax["filings"]
        if not r.get("excluded")
        and r["subject_id"] in tax["selection"]["subject_ids"]
        and normalize_name(r["name"]) == company
    ]
    credit = [p for p in modules["credit_report"]["subjects"] if p["eligible"] and p["authorized"]]
    enterprise = next((p for p in credit if not p["person"]), {})
    accounts = flow["summary"]["accounts"]
    selected = [r for r in accounts if r["selected"]]
    finance = modules["finance"]
    scope = finance["report_scope"]
    lookup = {(m["period"], m["label"]): m for m in metrics if m["value"] is not None}
    fin_ids = {
        i for m in finance["scopes"].get(scope, {}).get("metrics", []) for i in m["evidence_ids"]
    }
    names = [
        source("建档", case["company_name"]),
        describe(
            "登记与申请", [e for e in basic if e["type_id"] in {"M03", "M04", "M31"}], "subject"
        ),
        describe("报表", [e for e in result["evidence"] if e["id"] in fin_ids], "subject"),
        describe("申报", filings, "name"),
        describe("企业户名", [a for a in selected if a["role"] == "corporate"], "owner"),
        source("获准征信", enterprise.get("name"), basis=enterprise.get("basis_version")),
    ]

    def identity(code, values):
        present = [s for s in values if s["value"]]
        keys = {normalize_name(x) for v in present for x in v["value"].split("、")}
        add(
            code,
            values,
            status="存在差异" if len(keys) > 1 else "一致" if len(present) > 1 else "资料不足",
        )
        return keys

    identity("A01", names)
    enterprise_code = (
        result["credit_detail"].get(enterprise.get("id"), {}).get("enterprise_code", "")
    )
    codes = identity(
        "A02",
        [
            describe(
                "登记代码", [e for e in basic if e["field_key"] == "统一社会信用代码"], "value"
            ),
            describe("申报代码", filings, "tax_id"),
            source(
                "获准征信代码",
                enterprise_code.upper() if len(enterprise_code) == 18 else None,
                basis=enterprise.get("basis_version"),
            ),
        ],
    )
    reps = [e for e in basic if e["source_field"] in ("法定代表人", "法人代表")]
    add(
        "A03",
        [source(e["file_name"], e["value"], [e["id"]]) for e in reps],
        status="待核实" if len({r["material_id"] for r in reps}) > 1 else "资料不足",
    )
    controller = field("实际控制人")
    if not any(r["key"] == "实际控制人" and r["review"] == "已核实" for r in fields):
        controller = source("实控关系未核实")
    add(
        "A04",
        [
            controller,
            field("身份证号"),
            source(
                "获准角色",
                "、".join(role for p in credit if p["person"] for role in p["roles"]),
                basis=[p["basis_version"] for p in credit if p["person"]],
            ),
        ],
    )
    add(
        "A05",
        [
            source("识别账户", len(accounts) or None),
            source(
                "已选企业户", sum(a["role"] == "corporate" for a in selected) if accounts else None
            ),
            source(
                "已选个人户", sum(a["role"] == "personal" for a in selected) if accounts else None
            ),
        ],
        basis=[(a["id"], a["role"], a["selected"], a["own"]) for a in accounts],
    )
    sales = [r for r in filings if r["kind"] == "销售额" and r["end"] and r["start"]]
    business = result["business_review"]
    contracts = [c for c in business["contracts"] if not c.get("issue")]
    invoices = [i for i in business["invoices"] if not i.get("excluded")]
    transactions = [r for r in flow["transactions"] if r["included"] and not r.get("excluded")]
    products = describe("产品与服务", contracts + invoices, "product")
    m = field("申请授信额度")
    request = yuan("客户申请", amount(m["value"] or ""), m["evidence_ids"], m["basis"])
    booked = case.get("amount_wan")
    add(
        "F01",
        [yuan("建档", Decimal(str(booked)) * 10000 if booked else None), request],
        compare=True,
    )
    add(
        "F02",
        [
            field("授信用途_借款人申请"),
            products,
            describe("采购合同", [r for r in contracts if r["direction"] == "采购"], "number"),
        ],
    )
    years = {p for p, _ in lookup if p.isdigit() and len(p) == 4} | {r["end"][:4] for r in sales}
    for year in sorted(years, reverse=True) or [""]:

        def get(label, y=year):
            metric = lookup.get((y, label), {})
            return source(
                label,
                metric.get("value"),
                metric.get("evidence_ids", []),
                metric.get("unit", "元"),
                [scope, metric.get("formula")],
            )

        revenue, cost, cash, outflow, sold, bought = map(
            get,
            [
                "营业收入",
                "营业成本",
                "经营回款金额",
                "经营支出金额",
                "销项开票不含税金额",
                "进项开票不含税金额",
            ],
        )
        group = [r for r in sales if r["end"][:4] == year]
        total = (
            annual_sales(group, year)
            if len(codes) == 1 and all(len(r["tax_id"]) == 18 for r in group)
            else None
        )
        declared = yuan(
            "全年有效申报",
            total,
            [r["id"] for r in group],
            [(r["start"], r["end"], r["amount"], r["tax_id"]) for r in group],
        )
        aligned = scope in {"单体", "母公司"} and total is not None
        add(
            "B01",
            [revenue, declared],
            year,
            parallel=True,
            alignable=aligned,
            reason="请先核实主体、全年覆盖及不含税销售范围",
        )
        for code, left, right in [
            ("B02", revenue, sold),
            ("B04", revenue, cash),
            ("C01", cost, bought),
            ("C02", cost, outflow),
        ]:
            missing = ""
            if year and code in ("B04", "C02") and right["value"] is not None:
                months = {
                    r["date"][5:7]
                    for r in transactions
                    if r["date"].startswith(year) and r["category"] + "金额" == right["label"]
                }
                gaps = [str(i) for i in range(1, 13) if f"{i:02d}" not in months]
                if gaps:
                    missing = (
                        "以下月份未见同类已核实交易，请核实账户覆盖：" + "、".join(gaps) + " 月"
                    )
            add(code, [left, right], year, parallel=True, reason=missing)
        for r in group:
            add(
                "B03",
                [
                    yuan("申报销售额", r["amount"], [r["id"]]),
                    yuan("销项不含税", *invoiced(invoices, r["start"], r["end"])),
                ],
                r["period"],
                target=r["id"],
                parallel=True,
                reason="请确认覆盖期及红冲处理" if len(codes) == 1 else "纳税主体代码待核实",
            )
        last = str(int(year) - 1) if year else ""
        rates = []
        for key in ("营业收入", "应收账款", "经营回款金额"):
            now, base = get(key), get(key, last)
            rate = None
            if now["value"] and base["value"] and Decimal(base["value"]) > 0:
                rate = f"{(Decimal(now['value']) / Decimal(base['value']) - 1) * 100:.2f}"
            rates.append(
                source(
                    key + "同比",
                    rate,
                    now["evidence_ids"] + base["evidence_ids"],
                    "%",
                    [now["value"], base["value"]],
                )
            )
        trends = []
        revenue_rate, receivable_rate, cash_rate = [
            Decimal(s["value"]) if s["value"] else None for s in rates
        ]
        if revenue_rate is not None:
            if receivable_rate is not None and receivable_rate > revenue_rate:
                trends.append("应收增速高于收入增速")
            if cash_rate is not None and cash_rate < 0 < revenue_rate:
                trends.append("收入增长而经营回款下降")
        add("B06", rates, year, reason="，".join(trends))
        start = get("存货", last)
        start["label"] = "上年末存货"
        add("C04", [start, bought, cost, get("存货")], year)
        add("F03", [request, revenue, cash, outflow], year)
        add("F04", [field("还款来源"), cash, get("经营活动产生的现金流量净额")], year)
    items = business["items"]
    add(
        "B05",
        [
            yuan("已分配销项含税", *allocated(items, "invoice", "销售")),
            yuan("已分配回款", *allocated(items, "transaction", "销售")),
        ],
        basis=[(s["id"], s["allocations"]) for s in items if s["direction"] == "销售"],
    )
    for c in contracts:
        code = "C03" if c["direction"] == "采购" else "E05"
        add(
            code,
            [
                source("合同", c["number"] or c["file_name"], [c["id"]]),
                source("已分配凭证数", len(c["links"]), [s["source_id"] for s in c["links"]]),
                yuan("经营模块差额", c["difference"]),
            ],
            target=c["id"],
            reason="，".join(c["warnings"]),
            basis=c["links"],
        )
    add("E01", [field("经营范围"), products])
    for code, direction, category in [("E02", "销售", "经营回款"), ("E03", "采购", "经营支出")]:
        left = [i for i in contracts + invoices if i["direction"] == direction]
        right = [t for t in transactions if t["category"] == category]
        unmatched = {normalize_name(i["other"]) for i in left if i.get("other")} - {
            normalize_name(i["other"]) for i in right if i.get("other")
        }
        add(
            code,
            [describe(direction + "对手", left, "other"), describe("资金对手", right, "other")],
            reason=f"有 {len(unmatched)} 名交易对手未找到同名结算方，请核对代付及账期"
            if unmatched and right
            else "",
        )
    related = {
        r["value"]
        for r in fields
        if r["review"] == "已核实" and r["key"] in ("主要股东", "实际控制人")
    }
    add(
        "E04",
        [
            source(
                "已核实人员",
                "、".join(sorted(related)),
                [
                    r["selected"]
                    for r in fields
                    if r["review"] == "已核实" and r["key"] in ("主要股东", "实际控制人")
                ],
            ),
            describe("同名候选", [t for t in transactions if t["other"] in related], "other"),
        ],
    )
    financing(enterprise, result, lookup, request, field, add)


def financing(p, result, lookup, request, field, add):
    check = p.get("check", {})
    detail = result["credit_detail"].get(p.get("id"), {})
    changes = [v for row in detail.get("checks", []) for v in row["changes"]]
    version = p.get("basis_version")
    add(
        "D01",
        [
            yuan("财报借款", check.get("finance"), check.get("evidence_ids", [])),
            yuan("还原余额", check.get("restored"), basis=version),
        ],
        check.get("target") or "",
        compare=True,
        reason=check.get("reason", ""),
    )
    for row in changes:
        add(
            "D02" if row["category"] == "贷款入账" else "D03",
            [
                yuan(row["category"], row["amount"], row["evidence_ids"]),
                yuan("已核实本金", row["principal"], basis=version),
            ],
            row["date"],
            target=row["id"],
        )
    for year in sorted(
        {r["date"][:4] for r in changes} | {y for y, k in lookup if k == "利息支出"}
    ):
        interest = [
            r for r in changes if r["date"].startswith(year) and r["category"] == "融资还款"
        ]
        paid = (
            sum(Decimal(r["interest"]) for r in interest)
            if interest and all(r["interest"] is not None for r in interest)
            else None
        )
        expense = lookup.get((year, "利息支出"), {})
        add(
            "D04",
            [
                yuan("报表利息支出", expense.get("value"), expense.get("evidence_ids", [])),
                yuan(
                    "区间已拆分利息",
                    paid,
                    [i for r in interest for i in r["evidence_ids"]],
                    version,
                ),
            ],
            year,
            parallel=True,
        )
    add(
        "D05",
        [
            field("担保方式_借款人申请"),
            source(
                "征信担保记录",
                sum(g.get("report_id") == p["report_id"] for g in detail["guarantees"])
                if p
                else None,
                basis=version,
            ),
        ],
        parallel=True,
    )
    add(
        "F05",
        [
            request,
            yuan("存量借款", p.get("metrics", {}).get("balance"), basis=version),
            yuan(
                "已核实区间偿还本金",
                sum(
                    Decimal(r["principal"])
                    for r in changes
                    if r["category"] == "融资还款" and r["principal"]
                )
                if any(r["category"] == "融资还款" and r["principal"] for r in changes)
                else None,
                basis=version,
            ),
        ],
    )
