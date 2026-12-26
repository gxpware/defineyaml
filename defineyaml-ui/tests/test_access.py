"""Only the person who started the editor can use it: the per-run secret, the Host check,
and which port and browser page a run ends up with."""

from __future__ import annotations

import asyncio
import os
import re
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from defineyaml_ui import serve as serve_module
from defineyaml_ui.access import Access, AccessGuard
from defineyaml_ui.serve import PortUnavailableError, base_url, bind

HOST = "127.0.0.1:8765"


async def _inner(_scope, _receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"in"})


def _request(access: Access, path="/", query="", method="GET", **headers):
    """(status, response headers) through the guard."""
    headers = {"host": HOST, **headers}
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode(),
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
    }
    asyncio.run(AccessGuard(_inner, access)(scope, receive, send))
    start = sent[0]
    return start["status"], {k.decode(): v.decode() for k, v in start["headers"]}


@pytest.fixture
def access() -> Access:
    return Access("127.0.0.1")


@pytest.mark.parametrize("path", ["/", "/api/info", "/static/app/boot.js", "/a/b.xsl"])
@pytest.mark.parametrize("method", ["GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS"])
def test_everything_is_refused_without_the_secret(access, path, method):
    assert _request(access, path, method=method)[0] == 401


def test_link_signs_in_and_keeps_the_rest_of_the_address(access):
    status, headers = _request(access, "/cdisc-viewer", f"q=a+b&token={access.token}")
    assert status == 303
    assert headers["location"] == "/cdisc-viewer?q=a+b"  # the secret leaves the URL
    cookie = headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()
    assert _request(access, cookie=cookie.split(";")[0])[0] == 200


def test_link_does_not_redirect_to_another_host(access):
    _, headers = _request(access, "//evil.example/x", f"token={access.token}")
    assert headers["location"] == "/evil.example/x"


def test_wrong_secret(access):
    other = Access("127.0.0.1").token
    assert _request(access, query=f"token={other}")[0] == 401
    assert _request(access, cookie=f"define_session_8765={other}")[0] == 401
    assert _request(access, cookie="define_session_8765=")[0] == 401


def test_token_does_not_authorise_a_write(access):
    assert _request(access, query=f"token={access.token}", method="POST")[0] == 401


def test_cookie_belongs_to_the_port_the_browser_sees(access):
    pair = f"define_session_9000={access.token}"
    assert _request(access, cookie=pair)[0] == 401
    assert _request(access, cookie=pair, host="localhost:9000")[0] == 200


def test_cookies_of_other_local_programs_do_not_interfere(access):
    pair = f'bad[name]="x; {{json: 1}}; define_session_8765={access.token}; z=1'
    assert _request(access, cookie=pair)[0] == 200


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("127.0.0.1:8765", True),
        ("localhost:9000", True),  # SSH tunnel
        ("[::1]:8765", True),
        ("evil.example", False),
        ("evil.example:8765", False),
        ("127.0.0.1.evil.example", False),
        ("localhost.evil.example", False),
        ("", False),
        ("[", False),
    ],
)
def test_foreign_host_names_are_refused(access, host, ok):
    """DNS rebinding: refused even with the secret."""
    port = host.rpartition(":")[2] if ":" in host else "80"
    cookie = f"define_session_{port}={access.token}"
    assert _request(access, host=host, cookie=cookie)[0] == (200 if ok else 403)


def test_browser_page_explains_and_api_answers_json(access):
    _, page = _request(access, accept="text/html,*/*")
    assert page["content-type"].startswith("text/html")
    _, api = _request(access, "/api/info", accept="*/*")
    assert api["content-type"] == "application/json"


def test_link_file_is_private_and_goes_away(access, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    link = access.link("http://127.0.0.1:8765")
    path = access.write_link_file(link)
    assert path.parent == tmp_path
    assert link in path.read_text()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    _request(access, query=f"token={access.token}")
    assert not path.exists()


def _taken() -> socket.socket:
    return bind("127.0.0.1", 0)


def test_default_port_falls_back_to_a_free_one(monkeypatch):
    with _taken() as other:
        port = other.getsockname()[1]
        monkeypatch.setattr(serve_module, "DEFAULT_PORT", port)
        with bind("127.0.0.1", None) as sock:
            assert sock.getsockname()[1] not in (0, port)


def test_requested_port_is_used_or_refused():
    with _taken() as other:
        port = other.getsockname()[1]
        with pytest.raises(PortUnavailableError, match=str(port)):
            bind("127.0.0.1", port)
    with bind("127.0.0.1", port) as sock:
        assert sock.getsockname()[1] == port


@pytest.mark.parametrize(
    ("host", "url"),
    [
        ("127.0.0.1", "http://127.0.0.1:1"),
        ("::1", "http://[::1]:1"),
        ("0.0.0.0", "http://127.0.0.1:1"),
        ("::", "http://[::1]:1"),
        ("myhost", "http://myhost:1"),
    ],
)
def test_base_url(host, url):
    assert base_url(host, 1) == url


def _define(tmp_path: Path, user: str, *args: str) -> tuple[subprocess.Popen, Path]:
    home = tmp_path / user
    tree = home / "tree"
    tree.mkdir(parents=True)
    log = home / "log"
    # BROWSER: a "browser" that only records what it was started with.
    record = "import sys; open(sys.argv[1], 'a').write(sys.argv[2])"
    script = home / "browser.py"
    script.write_text(record)
    env = {
        **os.environ,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "BROWSER": f'"{sys.executable}" "{script}" "{home / "opened"}" %s',
    }
    code = "from defineyaml.cli import main; main()"
    with log.open("w") as out:
        process = subprocess.Popen(
            [sys.executable, "-c", code, "edit", "--source", str(tree), *args],
            stdout=out,
            stderr=out,
            env=env,
        )
    return process, log


def _wait_for(condition, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = condition()
        if found:
            return found
        time.sleep(0.1)
    raise AssertionError("timed out")


def _link(log: Path) -> str:
    return _wait_for(lambda: re.search(r"open (http\S+)", log.read_text()))[1]


@pytest.mark.skipif(sys.platform != "linux", reason="uses $BROWSER and $HOME")
def test_two_users_on_one_machine(tmp_path):
    """The second user gets their own editor, and neither can use the other's."""
    first, first_log = _define(tmp_path, "a", "--port", "0", "--no-open")
    started = [first]
    try:
        first_link = _link(first_log)
        port = first_link.split(":")[2].split("/")[0]

        clash, clash_log = _define(tmp_path, "b", "--port", port)
        started.append(clash)
        assert clash.wait(30) == 1
        assert f"cannot use 127.0.0.1:{port}" in clash_log.read_text()
        assert not (tmp_path / "b" / "opened").exists()  # no browser on a's editor

        second, second_log = _define(tmp_path, "c")
        started.append(second)
        second_link = _link(second_log)
        opened = tmp_path / "c" / "opened"
        shown = _wait_for(lambda: opened.exists() and opened.read_text())
        assert shown.startswith("file://")
        assert "token" not in shown
        assert second_link in Path(shown.removeprefix("file://")).read_text()

        stolen = second_link.split("token=")[1]
        with pytest.raises(urllib.error.HTTPError, match="401"):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info?token={stolen}")
    finally:
        for process in started:
            process.terminate()
            process.wait(30)
    assert not list((tmp_path / "c").glob("define-editor-*"))  # removed on exit
