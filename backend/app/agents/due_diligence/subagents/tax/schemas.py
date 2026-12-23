import hashlib
import json
from decimal import Decimal

TYPES = ("M10", "M38")
SLOT = "上年纳税额"
VAT = "增值税"
CIT = "企业所得税"
RECEIPT = "完税证明"
FIELDS = {
    VAT: (
        "销售额",
        "适用税率计税销售额",
        "按简易办法计税销售额",
        "免税销售额",
        "出口免税销售额",
        "免抵退办法出口销售额",
        "未开票销售额",
        "销项税额",
        "进项税额",
        "进项税额转出",
        "期末留抵税额",
        "应纳税额合计",
        "应纳税额减征额",
        "本期免税额",
    ),
    CIT: (
        "纳税调整增加额",
        "纳税调整减少额",
        "营业收入",
        "营业成本",
        "利润总额",
        "实际利润额",
        "应纳税所得额",
        "税率",
        "减免所得税额",
    ),
}
COMMON = ("应纳税额", "已缴税额", "预缴税额", "应补退税额")
LABELS = set(COMMON).union(*FIELDS.values())
DEFAULT_TAXES = set(
    "增值税 企业所得税 城市维护建设税 房产税 印花税 城镇土地使用税 土地增值税 车船税 "
    "消费税 资源税 环境保护税 车辆购置税 契税 耕地占用税 关税 烟叶税".split()
)


def signature(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def money(value):
    return format(Decimal(value), ".2f")
