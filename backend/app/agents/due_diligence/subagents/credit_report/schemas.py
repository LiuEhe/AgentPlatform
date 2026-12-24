"""Private facts carry source references. Only explicit projections reach a case view."""

import json
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256
from unicodedata import normalize

TYPES = {"M21", "M32"}
ROLES = ("申请企业", "实际控制人", "法定代表人", "自然人股东", "自然人保证人")
COMPANY = "借款人征信情况及不良记录"
CREDIT = "借款人实际授信明细及合计"
GUARANTEE = "借款人对外担保具体情况"
CONTROL = "实际控制人近24个月征信逾期及涉诉情况"
DEBTS = "实际控制人实际负债明细及合计"
PERSONAL_GUARANTEE = "实际控制人主要股东对外担保情况"
OWNER = "其他股东征信记录及不良、涉诉情况"
OWNER_DEBTS = "其他股东实际负债明细及合计"
SLOTS = {COMPANY, CREDIT, GUARANTEE, CONTROL, DEBTS, PERSONAL_GUARANTEE, OWNER, OWNER_DEBTS}


def key(*parts):
    return sha256(
        json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:32]


def norm(s):
    return "".join(normalize("NFKC", str(s or "")).split()).casefold()


def mask(s):
    return s[:1] + "**" if s else "待核实"


def day(s):
    m = re.fullmatch(r"(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})日?", str(s).strip())
    if m:
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            return ""
    return ""


def money(s):
    m = re.fullmatch(
        r"([0-9]{1,16}(?:\.[0-9]{1,4})?)\s*(万元|元)?", str(s).replace(",", "").strip()
    )
    if not m:
        return None
    v = Decimal(m[1]) * (10000 if m[2] == "万元" else 1)
    return v if v == v.quantize(Decimal(".01")) else None


def fmt(value):
    return None if value is None else f"{value:.2f}"
