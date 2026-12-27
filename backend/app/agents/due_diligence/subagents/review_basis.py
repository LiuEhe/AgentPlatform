"""一条复核只适用于同一主体、同一组来源和同一计算结果。"""

import hashlib
import json
import re


def signature(data):
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:32]


def mask(value):
    return re.sub(r"(?<!\d)(\d{3})\d{11}(\d{3}[\dXx])(?!\d)", r"\1***********\2", value)


def review(row, decisions, basis):
    row["version"] = signature([row, basis])
    previous = decisions.get(row["id"])
    row.update(review="未复核", reason="")
    if not previous:
        return
    if previous["version"] != row["version"] or previous.get("invalid"):
        previous["invalid"] = True
        row["review"] = "已失效"
        return
    row.update(
        review=previous["status"],
        reason=previous["reason"],
        actor=previous["actor"],
        at=previous["at"],
    )
    return previous


def invalidate_missing(decisions, rows):
    active = {row["id"] for row in rows}
    for key, edit in decisions.items():
        if key not in active:
            edit["invalid"] = True
