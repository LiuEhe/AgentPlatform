import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from openpyxl.utils.cell import column_index_from_string

from ....extraction.tables import money
from ..schemas import ALIASES, fmt, identity


def day(raw):
    parts = re.fullmatch(r"(\d{4})[-./年]?(\d{1,2})[-./月]?(\d{1,2})日?(?: 00:00:00)?", raw)
    if not parts:
        raise ValueError
    return date(*map(int, parts.groups())).isoformat()


def amount(raw, unit=""):
    raw = raw.strip().lstrip("¥￥")
    value = money(raw.removesuffix("万元"))
    if raw.endswith("万元") or (unit == "万元" and not raw.endswith("元")):
        value *= 10000
    if value != value.quantize(Decimal("0.01")):
        raise ValueError
    return value


def invoice(r):
    if not all(r.get(k) for k in ("seller", "buyer", "number", "date")):
        raise ValueError
    booked = day(r["date"])
    if booked > date.today().isoformat():
        raise ValueError
    vals = {k: amount(r[k], r.get("unit")) for k in ("amount", "tax", "gross") if r.get(k)}
    if set(vals) == {"gross"}:
        # Retain an incomplete invoice for source review without inventing net sales.
        if r.get("status", "") not in {"", "正常", "有效", "蓝字", "蓝字发票", "正数发票"} or r.get(
            "original"
        ):
            r["issue"] = "票面状态及税额待核实"
        return dict(r, date=booked, gross=fmt(vals["gross"]), amount="", tax="")
    if "amount" not in vals:
        if "gross" not in vals or "tax" not in vals:
            raise ValueError
        vals["amount"] = vals["gross"] - vals["tax"]
    if "gross" in vals:
        if "tax" in vals and vals["amount"] + vals["tax"] != vals["gross"]:
            raise ValueError
        vals["tax"] = vals["gross"] - vals["amount"]
    if "tax" in vals:
        if vals["tax"] * vals["amount"] < 0:
            raise ValueError
        vals["gross"] = vals["amount"] + vals["tax"]
    status = r.get("status", "")
    if status.startswith("红") or r.get("original"):
        vals = {k: -abs(v) for k, v in vals.items()}
    if status not in {
        "",
        "有效",
        "正常",
        "正常发票",
        "正数发票",
        "蓝字",
        "蓝字发票",
        "红字",
        "红冲",
        "红字发票",
        "负数发票",
    }:
        r["issue"] = "票面状态待核实 · " + status
    if status == "负数发票" and vals["amount"] > 0:
        r["issue"] = "金额方向冲突"
    return dict(r, date=booked) | {
        k: fmt(vals[k]) if k in vals else "" for k in ("amount", "tax", "gross")
    }


def contract(r):
    basis = r.get("basis", "")
    if tagged := re.fullmatch(r"(.+?)\s*[（(](不?含税)[）)]", r.get("total", "")):
        r["total"] = tagged[1]
        if basis and basis != tagged[2]:
            r["issue"] = "合同含税口径冲突"
        basis = tagged[2]
    net = bool(r.get("amount") and not r.get("gross") and not r.get("total")) or basis in {
        "不含税",
        "否",
        "未税",
    }
    gross = bool(r.get("gross")) or basis in {"含税", "是", "含税价"}
    if (
        r.get("gross")
        and r.get("total")
        and amount(r["gross"], r.get("unit")) != amount(r["total"], r.get("unit"))
    ):
        r["issue"] = "合同总额存在冲突"
    if gross and net:
        r["issue"] = "合同含税口径冲突"
    value = r.get("gross") or r.get("total") or r.get("amount", "")
    total = ""
    if value and value not in {"待定", "按实际结算", "以实际发生为准", "无固定金额"}:
        total = fmt(amount(value, r.get("unit")))
        if Decimal(total) <= 0:
            raise ValueError
    if r.get("status") in {"终止", "已终止", "撤销", "已撤销", "解除", "作废", "已解除"}:
        r["issue"] = "合同已终止或撤销"
    if r.get("signed"):
        r["signed"] = day(r["signed"])
    return dict(r, total=total, basis="含税" if gross else "不含税" if net else "待核实")


def combine_lines(evidence):
    """Only sum numbered lines whose combined gross matches a printed face total."""
    by_bill = defaultdict(list)
    assembled = []
    for e in evidence:
        detail = e["detail"]
        if "line_no" in detail or "face" in detail:
            by_bill[detail["seller"], detail["number"], detail.get("code", "")].append(e)
        else:
            assembled.append(e)
    for group in by_bill.values():
        entry = group[0]
        data = [e["detail"] for e in group]
        rows = {r.get("line_no", ""): r for r in data}
        base = dict(data[0])
        fixed = (
            "buyer",
            "buyer_id",
            "seller_id",
            "date",
            "contract",
            "status",
            "original",
            "face",
            "unit",
        )
        consistent = all(len({r.get(k) for r in data}) == 1 for k in fixed)
        try:
            total = amount(base.get("face", ""), base.get("unit"))
        except ValueError:
            total = None
        if (
            not consistent
            or not total
            or "" in rows
            or len(rows) != len(data)
            or any(r.get("issue") or not r["gross"] or not r["amount"] for r in data)
            or abs(sum(Decimal(r["gross"]) for r in data)) != abs(total)
        ):
            base["issue"] = "明细行号、票面合计或销购信息待核对"
        else:
            for k in ("amount", "gross", "tax"):
                base[k] = fmt(sum(Decimal(r[k]) for r in data))
            base["product"] = "、".join(
                dict.fromkeys(r["product"] for r in data if r.get("product"))
            )
        base["lines"] = [
            {
                k: r.get(k, "")
                for k in ("line_no", "product", "price", "units", "amount", "tax", "gross")
            }
            for r in data
        ]
        assembled.append(
            dict(
                entry,
                id=identity([e["id"] for e in group]),
                locations=[e["locator"] for e in group],
                detail=base,
                value=base["amount"] + "元",
            )
        )
    return assembled


