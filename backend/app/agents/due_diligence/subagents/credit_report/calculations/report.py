from ..schemas import (
    COMPANY,
    CONTROL,
    CREDIT,
    DEBTS,
    GUARANTEE,
    OWNER,
    OWNER_DEBTS,
    PERSONAL_GUARANTEE,
)


def project(people):
    slots = {}
    notes = []
    sections = []

    def add(slot, line):
        if line:
            slots[slot] = "\n".join(filter(None, [slots.get(slot), line]))

    for p in people:
        label = "、".join(p["roles"]) or "关联个人"
        title = f"{label} {p['name']}"
        if not p["eligible"]:
            notes.append(label + " · " + p["reason"])
            continue
        name = p["name"]
        m = p["metrics"]
        balance = m.get("balance")
        missing = "。".join(p["warnings"])
        findings = [
            (
                "【"
                + {"high": "高风险", "medium": "中风险", "info": "提示"}[r["severity"]]
                + ("·待复核" if r["state"] == "pending" else "")
                + "】"
                + r["label"]
                + ("，" + r["opinion"] if r.get("opinion") else "")
            )
            for r in p["items"]
        ]
        facts = "。".join(filter(None, [name + "，报告出具日 " + p["issued"], missing, *findings]))
        line = name + "，" + ("借款余额 " + balance + " 元" if balance else "借款余额待核实")
        detail = "、".join(
            f"{a['institution']} {a['business']} {a['account']} 余额 {a['balance'] or '待核'}"
            for a in p["accounts"]
        )
        if detail:
            line += "。" + detail
        guarantees = "、".join(
            a["party"] + " " + a["method"] + " 余额 " + (a["balance"] or "待核")
            for a in p["guarantees"]
        )
        if not p["person"]:
            add(COMPANY, facts)
            add(
                CREDIT,
                line
                + "。授信合计 "
                + (m.get("limit") or "未披露")
                + "，已用 "
                + (m.get("used") or "未披露"),
            )
            add(GUARANTEE, guarantees)
        elif "实际控制人" in p["roles"] or "自然人股东" in p["roles"]:
            controller = "实际控制人" in p["roles"]
            if m["months"]:
                facts += (
                    f"。近24个月有记录 {m['months']} 个月，可核实逾期 {m['overdue_months']} 个月"
                )
            add(CONTROL if controller else OWNER, facts)
            add(DEBTS if controller else OWNER_DEBTS, line)
            if guarantees:
                add(PERSONAL_GUARANTEE, name + " " + guarantees)
        elif any(r["state"] == "pending" for r in p["items"]):
            notes.append("关联个人征信有待复核事项")
        if p["confirmed"]:
            sections.append(title + "。" + p["section"])
        elif p["stale"]:
            notes.append(label + "风险摘要依据已变，待重新确认")
    return dict(slots=slots, notes=list(dict.fromkeys(notes)), sections=sections)
