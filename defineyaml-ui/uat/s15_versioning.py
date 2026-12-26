"""Version control: the status line, settings, commits, history and restore, a pull over
unsaved edits, conflicts, a failing hook. A bare remote and a colleague's clone next to
the tree; no network. Also writes light and dark screenshots to <area>/shots."""

import shutil
import subprocess

from lib import expect


def run(s):
    pg = s.pg
    work = s.out
    remote, theirs = work / "remote.git", work / "theirs"
    shots = work / "shots"
    shots.mkdir(exist_ok=True)
    for folder in (remote, theirs):
        shutil.rmtree(folder, ignore_errors=True)
    (s.fx["home"] / ".gitconfig").write_text(
        "[user]\nname=Anna Analyst\nemail=anna@example.invalid\n"
    )
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(s.fx["home"]),
        "GIT_CONFIG_NOSYSTEM": "1",
    }

    def git(cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
        ).stdout

    def count():
        return int(git(s.tree, "rev-list", "--count", "HEAD"))

    def shot(name):
        for scheme in ("light", "dark"):
            pg.emulate_media(color_scheme=scheme)
            pg.wait_for_timeout(200)
            pg.screenshot(path=str(shots / f"{name}-{scheme}.png"))
        pg.emulate_media(color_scheme="light")

    def status_line():
        return pg.locator("#vcs-status summary").inner_text()

    def menu(item):
        pg.click("#vcs-status summary")
        pg.click(f"#vcs-status .menu-list button:has-text('{item}')")
        pg.wait_for_timeout(900)

    def edit_label(text):
        pg.wait_for_selector(".field-row")
        s.field("Label").fill(text)

    def colleague(text):
        git(theirs, "pull", "-q")
        path = theirs / "codelists/sex.yaml"
        lines = [
            f"label: {text}" if line.startswith("label:") else line
            for line in path.read_text().splitlines()
        ]
        path.write_text("\n".join(lines) + "\n")
        git(theirs, "commit", "-qam", f"Edit codelist SEX: {text}")
        git(theirs, "push", "-q")

    @s.case(
        "V-01", "Not under version control: nothing shown; settings say why", "status"
    )
    def _(ev):
        s.open("codelists", "sex")
        expect(not pg.locator("#vcs-status").is_visible(), "no status line")
        expect(not pg.locator("#history-button").is_visible(), "no History button")
        s.go("")
        pg.click("button:has-text('Version control…')")
        pg.wait_for_timeout(900)
        text = s.modal().inner_text()
        ev.append(text)
        expect("this tree is not under git or svn" in text, "says why")

    git(s.tree, "init", "-q", "-b", "main")
    git(s.tree, "add", "-A")
    git(s.tree, "commit", "-qm", "First version of the define tree")
    git(work, "clone", "-q", "--bare", str(s.tree), str(remote))
    git(s.tree, "remote", "add", "origin", str(remote))
    git(s.tree, "fetch", "-q", "origin")
    git(s.tree, "branch", "-q", "-u", "origin/main")
    git(work, "clone", "-q", str(remote), str(theirs))

    @s.case("V-02", "Status line and settings: all off at first", "settings")
    def _(ev):
        s.open("codelists", "sex")
        expect("main" in status_line(), "branch shown")
        menu("Version control settings")
        boxes = s.modal().locator("input[type=checkbox]")
        expect(boxes.count() == 3, "three switches")
        expect(not any(b.is_checked() for b in boxes.all()), "all off")
        expect("Anna Analyst" in s.modal().inner_text(), "name commits are made under")
        shot("settings")
        s.modal().locator("#vcs-auto_commit").check()
        pg.wait_for_timeout(900)
        s.modal().locator("#vcs-auto_push").check()
        pg.wait_for_timeout(1200)
        s.modal().locator("input[value=merge]").check()
        pg.wait_for_timeout(600)

    @s.case("V-03", "A save is one commit, said briefly, and pushed", "commit")
    def _(ev):
        s.open("codelists", "sex")
        before = count()
        edit_label("Sex of the subject")
        s.save(2500)
        ev.append(s.status())
        expect("Committed" in s.status(), "commit reported")
        expect(count() == before + 1, "one commit")
        expect(
            "Sex of the subject" in git(remote, "show", "main:codelists/sex.yaml"),
            "pushed",
        )

    @s.case("V-04", "Autosaves wait; Ctrl+S commits them", "commit")
    def _(ev):
        s.open("codelists", "sex")
        before = count()
        pg.click("label.toggle:has-text('Autosave')")
        edit_label("Sex, autosaved")
        pg.wait_for_timeout(2500)
        expect("Sex, autosaved" in s.file("codelists/sex.yaml"), "saved")
        expect(count() == before, "not committed yet")
        ev.append(status_line())
        expect("1 uncommitted" in status_line(), "shows as uncommitted")
        s.save(2500)
        pg.click("label.toggle:has-text('Autosave')")
        pg.wait_for_timeout(500)
        expect(count() == before + 1, "committed once")

    @s.case("V-05", "History: who, when, what; full YAML; restore", "history")
    def _(ev):
        s.open("codelists", "sex")
        pg.click("#history-button")
        pg.wait_for_selector(".vcs-changes")
        rows = s.modal().locator(".vcs-row")
        ev.append(f"rows: {[r.inner_text() for r in rows.all()]}")
        expect(rows.count() == 3, "three versions")
        expect("Anna Analyst" in rows.first.inner_text(), "author")
        table = s.modal().locator(".vcs-changes").inner_text()
        expect("Sex, autosaved" in table and "label" in table, "where / before / after")
        shot("history")
        s.modal().locator(".vcs-yaml summary:has-text('Full YAML')").click()
        pg.wait_for_timeout(700)
        expect("terms:" in s.modal().locator(".vcs-yaml pre").last.inner_text(), "yaml")
        rows.last.click()
        pg.wait_for_timeout(900)
        s.modal().locator("button:has-text('Restore this version')").click()
        pg.wait_for_timeout(500)
        s.modal_click("Restore", 3000)
        expect("autosaved" not in s.file("codelists/sex.yaml"), "restored on disk")
        expect("Sex, autosaved" not in s.field("Label").input_value(), "form reloaded")

    @s.case("V-06", "History is refused restore with unsaved edits", "history")
    def _(ev):
        s.open("codelists", "sex")
        edit_label("not saved")
        pg.click("#history-button")
        pg.wait_for_selector(".vcs-row")
        pg.wait_for_timeout(900)
        s.modal().locator(".vcs-row").last.click()
        pg.wait_for_timeout(600)
        s.modal().locator("button:has-text('Restore this version')").click()
        pg.wait_for_timeout(500)
        expect("unsaved edits" in s.modal().inner_text(), "refused")

    @s.case("V-07", "A pull refreshes an open object without edits", "sync")
    def _(ev):
        s.open("codelists", "sex")
        colleague("Sex from a colleague")
        menu("Sync now")
        pg.wait_for_timeout(1500)
        expect(s.field("Label").input_value() == "Sex from a colleague", "reloaded")
        ev.append(s.status())

    @s.case("V-08", "A pull never saves over unsaved edits: Reload / Keep mine", "sync")
    def _(ev):
        s.open("codelists", "sex")
        edit_label("my unsaved words")
        colleague("their new words")
        menu("Sync now")
        pg.wait_for_timeout(1500)
        expect(pg.locator(".disk-bar").is_visible(), "bar shown")
        expect(s.field("Label").input_value() == "my unsaved words", "edits kept")
        shot("disk-bar")
        s.save(900)
        expect("their new words" in s.file("codelists/sex.yaml"), "not saved over")
        pg.click(".disk-bar button:has-text('Keep mine')")
        pg.wait_for_timeout(700)
        s.save(2500)
        expect("my unsaved words" in s.file("codelists/sex.yaml"), "saved after choice")

    @s.case("V-09", "Conflicts: both sides shown; nothing until Apply", "conflicts")
    def _(ev):
        s.open("codelists", "sex")
        colleague("theirs in conflict")
        # offline for the automatic push, so both sides end up with a commit
        git(s.tree, "remote", "set-url", "origin", str(work / "gone.git"))
        edit_label("mine in conflict")
        s.save(2500)
        git(s.tree, "remote", "set-url", "origin", str(remote))
        menu("Sync now")
        pg.wait_for_selector(".vcs-conflicts")
        text = s.modal().inner_text()
        ev.append(text)
        expect(
            "mine in conflict" in text and "theirs in conflict" in text, "both sides"
        )
        expect(s.modal().locator("button.primary").is_disabled(), "Apply waits")
        shot("conflicts")
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        expect("mine in conflict" in s.file("codelists/sex.yaml"), "Cancel: unchanged")
        expect("conflicts" in status_line(), "marked in the status line")
        menu("Resolve conflicts")
        s.modal().locator("button:has-text('All theirs')").click()
        s.modal_click("Apply", 3000)
        expect("theirs in conflict" in s.file("codelists/sex.yaml"), "theirs taken")
        expect(s.field("Label").input_value() == "theirs in conflict", "form reloaded")

    @s.case("V-10", "Status menu and tree history", "status")
    def _(ev):
        s.open("codelists", "sex")
        pg.click("#vcs-status summary")
        pg.wait_for_timeout(300)
        shot("status-menu")
        pg.keyboard.press("Escape")
        menu("History of the tree")
        pg.wait_for_selector(".vcs-row")
        pg.wait_for_timeout(900)
        expect(s.modal().locator(".vcs-row").count() > 5, "the commits")
        s.modal().locator(".vcs-row:has-text('SEX: label')").first.click()
        pg.wait_for_timeout(400)
        expect("Edited-by" in s.modal().locator(".vcs-body").inner_text(), "body")
        shot("tree-history")

    @s.case("V-11", "A failing hook: saved, and the commit's error shown", "commit")
    def _(ev):
        hook = s.tree / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\necho 'the hook says no <b>x</b>' >&2\nexit 1\n")
        hook.chmod(0o755)
        s.open("codelists", "sex")
        edit_label("saved despite the hook")
        s.save(2500)
        ev.append(s.status())
        expect("saved despite the hook" in s.file("codelists/sex.yaml"), "saved")
        expect("Saved." in s.status(), "reported as saved")
        expect("the hook says no <b>x</b>" in s.status(), "error shown, as text")
        shot("hook-error")
        hook.unlink()

    @s.case("V-12", "A commit lists its files; a deleted object is restored", "history")
    def _(ev):
        git(s.tree, "commit", "-qam", "Keep what the hook refused")
        git(s.tree, "push", "-q")
        git(theirs, "pull", "-q")
        path = min((theirs / "comments").rglob("*.yaml"))
        relative = path.relative_to(theirs).as_posix()
        data = path.read_text()
        git(theirs, "rm", "-q", relative)
        git(theirs, "commit", "-qm", "Delete a comment")
        git(theirs, "push", "-q")
        s.open("codelists", "sex")
        menu("Sync now")
        pg.wait_for_timeout(1500)
        expect(not (s.tree / relative).exists(), "deleted by the pull")
        menu("History of the tree")
        pg.wait_for_selector(".vcs-files")
        s.modal().locator(".vcs-row:has-text('Delete a comment')").click()
        pg.wait_for_selector(".vcs-files button:has-text('Restore')")
        ev.append(s.modal().locator(".vcs-files").inner_text())
        shot("tree-files")
        s.modal().locator(".vcs-files button:has-text('Restore')").click()
        pg.wait_for_timeout(500)
        expect(not (s.tree / relative).exists(), "asks first")
        s.modal_click("Restore", 3000)
        expect(s.file(relative) == data, "restored byte for byte")
        ev.append(s.status())
        menu("History of the tree")
        pg.wait_for_selector(".vcs-files button:has-text('History')")
        s.modal().locator(".vcs-files button:has-text('History')").first.click()
        pg.wait_for_selector(".vcs-changes")
        expect("History of" in s.modal().inner_text(), "the object's own history")
