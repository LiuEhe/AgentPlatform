import re

from ..schemas import SHARE_FIELDS


def extract_basic(task):
    from ....credit import extract_fields

    kind = task["type_id"]
    blocks = task["blocks"]
    entries = list(task.get("model_entries", []))
    if kind == "M04":
        header = []
        for ix, block in enumerate(blocks):
            for line in block["text"].splitlines():
                cells = [s.strip() for s in line.split("\t")]
                if "股东名称" in cells and len(cells) > 1:
                    header = cells
                elif header and len(cells) == len(header):
                    entries.extend(
                        (ix, k, v, line)
                        for k, v in zip(header, cells, strict=True)
                        if k in SHARE_FIELDS and v
                    )
    rows = extract_fields(
        task["material_id"],
        kind,
        blocks,
        model_entries=entries,
        company_name=task.get("company_name", ""),
    )
    if kind == "M31":
        foreign = any(
            r["source_field"] == "币种"
            and r["value"].upper() not in {"人民币", "人民币元", "CNY", "RMB"}
            for r in rows
        )
        for r in rows:
            if foreign and r["field_key"] == "申请授信额度":
                r["field_key"] = ""
                r["currency_unverified"] = True
                continue
            if re.search("审批|批复|批准|同意授信|目标定价", r["text"]) or (
                not r["field_key"]
                and r["source_field"] in {"申请金额", "期限", "用途", "利率", "申请执行利率"}
            ):
                r["field_key"] = ""
                r["approval"] = True
    if kind == "M49":
        failed = any(
            r["source_field"] == "查询状态"
            and re.search("失败|不成功|异常|超时|未完成", r["value"])
            for r in rows
        )
        failed = failed or any(
            re.search("查询失败|系统异常|服务异常|查询超时", r["value"]) for r in rows
        )
        if failed:
            for r in rows:
                if r["field_key"] == "借款人涉诉情况":
                    r["field_key"] = ""
    return rows
