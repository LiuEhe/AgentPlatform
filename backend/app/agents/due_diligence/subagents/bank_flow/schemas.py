import re
from uuid import NAMESPACE_URL, uuid5

TYPE = "M11"
IN = "经营回款"
OUT = "经营支出"
REFUND = "退款冲正"
TRANSFER = "内部互转"
OTHER = ("贷款入账", "融资还款", "关联往来", "个人消费", "非经营收支")
CATEGORIES = (IN, OUT, TRANSFER, REFUND, *OTHER, "待分类")


def stable(*parts):
    return str(uuid5(NAMESPACE_URL, repr(parts)))


def masked(value):
    return "••••" + value[-4:] if len(value) > 4 else "••••"


def clean_text(value):
    return re.sub(r"\d(?:[ -]?\d){6,}", lambda m: masked(m[0]), value)


def classify(row):
    income = row["amount"][0] != "-"
    memo = row["memo"]
    for rule, category in (
        ("退款|红冲|冲正|退货|退回", "退款冲正"),
        ("贷款|借款|融资|还本|还贷|放款", "贷款入账" if income else "融资还款"),
        ("股东|关联方|关联往来", "关联往来"),
        ("个人消费|生活费|消费支出", "个人消费"),
        ("内部互转|本人转账|归集|同名转账|内部划转", "内部互转"),
        ("销售回款|货款|服务费|采购款|销售款", IN if income else OUT),
    ):
        if re.search(rule, memo):
            return category
    return "待分类"
