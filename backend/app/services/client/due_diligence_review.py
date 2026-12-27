"""在案件锁内校验依据。客户端不能指定计算结果、主体、状态或报告位置。"""

import re
from datetime import UTC, datetime

from app.agents.due_diligence.credit import _value_ok, reviewed_case_result
from app.agents.due_diligence.subagents.review_basis import mask
from app.core.errors import AppError


def require(ok, message):
    if not ok:
        raise AppError("INVALID_CONVERSATION_INPUT", message, 422)


def current(ok):
    if not ok:
        raise AppError("DUE_DILIGENCE_STALE", "案件或复核依据已更新，请刷新后核实", 409)


def find(rows, key):
    row = next((r for r in rows if r["id"] == key), None)
    current(row)
    return row


def apply_review(a, result, previous, user, revision):
    basic = a.op.startswith("basic.")
    rows = result["basic_details"]["fields"] if basic else result["validation_items"]
    row = find(rows, a.id)
    current(a.version == row["version"])
    reason = a.reason.strip()
    require(mask(reason) == reason, "意见中请使用脱敏证件号")
    key = "basic_decisions" if basic else "validation_decisions"
    state = previous.setdefault(key, {}).setdefault(result["subject_key"], {})
    event = dict(
        actor=str(user),
        revision=revision,
        at=datetime.now(UTC).isoformat(),
        op=a.op,
        version=a.version,
        reason=reason,
    )
    if a.op in ("basic.reset", "validation.reopen"):
        require(a.id in state, "没有可重开的决定")
        state.pop(a.id)
    else:
        require(reason, "请填写核实意见或补件原因")
        status = {
            "validation.request_material": "待补件",
            "validation.not_applicable": "不适用",
        }.get(a.op, "已核实")
        if basic:
            require(not a.aligned and not row["approval"], "审批条件不能用作申请依据")
            selected = find(row["options"], a.evidence_id)
            judicial = row["group"] == "judicial"
            role = row["key"] == "实际控制人"
            require(
                (a.op == "basic.review_judicial") == judicial
                and (a.op == "basic.bind_role") == role,
                "请按对应材料类型复核",
            )
            value = a.value.strip()
            if a.op == "basic.correct_field":
                require(
                    row["group"] in ("company", "application")
                    and row["key"]
                    and row["key"] not in {"申请人名称", "统一社会信用代码", "法人代表"}
                    and _value_ok(row["key"], value)
                    and mask(value) == value,
                    "请提供有原文依据且格式有效的更正值",
                )
                evidence = find(result["evidence"], selected["id"])
                require(
                    re.search(r"(?<![0-9.])" + re.escape(value) + r"(?![0-9.])", evidence["text"]),
                    "更正值须能在所选依据中完整定位",
                )
            else:
                require(not value, "本操作不允许改写原值")
            if role:
                names = [
                    e
                    for e in result["evidence"]
                    if e["type_id"] == "M05"
                    and e["field_key"] == "身份证号"
                    and e["subject"] == selected["value"]
                    and e["reviewable"]
                    and e["material_id"] not in result["basic_details"]["expired"]
                ]
                require(len({e["value"] for e in names}) == 1, "请补充与控制人对应的唯一有效证件")
            event.update(evidence_id=selected["id"], value=value)
        else:
            require(not a.evidence_id and not a.value, "不能指定计算来源或金额")
            require(
                not a.aligned or (row["alignable"] and a.op == "validation.confirm"),
                "当前依据不支持确认同口径",
            )
            if status == "已核实":
                require(
                    any(s["value"] is not None for s in row["sources"]),
                    "没有可供采用的依据，请先补件",
                )
                if row["status"] in ("资料不足", "不可比") and not a.aligned:
                    require(
                        not re.search("一致|相符|无差异|无异常", reason),
                        "口径未齐，只能说明局限或补件",
                    )
            event.update(aligned=a.aligned)
        state[a.id] = {**event, "status": status}
    previous.setdefault("review_history", []).append(
        dict(event, id=a.id, subject=result["subject_key"])
    )


def page_for(result, q):
    data = result["basic_details"]
    if q.kind == "validation_items":
        rows = [
            r
            for r in result["validation_items"]
            if all(
                not getattr(q, k) or r[k] == getattr(q, k)
                for k in ("category", "period", "status", "review")
            )
        ]
    elif q.kind == "validation_evidence":
        ids = set(find(result["validation_items"], q.id)["evidence_ids"])
        rows = [
            dict(
                id=e["id"],
                file=mask(e["file_name"]),
                locator=e["locator"],
                material_id=e["material_id"],
                text="请到专业模块核对原件",
            )
            for e in result["evidence"]
            if e["id"] in ids
        ]
    elif q.kind == "basic_evidence" and q.id:
        ids = {s["id"] for s in find(data["fields"], q.id)["options"]}
        rows = [e for e in data[q.kind] if e["id"] in ids]
    else:
        rows = data[q.kind]
    offset = (q.page - 1) * q.size
    return dict(
        items=rows[offset : offset + q.size],
        total=len(rows),
        page=q.page,
        size=q.size,
        revision=q.revision,
    )


async def review_page(store, actor, case_id, query):
    def read(case, materials, previous):
        current(case["revision"] == query.revision)
        return dict(
            evidence=[],
            modules={"page": page_for(reviewed_case_result(case, materials, previous), query)},
        )

    return (await store.read(actor, case_id, read))["modules"]["page"]


def append_findings(case, put, values, references):
    for row in case.get("modules", {}).get("cross_validation", {}).get("findings", []):
        group = row["code"][0]
        key = {
            "B": "对销售收入真实性的调查和判断",
            "E": "对销售收入真实性的调查和判断",
            "C": "财务经营状况整体评价",
            "D": "财务经营状况整体评价",
            "F": "第一还款来源评价" if row["code"] == "F04" else "需求合理性分析",
        }.get(group, "风险分析")
        figures = ""
        if row["difference"] is not None:
            figures = f"差额 {row['difference']} 元"
            if row["rate"] is not None:
                figures += f"，差异率 {row['rate']}%"
        line = " ".join(
            filter(
                None,
                [row["period"], row["title"], "（" + row["status"] + "）", figures, row["reason"]],
            )
        )
        put(
            key,
            "\n".join(filter(None, [values.get(key), line])),
            "交叉校验",
            list(dict.fromkeys([*references.get(key, []), *row["evidence_ids"]])),
        )
