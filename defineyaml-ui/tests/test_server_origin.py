"""server.py's same-origin guard: a page on another origin must not be able to drive
state-changing routes, whatever cookie the browser adds (e.g. /api/setup/import writing a
tree into an arbitrary folder). Driven over raw ASGI - httpx isn't a dependency.
"""

from __future__ import annotations

import asyncio

import pytest

from defineyaml_ui.server import create_app

HOST = b"127.0.0.1:8765"


def _post_status(headers: list[tuple[bytes, bytes]]) -> int:
    app = create_app(None)
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/setup/open",
        "raw_path": b"/api/setup/open",
        "query_string": b"",
        "headers": [(b"host", HOST), (b"content-type", b"application/json"), *headers],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8765),
    }
    body = b'{"path": "/nonexistent-defineyaml-dir"}'
    sent: list[dict] = []
    received = False

    async def receive():
        nonlocal received
        if received:
            return {"type": "http.disconnect"}
        received = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


@pytest.mark.parametrize(
    "headers",
    [
        [(b"origin", b"https://evil.example")],
        [(b"origin", b"http://127.0.0.1:9999")],
        [(b"sec-fetch-site", b"cross-site")],
    ],
)
def test_cross_origin_post_refused(headers):
    assert _post_status(headers) == 403


@pytest.mark.parametrize(
    "headers",
    [[], [(b"origin", b"http://" + HOST), (b"sec-fetch-site", b"same-origin")]],
)
def test_same_origin_post_reaches_route(headers):
    # The route itself rejects the missing directory - proof the guard let it through.
    assert _post_status(headers) == 400
