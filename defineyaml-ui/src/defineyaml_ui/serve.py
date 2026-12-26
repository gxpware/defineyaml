"""Run the editor server: take a port, open the browser on it, serve."""

from __future__ import annotations

import ipaddress
import socket
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path

import uvicorn

from .access import Access, AccessGuard
from .server import create_app

DEFAULT_PORT = 8765


class PortUnavailableError(Exception):
    pass


def bind(host: str, port: int | None) -> socket.socket:
    """A listening socket. `port` None: DEFAULT_PORT, or any free one if that is taken
    (another user's editor, say). A port that was asked for is used or refused."""
    if port is not None:
        return _listen(host, port)
    try:
        return _listen(host, DEFAULT_PORT)
    except PortUnavailableError:
        return _listen(host, 0)


def _listen(host: str, port: int) -> socket.socket:
    try:
        family, kind, proto, _, address = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE
        )[0]
        sock = socket.socket(family, kind, proto)
    except (OSError, OverflowError) as exc:
        raise PortUnavailableError(f"cannot use {host}:{port} - {exc}") from exc
    try:
        if sys.platform == "win32":
            # There SO_REUSEADDR would let two programs share the port.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(address)
        sock.listen(128)
    except (OSError, OverflowError) as exc:
        sock.close()
        raise PortUnavailableError(f"cannot use {host}:{port} - {exc}") from exc
    return sock


def _address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def base_url(host: str, port: int) -> str:
    """Where a browser on this machine finds the server."""
    address = _address(host)
    if address is not None and address.is_unspecified:  # 0.0.0.0, ::
        host = "127.0.0.1" if address.version == 4 else "::1"
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def _open_browser(access: Access, link: str, echo: Callable[[str], None]) -> None:
    try:
        opened = webbrowser.open(access.write_link_file(link).as_uri())
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        echo("could not open a browser - use the link above")


def serve(
    root: Path | None,
    host: str,
    port: int | None,
    *,
    open_browser: bool,
    echo: Callable[[str], None],
) -> int:
    """Serve until stopped; the exit code. PortUnavailableError if there is no port."""
    sock = bind(host, port)
    with sock:
        access = Access(host)
        url = base_url(host, sock.getsockname()[1])
        link = access.link(url)
        if root is None:
            echo("no tree open - open a recent one, browse to one, or create one")
        else:
            echo(f"serving {root}")
        echo(f"open {link}")
        echo("the link is your key to the editor: don't share it")
        address = _address(host)
        if host != "localhost" and (address is None or not address.is_loopback):
            echo("warning: reachable from the network, over unencrypted HTTP")
        if open_browser:
            # The socket already listens, so the browser can only reach this server; it
            # waits until uvicorn is ready.
            threading.Thread(
                target=_open_browser, args=(access, link, echo), daemon=True
            ).start()
        app = AccessGuard(create_app(root), access)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            access.remove_link_file()
    return 0 if server.started else 3
