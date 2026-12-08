"""Refuse request bodies over a size limit, before the application reads them."""

import contextlib

from starlette._utils import get_route_path
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_TOO_LARGE = b'{"detail":"The request body is too large."}'


def exceeds_content_length(declared: str | None, limit: int) -> bool:
    """Refuse invalid or oversized declared lengths without parsing an unbounded integer."""
    if declared is None:
        return False
    if not declared.isascii() or not declared.isdecimal():
        return True
    digits = declared.lstrip("0")
    maximum = str(limit)
    return (len(digits), digits) > (len(maximum), maximum)


class BodyLimitMiddleware:
    """Answer 413 for an HTTP request whose body is larger than `max_bytes`.

    A declared `Content-Length` over the limit is refused at once. A body sent
    without one is counted as it arrives and refused as soon as it passes the
    limit, so a client cannot make the server hold an unbounded upload.
    """

    def __init__(
        self, app: ASGIApp, max_bytes: int, *, bounded_post_path: str | None = None
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.bounded_post_path = bounded_post_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on with a counting `receive`, or refuse it."""
        # The speech endpoint checks origin and media type before its own bounded read.
        if scope["type"] != "http" or (
            get_route_path(scope) == self.bounded_post_path and scope["method"] == "POST"
        ):
            await self.app(scope, receive, send)
            return

        if exceeds_content_length(Headers(scope=scope).get("content-length"), self.max_bytes):
            await _refuse(send)
            return

        received = 0
        refused = False
        started = False

        async def counting_receive() -> Message:
            nonlocal received, refused
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    refused = True
                    raise _BodyTooLargeError
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            # Once the body is refused, whatever the application tries to say
            # about the failed read is dropped in favour of the 413 below.
            if refused:
                return
            started = started or message["type"] == "http.response.start"
            await send(message)

        with contextlib.suppress(_BodyTooLargeError):
            await self.app(scope, counting_receive, guarded_send)
        if refused and not started:
            await _refuse(send)


class _BodyTooLargeError(Exception):
    """Raised inside the application's read to abandon an oversized body."""


async def _refuse(send: Send) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(_TOO_LARGE)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": _TOO_LARGE})
