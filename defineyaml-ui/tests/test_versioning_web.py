"""Version control through the web editor's API, on real git repositories."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.routing import APIRoute

from defineyaml_editor import config, state
from defineyaml_ui.server import create_app
from defineyaml_ui.vcs_web import NOT_RECORDED, RECORDED

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
EXAMPLE = Path(__file__).resolve().parents[2] / "defineyaml" / "examples" / "define"
METHOD = "name: M\ntype: Computation\ndescription: one\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


class Reply:
    def __init__(self, status: int, headers: dict, body: bytes):
        self.status_code, self.headers, self.body = status, headers, body
        self.is_success = status < 300
        self.text = body.decode()

    def json(self):
        return json.loads(self.body)


class Client:
    """Raw ASGI, as test_server_origin.py: httpx isn't a dependency."""

    def __init__(self, root):
        self.app = create_app(root)

    def __enter__(self):
        self._lifespan = self.app.router.lifespan_context(self.app)
        self._loop = asyncio.new_event_loop()
        self._loop.run_until_complete(self._lifespan.__aenter__())
        return self

    def __exit__(self, *exc):
        self._loop.run_until_complete(self._lifespan.__aexit__(None, None, None))
        self._loop.close()

    def request(self, method, url, body=None, params=None) -> Reply:
        data = b"" if body is None else json.dumps(body).encode()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": url,
            "raw_path": url.encode(),
            "query_string": urlencode(params or {}).encode(),
            "headers": [
                (b"host", b"127.0.0.1"),
                (b"content-type", b"application/json"),
            ],
            "client": ("127.0.0.1", 50000),
            "server": ("127.0.0.1", 8765),
        }
        sent: list[dict] = []
        received = False

        async def receive():
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            received = True
            return {"type": "http.request", "body": data, "more_body": False}

        async def send(message):
            sent.append(message)

        self._loop.run_until_complete(self.app(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        return Reply(
            start["status"],
            {k.decode().lower(): v.decode() for k, v in start["headers"]},
            b"".join(m.get("body", b"") for m in sent[1:]),
        )

    def get(self, url, params=None):
        return self.request("GET", url, params=params)

    def put(self, url, json=None, params=None):
        return self.request("PUT", url, json, params)

    def post(self, url, json=None, params=None):
        return self.request("POST", url, json, params)

    def delete(self, url, params=None):
        return self.request("DELETE", url, params=params)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    (tmp_path / "gitconfig").write_text(
        "[user]\nname=Anna\nemail=a@example.invalid\n"
        "[maintenance]\nauto=false\n"  # else a process of its own, after the commit
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")


def make_repo(folder: Path) -> Path:
    root = folder / "define"
    shutil.copytree(EXAMPLE, root)
    (root / "methods" / "m.yaml").write_text(METHOD)
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "start")
    return root


@pytest.fixture
def root(tmp_path) -> Path:
    return make_repo(tmp_path / "work")


@pytest.fixture
def client(root):
    with Client(root) as client:
        yield client


def switch_on(client, **more):
    r = client.put("/api/vcs/settings", json={"auto_commit": True, **more})
    assert r.status_code == 200, r.text


def said(response) -> dict:
    assert response.status_code == 200, response.text
    return json.loads(response.headers.get("x-vcs", "{}"))


def commits(root) -> int:
    return int(git(root, "rev-list", "--count", "HEAD"))


def method(client, text, **params):
    data = client.get("/api/kinds/methods/items/m").json()["data"]
    data["description"] = text
    return client.put("/api/kinds/methods/items/m", json=data, params=params)


def test_every_writing_route_is_classified():
    seen = set()
    for route in create_app(None).routes:
        if not isinstance(route, APIRoute):
            continue
        for verb in route.methods - {"GET", "HEAD", "OPTIONS"}:
            name = (verb, route.path)
            assert (name in RECORDED) != (name in NOT_RECORDED), name
            assert getattr(route.endpoint, "vcs_recorded", False) == (name in RECORDED)
            seen.add(name)
    assert seen == {*RECORDED, *NOT_RECORDED}  # no stale entries


def test_off_by_default_and_silent(client, root):
    r = method(client, "two")
    assert r.json()["ok"] is True
    assert "x-vcs" not in r.headers
    assert commits(root) == 1
    info = client.get("/api/vcs/status").json()
    assert info["available"]
    assert info["status"]["pending"] == ["methods/m.yaml"]
    assert info["status"]["user"] == "Anna"
    assert (
        client.post("/api/vcs/sync", json={"automatic": True}).json()["result"] is None
    )


def test_one_commit_per_action(client, root):
    switch_on(client)

    def one(response, subject: str):
        before = commits(root)
        commit = said(response)["committed"]
        assert commit["message"].startswith(subject), commit["message"]
        assert commits(root) == before  # already made when the response arrived
        return commit

    start = commits(root)
    one(method(client, "two"), "Edit method m: description")
    new = {"name": "N", "type": "Computation", "description": "new"}
    one(client.put("/api/kinds/methods/items/n", json=new), "Add method n")
    one(
        client.post("/api/kinds/methods/items/n/rename", json={"new_key": "n2"}),
        "Rename method n to n2",
    )
    one(client.delete("/api/kinds/methods/items/n2"), "Delete method n2")
    study = client.get("/api/kinds/study/items/study").json()["data"]
    names = [
        i["name"] for i in client.get("/api/kinds/datasets/items").json() if i["name"]
    ]
    order = list(reversed(study.get("dataset_order") or names))
    one(client.put("/api/datasets/order", json={"order": order}), "Reorder datasets")
    variable = client.get("/api/kinds/datasets/items/adsl").json()["data"]["variables"]
    one(
        client.post(
            "/api/kinds/datasets/items/adsl/rename-variable",
            json={"old": variable[-1]["name"], "new": "ZZNEW"},
        ),
        f"Rename variable {variable[-1]['name']} to ZZNEW in adsl",
    )
    other = next(
        i["key"]
        for i in client.get("/api/kinds/datasets/items").json()
        if i["key"] != "adsl"
    )
    one(
        client.post(
            f"/api/kinds/datasets/items/{other}/copy-variables",
            json={"source_key": "adsl", "variable_names": ["ZZNEW"]},
        ),
        f"Copy 1 variable from adsl to {other}",
    )
    docs = client.get("/api/kinds/documents/items/documents").json()["data"]
    old = docs["documents"][0]["name"]
    one(
        client.post(
            "/api/kinds/documents/rename-entry", json={"old": old, "new": "Renamed"}
        ),
        f"Rename document {old} to Renamed",
    )
    source = {
        "name": "SRCCD",
        "type": "text",
        "terms": [{"code": "A", "decode": "Alpha"}],
    }
    said(client.put("/api/kinds/codelists/items/srccd", json=source))
    target = {"name": "TGT", "type": "text", "terms": [{"code": "Alpha"}]}
    said(client.put("/api/kinds/codelists/items/tgt", json=target))
    link = {"key": "tgt", "source": "srccd"}
    one(
        client.post("/api/codelist-links/link", json=link), "Link codelist tgt to srccd"
    )
    one(
        client.post("/api/codelist-links/unlink", json={"key": "tgt"}),
        "Unlink codelist tgt",
    )
    folder = root / "standards-folder"
    folder.mkdir()
    one(
        client.put("/api/standards/config", json={"folder": "standards-folder"}),
        "Edit standards",
    )
    assert commits(root) == start + 13
    assert not client.get("/api/vcs/status").json()["status"]["pending"]
    # an untouched save and a refused one commit nothing
    assert said(method(client, "two")) == {}
    assert client.delete("/api/kinds/methods/items/nope").status_code == 404
    assert commits(root) == start + 13


def test_autosaves_wait_and_save_commits_them(client, root):
    switch_on(client)
    assert said(method(client, "two", autosave=1)) == {}
    assert said(method(client, "three", autosave=1)) == {}
    assert commits(root) == 1
    # Ctrl+S with nothing further to write
    assert "committed" in said(method(client, "three"))
    assert commits(root) == 2


def test_leaving_the_tree_and_quitting_commit_waiting_autosaves(root, tmp_path):
    other = make_repo(tmp_path / "other")
    with Client(root) as client:
        switch_on(client)
        method(client, "two", autosave=1)
        assert (
            client.post("/api/setup/open", json={"path": str(other)}).status_code == 200
        )
        assert commits(root) == 2
        switch_on(client)
        method(client, "two", autosave=1)
        assert commits(other) == 1
    assert commits(other) == 2


def test_a_failing_hook_does_not_fail_the_save(client, root):
    switch_on(client)
    hook = root.parent / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'nope <b>' >&2\nexit 1\n", newline="\n")
    hook.chmod(0o755)
    r = method(client, "two")
    assert r.json()["ok"] is True
    assert "nope <b>" in said(r)["error"]
    assert "description: two" in (root / "methods" / "m.yaml").read_text()
    assert "nope" in client.get("/api/vcs/status").json()["commit_error"]
    r = client.post("/api/vcs/commit", json={})
    assert r.status_code == 409
    assert "nope" in r.json()["detail"]


@pytest.mark.parametrize("missing_git", [False, True])
def test_without_version_control_nothing_changes(tmp_path, monkeypatch, missing_git):
    if missing_git:
        root = make_repo(tmp_path / "work")
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    else:
        root = tmp_path / "plain" / "define"
        shutil.copytree(EXAMPLE, root)
        (root / "methods" / "m.yaml").write_text(METHOD)
    with Client(root) as client:
        client.put("/api/vcs/settings", json={"auto_commit": True})
        r = method(client, "two")
        assert r.json()["ok"] is True
        assert "x-vcs" not in r.headers
        info = client.get("/api/vcs/status").json()
        assert not info["available"]
        assert info["reason"] == (
            "git is not installed"
            if missing_git
            else "this tree is not under git or svn"
        )
        assert client.get("/api/vcs/history").status_code == 409


def test_no_tree_open():
    with Client(None) as client:
        assert client.get("/api/vcs/status").json()["available"] is False
        assert client.post("/api/vcs/commit", json={}).status_code == 400


def test_history_changes_text_and_restore(client, root):
    switch_on(client)
    method(client, "two")
    client.post("/api/kinds/methods/items/m/rename", json={"new_key": "sub/m2"})
    params = {"kind": "methods", "key": "sub/m2"}
    found = client.get("/api/vcs/history", params=params).json()["commits"]
    assert [c["author"] for c in found] == ["Anna"] * 3
    first, middle = found[-1], found[1]
    assert first["path"] == "methods/m.yaml"
    version = {"path": middle["path"], "rev": middle["rev"]}
    (change,) = client.get("/api/vcs/changes", params=version).json()["changes"]
    assert (change["where"], change["old"], change["new"]) == (
        "description",
        "one",
        "two",
    )
    assert "two" in client.get("/api/vcs/text", params=version).json()["text"]
    assert client.get("/api/vcs/changes", params=params).json()["changes"] == []
    page = client.get("/api/vcs/history", params={"limit": 2, "skip": 2}).json()
    assert [c["message"] for c in page["commits"]] == ["start"]
    r = client.post(
        "/api/vcs/restore", json={**params, "path": first["path"], "rev": first["rev"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["committed"]["message"].startswith("Restore methods/sub/m2 to ")
    assert (root / "methods" / "sub" / "m2.yaml").read_text() == METHOD
    # a tab that loaded it before the restore can't save over it
    stale = {"name": "M", "type": "Computation", "description": "old tab"}
    r = client.put("/api/kinds/methods/items/sub/m2", json=stale, params={"seen": "0"})
    assert r.status_code == 409
    assert r.json()["changed_on_disk"]


@pytest.mark.parametrize(
    ("url", "params", "status"),
    [
        ("text", {"path": "../x.yaml", "rev": "abcd"}, 409),
        ("text", {"path": "/etc/passwd", "rev": "abcd"}, 409),
        ("text", {"path": "methods/m.txt", "rev": "abcd"}, 400),
        ("text", {"path": "methods/m.yaml", "rev": "HEAD; rm"}, 409),
        ("changes", {"kind": "nope", "key": "m"}, 404),
        ("changes", {"kind": "methods", "key": "../../x"}, 404),
        ("history", {"kind": "methods"}, 400),
        ("history", {"limit": 100000}, 422),
    ],
)
def test_bad_input_is_refused(client, url, params, status):
    assert client.get(f"/api/vcs/{url}", params=params).status_code == status


def test_bad_settings_and_choices_are_refused(client):
    assert client.put("/api/vcs/settings", json={"merge": "force"}).status_code == 400
    for body in ({}, {"choices": {"a.yaml": "both"}}, {"choices": ["a.yaml"]}):
        assert client.post("/api/vcs/resolve", json=body).status_code == 400
    assert client.post("/api/vcs/restore", json={"kind": "methods"}).status_code == 400


@pytest.fixture
def pair(tmp_path):
    """The editor's clone and a colleague's, sharing a bare remote."""
    seed = make_repo(tmp_path / "seed").parent
    remote = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(seed), str(remote))
    for name in ("mine", "theirs"):
        git(tmp_path, "clone", "-q", str(remote), str(tmp_path / name))
    return tmp_path / "mine" / "define", tmp_path / "theirs" / "define"


def colleague(theirs: Path, text: str):
    (theirs / "methods" / "m.yaml").write_text(METHOD.replace("one", text))
    git(theirs, "commit", "-qam", f"theirs: {text}")
    git(theirs, "push", "-q")


def test_a_pull_reports_what_changed_and_protects_open_edits(pair):
    mine, theirs = pair
    with Client(mine) as client:
        switch_on(client, auto_pull=True)
        opened = client.get("/api/kinds/methods/items/m")
        seen = opened.json()["seen"]
        colleague(theirs, "theirs")
        r = client.post("/api/vcs/sync", json={"automatic": True}).json()
        assert r["result"]["state"] == "ok"
        assert r["result"]["changed"] == [
            {"path": "methods/m.yaml", "kind": "methods", "key": "m"}
        ]
        data = {**opened.json()["data"], "description": "mine"}
        url = "/api/kinds/methods/items/m"
        refused = client.put(url, json=data, params={"seen": seen})
        assert refused.status_code == 409
        assert "theirs" in (mine / "methods" / "m.yaml").read_text()
        # "Keep mine": saved as of the version now on disk
        now = client.get(url).json()["seen"]
        assert client.put(url, json=data, params={"seen": now}).is_success
        assert "mine" in (mine / "methods" / "m.yaml").read_text()


def test_two_tabs_cannot_save_over_each_other(tmp_path):
    """No version control needed. A rewrite that changes no value is no change."""
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    url = "/api/kinds/codelists/items/sex"
    with Client(root) as client:
        opened = client.get(url).json()
        first, second = ({**opened["data"], "label": x} for x in ("one", "two"))
        file = root / "codelists" / "sex.yaml"
        file.write_text("# reformatted\n" + file.read_text(encoding="utf-8"))
        saved = client.put(url, json=first, params={"seen": opened["seen"]})
        assert saved.is_success
        assert client.get(url).json()["seen"] == saved.json()["seen"]
        for call in (
            lambda seen: client.put(url, json=second, params={"seen": seen}),
            lambda seen: client.delete(url, params={"seen": seen}),
        ):
            assert call(opened["seen"]).status_code == 409
            assert client.get(url).json()["data"]["label"] == "one"
        again = client.put(url, json=second, params={"seen": saved.json()["seen"]})
        assert again.is_success
        # a new object doesn't replace one somebody just made under that name
        assert client.put(url, json=first, params={"seen": ""}).status_code == 409
        new = "/api/kinds/codelists/items/brand_new"
        assert client.put(new, json=first, params={"seen": ""}).is_success


def test_rename_value(tmp_path):
    root = tmp_path / "define"
    shutil.copytree(EXAMPLE, root)
    url = "/api/kinds/valuelists/items/adlb__aval"
    with Client(root) as client:
        old = client.get(url).json()["data"]["entries"][0]["name"]
        body = {"old": old, "new": "ALANINE"}
        assert client.post(f"{url}/rename-value", json=body).is_success
        assert client.get(url).json()["data"]["entries"][0]["name"] == "ALANINE"
        assert client.post(f"{url}/rename-value", json=body).status_code == 400


def test_conflicts_are_listed_and_resolved(pair):
    mine, theirs = pair
    with Client(mine) as client:
        switch_on(client, merge="merge")
        method(client, "mine")
        colleague(theirs, "theirs")
        r = client.post("/api/vcs/sync", json={"automatic": False}).json()["result"]
        assert r["state"] == "conflicts"
        (conflict,) = r["conflicts"]
        assert (conflict["kind"], conflict["key"]) == ("methods", "m")
        assert conflict["theirs_by"]["author"] == "Anna"
        assert conflict["mine_changes"][0]["new"] == "mine"
        assert conflict["theirs_changes"][0]["new"] == "theirs"
        choices = {conflict["path"]: "theirs"}
        r = client.post("/api/vcs/resolve", json={"choices": choices}).json()["result"]
        assert r["state"] == "ok", r["message"]
        assert "theirs" in (mine / "methods" / "m.yaml").read_text()


@pytest.mark.skipif(not shutil.which("svnadmin"), reason="svn not installed")
def test_svn_working_copy(tmp_path):
    def svn(*args: str):
        subprocess.run(args, check=True, capture_output=True)

    repo, wc = tmp_path / "repo", tmp_path / "wc"
    svn("svnadmin", "create", str(repo))
    seed = tmp_path / "seed"
    shutil.copytree(EXAMPLE, seed / "define")
    (seed / "define" / "methods" / "m.yaml").write_text(METHOD)
    svn("svn", "import", "-q", "-m", "start", str(seed), repo.as_uri())
    svn("svn", "checkout", "-q", repo.as_uri(), str(wc))
    with Client(wc / "define") as client:
        switch_on(client)
        assert client.get("/api/vcs/status").json()["status"]["system"] == "svn"
        assert said(method(client, "two"))["committed"]["message"].startswith(
            "Edit method m"
        )
        params = {"kind": "methods", "key": "m"}
        newest, _ = client.get("/api/vcs/history", params).json()["commits"]
        version = {"path": newest["path"], "rev": newest["rev"]}
        (change,) = client.get("/api/vcs/changes", version).json()["changes"]
        assert (change["old"], change["new"]) == ("one", "two")


def test_files_of_a_commit_and_restoring_a_deleted_object(client, root):
    switch_on(client)
    assert client.delete("/api/kinds/methods/items/m").status_code == 200
    rev = client.get("/api/vcs/history").json()["commits"][0]["rev"]
    (found,) = client.get("/api/vcs/files", params={"rev": rev}).json()["files"]
    assert (found["what"], found["key"], found["exists"]) == ("deleted", "m", False)

    body = {"deleted": True, "path": found["path"], "rev": rev}
    done = client.post("/api/vcs/restore", json=body)
    assert done.json()["committed"], done.text

    assert (root / "methods/m.yaml").is_file()
    assert client.post("/api/vcs/restore", json=body).status_code == 400
    assert client.get("/api/vcs/files", params={"rev": "HEAD"}).status_code == 409