def extract_business(task):
    from ....credit import extract_fields, normalize_name

    mid, kind, blocks = task["material_id"], task["type_id"], task["blocks"]
    company = task.get("company_name", "")
    is_contract = kind == "M01"
    result = []
    broken = any(b.get("quality") == "partial" for b in blocks)
    headers = {}
    sheet = None
    has_table = False
    units = {}

    def record(raw, block, place, text):
        nonlocal broken
        try:
            if raw.get("currency", "").upper() not in {
                "",
                "CNY",
                "人民币",
                "人民币元",
                "RMB",
                "元",
            } or raw.get("unit", "") not in {"", "人民币元", "元", "万元"}:
                raw["issue"] = "币种或金额单位待核实"
            data = contract(raw) if is_contract else invoice(raw)
        except (TypeError, ValueError, OverflowError):
            broken = True
            block.setdefault("business_errors", []).append(place + " 日期、金额或关键字段无法核对")
            return
        seller, buyer = data.get("seller", ""), data.get("buyer", "")
        owner = next(
            (
                p
                for p in (seller, buyer, data.get("first"), data.get("second"))
                if p and normalize_name(p) == normalize_name(company)
            ),
            "",
        )
        amount_key = "total" if is_contract else "amount"
        date_key = "signed" if is_contract else "date"
        result.append(
            dict(
                id=identity(mid, kind, place, data),
                material_id=mid,
                type_id=kind,
                locator=place,
                text=text,
                source_field="合同总价" if is_contract else "金额",
                field_key="",
                subject=owner,
                value=data[amount_key] + "元" if data[amount_key] else "",
                quality=block.get("quality", ""),
                period=data.get(date_key, "")[:7] if not is_contract else "",
                **{"contract" if is_contract else "detail": data},
            )
        )

    for block in blocks:
        locator = block["locator"]
        match = re.match(r"(.+)!([A-Z]+)\d+", locator)
        current = match[1] if match else "正文"
        if current != sheet:
            sheet, headers = current, {}
            units = {}
        start = column_index_from_string(match[2]) if match else 1
        for n, line in enumerate(block["text"].splitlines(), 1):
            cells = [c.strip() for c in re.split(r"\t| {2,}", line)]
            if not any(cells) or cells[0] in {"小计", "合计", "总计", "本页合计"}:
                continue
            meta = re.fullmatch(r"(金额单位|单位|币种|货币)[:：\t]\s*([^\t]+)", line.strip())
            if meta:
                units["currency" if meta[1] in {"币种", "货币"} else "unit"] = meta[2]
                continue
            keys = {
                start + i: ALIASES.get(re.sub(r"[（(]元[）)]$", "", c)) for i, c in enumerate(cells)
            }
            if ("contract" if is_contract else "number") in keys.values() and (
                "seller" in keys.values() or "date" in keys.values()
            ):
                has_table = True
                headers = {i: k for i, k in keys.items() if k}
                if len(headers) != len(set(headers.values())):
                    broken = True
                continue
            if headers:
                row = {
                    headers[start + i]: val for i, val in enumerate(cells) if start + i in headers
                }
                record({**units, **row}, block, locator if match else f"{locator} 行 {n}", line)
    if has_table and not is_contract:
        result = combine_lines(result)
    if not has_table:
        entries = extract_fields(
            mid, kind, blocks, model_entries=task["model_entries"], company_name=company
        )
        fields = dict(units)
        refs = []
        for e in entries:
            key = ALIASES.get(e["source_field"])
            if not key:
                continue
            if e.get("extraction") == "model" and key in {
                "seller",
                "buyer",
                "contract",
                "gross",
                "original",
                "basis",
            }:
                # Party order, unrelated numbers and unlabelled amounts do not prove these roles.
                if not any(alias in e["text"] for alias, field in ALIASES.items() if field == key):
                    continue
            val = e["value"]
            if key in fields and fields[key] != val:
                if key in ("product", "terms", "change"):
                    val = fields[key] + "、" + val
                else:
                    broken = True
            fields[key] = val
            refs.append(e)
        if refs and (is_contract or fields.get("number")):
            block = next(b for b in blocks if b["locator"] == refs[0]["locator"])
            if any(b.get("quality") in {"ocr", "vision"} for b in blocks):
                block = dict(block, quality="ocr")
            if is_contract and re.search(r"补充协议|终止协议|解除协议", blocks[0]["text"][:40]):
                fields["issue"] = "合同变更待核实"
            record(fields, block, block["locator"], "\n".join(e["text"] for e in refs))
            if result:
                result[0]["locations"] = list(dict.fromkeys(e["locator"] for e in refs))
        if not result:
            result = entries
    if broken:
        for e in result:
            e["incomplete"] = True
    return result
