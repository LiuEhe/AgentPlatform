from ..schemas import SALES_NOTE


def project(summary):
    fields = {}
    basis = {
        "contract": "含税合同额",
        "invoice": "不含税净开票额",
        "transaction": "已核实经营收付",
    }[summary["basis"]]
    period = summary["year"] or "全部期间"
    prefix = f"已提供材料中，{period}按{basis}排名"
    ranks = summary["leaders"]
    if summary["products"]:
        fields["主要产品"] = "已提供销售资料涉及" + "、".join(summary["products"])
    parties = []
    for direction, label in (("采购", "供应商"), ("销售", "客户")):
        if ranks[direction]:
            parties.append(label + "为" + "、".join(r["other"] for r in ranks[direction]))
    if parties:
        fields["主要上下游（前五大上下游客户名称）"] = prefix + "，" + "，".join(parties) + "。"
    if ranks["销售"]:
        fields["前五大客户稳定性"] = (
            prefix
            + "，客户活跃月份数为"
            + "、".join(
                r["other"] + " " + (str(len(r["months"])) if r["months"] else "待核") + " 个月"
                for r in ranks["销售"]
            )
            + "。仅反映样本覆盖情况。"
        )
    if summary["contract_count"]:
        fields[SALES_NOTE] = (
            f"已提供购销合同 {summary['contract_count']} 份，"
            f"其中 {summary['matched']} 份可按含税口径核对票款。"
            f"尚有 {summary['unassigned']} 笔票款未分配完毕，"
            f"{summary['invalid']} 组分配需重新核实。"
            "请结合交付和验收凭证核对收入确认。"
        )
    return fields
