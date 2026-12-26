"""Who may talk to the editor: only the person who started it.

A localhost port is open to every user of the machine, and to web pages through DNS
rebinding. So each run has a secret: the link `define` prints (and opens) carries it, the
first visit swaps it for a cookie, and every request without it is refused.
"""

from __future__ import annotations

import html
import ipaddress
import secrets
import socket
import sys
import tempfile
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.datastructures import Headers

_NO_ACCESS = (
    "This editor needs the link that `define` printed when it started. Open that link; "
    "pages already open will then work again."
)


class Access:
    """One run's secret, and the private file that hands it to the browser."""

    def __init__(self, host: str) -> None:
        self.token = secrets.token_urlsafe(32)
        self._names = {"localhost", host.lower(), socket.gethostname().lower()}
        self._link_file: Path | None = None

    def link(self, base_url: str) -> str:
        return f"{base_url}/?{urlencode({'token': self.token})}"

    def matches(self, candidate: str | None) -> bool:
        return candidate is not None and secrets.compare_digest(
            candidate.encode(), self.token.encode()
        )

    def allows_host(self, host: str | None) -> bool:
        """DNS rebinding needs a foreign *name*; an IP address can't be rebound. The port
        isn't checked: through an SSH tunnel it is the tunnel's."""
        name = _split_host(host)[0]
        if name is None:
            return False
        if name in self._names:
            return True
        try:
            ipaddress.ip_address(name)
        except ValueError:
            return False
        return True

    def write_link_file(self, link: str) -> Path:
        """A page only this user can read that redirects to `link`. Other users can see
        the browser's command line; it then shows this path and not the secret.

        On Linux it goes in the home folder: /tmp and hidden folders are closed to
        browsers installed as snaps. Elsewhere the temp folder is already per user.
        """
        folder = Path.home() if sys.platform.startswith("linux") else None
        url = html.escape(link, quote=True)
        # mkstemp semantics: mode 0600 from the moment it exists.
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            prefix="define-editor-",
            suffix=".html",
            dir=folder,
            delete=False,
        ) as f:
            self._link_file = Path(f.name)
            f.write(
                '<!doctype html><meta charset="utf-8"><title>define edit</title>'
                f'<meta http-equiv="refresh" content="0;url={url}">'
                f'<a href="{url}">Open the editor</a>\n'
            )
        return self._link_file

    def remove_link_file(self) -> None:
        if self._link_file is None:
            return
        try:
            self._link_file.unlink(missing_ok=True)
        except OSError:  # Windows: still open in the browser; shutdown tries again
            return
        self._link_file = None


class AccessGuard:
    """ASGI wrapper around the whole app, static files included."""

    def __init__(self, app, access: Access) -> None:
        self.app = app
        self.access = access

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            try:
                await self.app(scope, receive, send)
            finally:
                self.access.remove_link_file()
            return
        if scope["type"] != "http":  # the editor has no websockets
            await send({"type": "websocket.close", "code": 1008})
            return
        response = self._refuse_or_sign_in(scope)
        await (response or self.app)(scope, receive, send)

    def _refuse_or_sign_in(self, scope) -> Response | None:
        headers = Headers(scope=scope)
        host = headers.get("host")
        if not self.access.allows_host(host):
            return JSONResponse({"detail": "unknown Host refused"}, status_code=403)
        cookie = _cookie_name(host)
        query = parse_qsl(scope["query_string"].decode("latin-1"))
        if scope["method"] == "GET" and self.access.matches(dict(query).get("token")):
            self.access.remove_link_file()
            rest = urlencode([(k, v) for k, v in query if k != "token"])
            # A leading // would make the path a host name.
            path = "/" + scope["path"].lstrip("/")
            response = RedirectResponse(path + (f"?{rest}" if rest else ""), 303)
            # Lax, not Strict: the link file is another site, and Strict cookies would
            # be withheld from the redirect that follows.
            response.set_cookie(
                cookie, self.access.token, httponly=True, samesite="lax"
            )
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Cache-Control"] = "no-store"
            return response
        if self.access.matches(_read_cookie(headers.get("cookie"), cookie)):
            return None
        if "text/html" in headers.get("accept", ""):
            return HTMLResponse(
                f"<!doctype html><title>define edit</title><p>{_NO_ACCESS}</p>", 401
            )
        return JSONResponse({"detail": _NO_ACCESS}, status_code=401)


def _split_host(host: str | None) -> tuple[str | None, int | None]:
    try:
        parts = urlsplit(f"//{host or ''}")
        return parts.hostname, parts.port
    except ValueError:
        return None, None


def _cookie_name(host: str | None) -> str:
    """Browsers share cookies between ports, so two editors need two names."""
    return f"define_session_{_split_host(host)[1] or 80}"


def _read_cookie(header: str | None, name: str) -> str | None:
    # One by one: SimpleCookie drops everything after a cookie it can't parse, and other
    # programs on localhost send theirs here too.
    for part in (header or "").split(";"):
        if part.split("=", 1)[0].strip() != name:
            continue
        try:
            return SimpleCookie(part.strip())[name].value
        except (CookieError, KeyError):
            return None
    return None
