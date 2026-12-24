"""Strict amount parsing shared by tabular material readers."""

import re
from decimal import Decimal


def money(raw):
    if not raw or not re.fullmatch(
        r"[+-]?(?:\d{1,15}|\d{1,3}(?:,\d{3}){1,4})(?:\.\d{1,4})?元?", raw
    ):
        raise ValueError
    return Decimal(raw.removesuffix("元").replace(",", ""))
