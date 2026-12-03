"""身份管理列表按时间和唯一标识翻页。"""

import base64
import json
from datetime import datetime
from uuid import UUID

from app.core.errors import AppError


def read_cursor(cursor: str | None, time_field: str, id_field: str):
    if cursor is None:
        return None, None
    try:
        if len(cursor) > 512:
            raise ValueError
        item = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        if not isinstance(item, dict) or set(item) != {time_field, id_field}:
            raise ValueError
        stamp, identifier = datetime.fromisoformat(item[time_field]), UUID(item[id_field])
        if stamp.tzinfo is None:
            raise ValueError
    except (ValueError, TypeError, AttributeError, UnicodeError):
        raise AppError("VALIDATION_ERROR", "分页游标无效，请重新查询", 422) from None
    return stamp, identifier


def page_cursor(rows, limit: int, time_field: str, id_field: str) -> str | None:
    if len(rows) <= limit:
        return None
    last = rows[limit - 1]
    payload = {time_field: last[time_field].isoformat(), id_field: str(last[id_field])}
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
