import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

INVOICES = {"M16", "M18", "M69"}
TYPES = INVOICES | {"M01"}
SLOTS = {"主要产品", "主要上下游（前五大上下游客户名称）", "前五大客户稳定性"}
SALES_NOTE = "对销售收入真实性的调查和判断"
RELATED = {
    SALES_NOTE,
    "风险分析",
    "经营情况总体分析及评价（应有明确的结论）",
    "第一还款来源评价",
    "分析主营业务收入与上年变化及原因",
}


def signature(*parts):
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def identity(*parts):
    return str(uuid5(NAMESPACE_URL, signature(*parts)))


def fmt(amount):
    return format(amount, ".2f")


FIELDS = {
    "number": "发票号码 发票号",
    "code": "发票代码",
    "date": "开票日期 日期",
    "seller": (
        "销售方名称 销方名称 销售方 销方 卖方 供方 供货方 供货单位 出卖人 乙方（卖方） 甲方（卖方）"
    ),
    "buyer": (
        "购买方名称 购方名称 购买方 购方 买方 需方 采购方 采购单位 买受人 乙方（买方） 甲方（买方）"
    ),
    "seller_id": "销方税号 销售方税号 卖方统一社会信用代码",
    "buyer_id": "购方税号 购买方税号 买方统一社会信用代码",
    "amount": "金额 不含税金额 不含税总额 不含税合同金额 金额合计 交易金额 不含税合计",
    "tax": "税额 税额合计 合计税额",
    "gross": (
        "价税合计 含税金额 价税合计（小写） 含税总价 含税总金额 含税合同金额 "
        "合同含税金额 含税总额 合同含税总价"
    ),
    "currency": "币种 货币",
    "contract": "合同号 合同编号 合同号码 关联合同号 关联合同编号",
    "product": "货物或服务名称 项目名称 商品名称 标的 合同标的 产品名称 货物名称 品名 服务内容",
    "line_no": "明细序号 发票行号 商品行号 明细行号",
    "face": "发票价税合计 票面价税合计 整票价税合计",
    "units": "数量",
    "price": "单价",
    "status": "发票状态 状态 合同状态",
    "original": "原发票号码 对应蓝字发票号码 原蓝字发票号码 蓝字发票号码 原发票号",
    "total": "合同金额 合同总额 合同总金额 总金额 合同总价 总价款 合同总价款",
    "basis": "是否含税 含税约定 计价口径 含税情况",
    "signed": "签约日期 签订日期 签署日期",
    "validity": "合同有效期 有效期 履行期限 交付或履行期限",
    "terms": "结算条款 付款条件 付款节点 付款方式 付款条款 结算方式",
    "due": "约定付款日 付款日期 到期日",
    "change": "变更条款 终止条款 补充协议",
    "memo": "摘要 备注",
    "unit": "金额单位",
    "kind": "发票种类 发票类型 票种",
    "first": "甲方",
    "second": "乙方",
}
ALIASES = {alias: k for k, v in FIELDS.items() for alias in v.split()}
