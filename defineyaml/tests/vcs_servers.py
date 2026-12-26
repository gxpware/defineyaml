"""Real git/svn servers on 127.0.0.1 for test_vcs_remotes.py: throwaway keys and
passwords, random ports, stopped by the process that started them."""

from __future__ import annotations

import base64
import getpass
import os
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def serving(argv: list, port: int):
    process = subprocess.Popen(
        argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        for _ in range(200):
            if process.poll() is not None:
                raise RuntimeError(f"{argv[0]} did not start")
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        yield
    finally:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()


def keygen(path: Path) -> Path:
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)], check=True
    )
    return path


class Ssh:
    """An sshd with its own host key that lets one throwaway key in."""

    def __init__(self, folder: Path, port: int):
        self.folder, self.port = folder, port
        self.user = getpass.getuser()
        self.key = keygen(folder / "user_key")
        self.other_key = keygen(folder / "other_key")
        host = keygen(folder / "host_key")
        kind, public = host.with_suffix(".pub").read_text().split()[:2]
        self.known = folder / "known_hosts"
        self.known.write_text(f"[127.0.0.1]:{port} {kind} {public}\n")
        shutil.copy(self.key.with_suffix(".pub"), folder / "authorized_keys")
        (folder / "home").mkdir()
        self.config = folder / "sshd_config"
        self.config.write_text(
            f"Port {port}\nListenAddress 127.0.0.1\nHostKey {host}\n"
            f"AuthorizedKeysFile {folder / 'authorized_keys'}\nStrictModes no\n"
            "PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
            "UsePAM no\nPidFile none\n"
            f"SetEnv HOME={folder / 'home'} GIT_CONFIG_NOSYSTEM=1\n"
        )

    def command(self, key: Path | None = None, known: Path | None = None) -> str:
        """For GIT_SSH_COMMAND: nothing of the user's ssh setup is read."""
        return (
            f"ssh -F none -i {key or self.key} -oIdentitiesOnly=yes -oBatchMode=yes"
            f" -oIdentityAgent=none -oUserKnownHostsFile={known or self.known}"
            " -oGlobalKnownHostsFile=/dev/null"
        )

    def url(self, repo: Path) -> str:
        return f"ssh://{self.user}@127.0.0.1:{self.port}{repo}"

    def serve(self):
        return serving(
            [shutil.which("sshd"), "-D", "-e", "-f", str(self.config)], self.port
        )


class _GitHttp(BaseHTTPRequestHandler):
    root: Path
    login: str

    def log_message(self, *args):
        pass

    def do_GET(self):
        self._serve()

    def do_POST(self):
        self._serve()

    def _serve(self):
        wanted = "Basic " + base64.b64encode(self.login.encode()).decode()
        body = b""
        if "chunked" in self.headers.get("Transfer-Encoding", ""):
            while size := int(self.rfile.readline().split(b";")[0], 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers.get("Authorization") != wanted:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="git"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path, _, query = self.path.partition("?")
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": str(self.root),
            "GIT_HTTP_EXPORT_ALL": "1",
            "REMOTE_USER": "anna",
            "REQUEST_METHOD": self.command,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
            "GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
        }
        out = subprocess.run(
            ["git", "http-backend"],
            input=body,
            env=env,
            capture_output=True,
            check=True,
        ).stdout
        head, _, data = out.partition(b"\r\n\r\n")
        lines = [line.decode().split(": ", 1) for line in head.split(b"\r\n")]
        status = next((v for k, v in lines if k == "Status"), "200 OK")
        self.send_response(int(status.split()[0]))
        for name, value in lines:
            if name != "Status":
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def git_http(root: Path, login: str):
    """`root`'s repositories over http with basic auth; yields the base URL."""
    handler = type("Handler", (_GitHttp,), {"root": root, "login": login})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def svnserve(root: Path, users: dict[str, str]):
    """Every repository under `root`, logins required; yields the base URL."""
    for repo in root.iterdir():
        conf = repo / "conf"
        (conf / "svnserve.conf").write_text(
            "[general]\nanon-access = none\nauth-access = write\npassword-db = passwd\n"
        )
        (conf / "passwd").write_text(
            "[users]\n" + "".join(f"{u} = {p}\n" for u, p in users.items())
        )
    port = free_port()
    argv = ["svnserve", "-d", "--foreground", "-r", str(root)]
    argv += ["--listen-host", "127.0.0.1", "--listen-port", str(port)]
    with serving(argv, port):
        yield f"svn://127.0.0.1:{port}"
