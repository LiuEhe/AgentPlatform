import calendar
import re
from datetime import date

DAY = r"\d{4}[-./年]\d{1,2}[-./月]\d{1,2}日?"


def day(raw):
    if not re.fullmatch(DAY, raw):
        return ""
    try:
        result = date(*map(int, re.findall(r"\d+", raw)))
        return result.isoformat() if 1900 <= result.year <= 2199 else ""
    except ValueError:
        return ""


def period(value):
    """Return inclusive ISO bounds. Never substitute the print date for a tax period."""
    raw = re.sub(r"\s+|^自|年度$|累计$", "", value).strip()
    parts = re.findall(DAY, raw)
    if parts and re.fullmatch(rf"{DAY}(?:(?:至|~|—|-|到){DAY})?", raw):
        start, end = day(parts[0]), day(parts[-1])
        return (start, end) if start and end and start <= end else ("", "")
    if m := re.fullmatch(r"(\d{4})年?第?([一二三四1234])季度", raw):
        year = int(m[1])
        last = ("一二三四".index(m[2]) + 1 if not m[2].isdigit() else int(m[2])) * 3
        first = last - 2
    elif m := re.fullmatch(r"(\d{4})年?(\d{1,2})月?[-至~—](\d{1,2})月", raw):
        year, first, last = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{4})(?:[-年./](\d{1,2})月?|年)?", raw):
        year = int(m[1])
        first, last = (int(m[2]),) * 2 if m[2] else (1, 12)
    else:
        return "", ""
    if not (1900 <= year <= 2199 and 1 <= first <= last <= 12):
        return "", ""
    return date(year, first, 1).isoformat(), date(
        year, last, calendar.monthrange(year, last)[1]
    ).isoformat()


def display(start, end):
    if not start or not end:
        return ""
    if start[:4] == end[:4] and start[5:] == "01-01" and end[5:] == "12-31":
        return start[:4]
    if start[:7] == end[:7] and start.endswith("-01") and period(start[:7])[1] == end:
        return start[:7]
    return start + " 至 " + end
