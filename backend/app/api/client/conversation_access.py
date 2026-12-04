"""会话入口的归属预检与流式订阅身份复核。"""

import asyncio
from contextlib import aclosing
from datetime import UTC, datetime

from fastapi import Request

from app.core.errors import AppError
from app.schemas.identity import AuthContext


async def authorize_client_request(request: Request, current: AuthContext) -> None:
    session_prefix = request.app.state.settings.api_prefix + "/sessions/"
    path = request.url.path.rstrip("/")
    if path.startswith(session_prefix):
        session_id = path[len(session_prefix):].split("/", 1)[0]
        await request.app.state.conversation_service.authorize(
            current, session_id, optional=request.method == "DELETE",
        )


async def guard_run_events(context, events, *, assert_live):
    pending = None
    async with aclosing(events):
        try:
            while True:
                await assert_live(context)
                if pending is None:
                    pending = asyncio.create_task(anext(events))
                remaining = (context.expires_at - datetime.now(UTC)).total_seconds()
                if remaining <= 0:
                    return
                done, _ = await asyncio.wait({pending}, timeout=min(5, remaining))
                if not done:
                    continue
                try:
                    event = pending.result()
                except StopAsyncIteration:
                    return
                pending = None
                await assert_live(context)
                yield event
        except AppError:
            return
        finally:
            if pending is not None:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
