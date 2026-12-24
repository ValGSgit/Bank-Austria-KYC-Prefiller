"""Stops request bodies that are too large while they arrive.

The framework stores a whole upload before any endpoint code runs, so the size
of a request has to be limited here, one layer below. Per-file limits are
checked afterwards in uploads.py.
"""

from __future__ import annotations

import contextlib

from starlette.responses import JSONResponse

from . import settings


class _TooLarge(Exception):
    pass


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        is_upload = scope["method"] == "POST" and scope["path"].rstrip("/") == "/api/cases"
        limit = settings.MAX_REQUEST_BYTES if is_upload else settings.MAX_JSON_BYTES
        message = f"The request is larger than {limit // 1024 // 1024} MB in total." if is_upload else "The request is too large."
        refusal = JSONResponse({"detail": {"message": message}}, status_code=413)

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await refusal(scope, receive, send)

        received, exceeded, started = 0, False, False

        async def counted_receive():
            nonlocal received, exceeded
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                exceeded = True
                raise _TooLarge
            return message

        async def guarded_send(message):
            # The framework turns _TooLarge into its own error; that answer is dropped.
            nonlocal started
            if not exceeded:
                started = True
                await send(message)

        with contextlib.suppress(_TooLarge):
            await self.app(scope, counted_receive, guarded_send)
        if exceeded and not started:
            await refusal(scope, receive, send)
