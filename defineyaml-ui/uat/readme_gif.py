"""The README's editor GIF: a slideshow of real screens over the example tree.

    uv run --with playwright python -I defineyaml-ui/uat/readme_gif.py

Writes defineyaml-ui/docs/editor.gif. Needs ffmpeg and the UAT's Chromium (README.md here).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves it out
from lib import CHROMIUM, REPO, Server

OUTPUT = REPO / "defineyaml-ui" / "docs" / "editor.gif"
SHOWN_PATH = "~/studies/proto-001/define"  # not the temporary folder's
SECONDS = 2.5
METHOD = "adsl/trtsdt"
PAGES = ("/#/", "/#/datasets/adsl", "/#/methods/adsl/trtsdt")
PAGES += ("/#/analysis_results/t14-2-1", "/#/datasets/adlb")


def capture(page, base: str, out: Path) -> None:
    page.route(
        "**/api/info",
        lambda route: route.fulfill(
            content_type="application/json", body=json.dumps({"source": SHOWN_PATH})
        ),
    )

    def shoot(index: int) -> None:
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out / f"{index}.png"))

    for index, path in enumerate(PAGES):
        page.goto("about:blank")
        page.goto(base + path)
        if index == 0:
            page.get_by_text(SHOWN_PATH).first.wait_for()
        if index == len(PAGES) - 1:  # the dialog over the last page
            page.locator("#sidebar-actions").get_by_text("Check define.xml").click()
            page.get_by_text("is valid against the Define-XML").wait_for()
        shoot(index)
    page.goto("about:blank")
    page.goto(base + f"/#/methods/{METHOD}")
    page.click("#history-button")
    page.locator(".vcs-changes").wait_for()
    shoot(len(PAGES))
    page.goto(base + "/api/render/html")
    shoot(len(PAGES) + 1)


def commit_history(repo: Path) -> None:
    """Three people's commits, for the History dialog."""

    def git(*args: str, who: str = "", when: str = "") -> None:
        env = {"PATH": os.environ["PATH"], "HOME": str(repo / "home")}
        env |= {f"GIT_{x}_NAME": who for x in ("AUTHOR", "COMMITTER")}
        env |= {f"GIT_{x}_EMAIL": "x@example.invalid" for x in ("AUTHOR", "COMMITTER")}
        env |= {f"GIT_{x}_DATE": when for x in ("AUTHOR", "COMMITTER")}
        subprocess.run(["git", *args], cwd=repo, env=env, check=True)

    def commit(who: str, when: str, message: str) -> None:
        git("add", "define")
        git("commit", "-qm", message, who=who, when=when)

    git("init", "-qb", "main")
    file = repo / "define" / "methods" / f"{METHOD}.yaml"
    final = file.read_text(encoding="utf-8")
    name = next(x for x in final.splitlines() if x.startswith("name:"))
    kind = next(x for x in final.splitlines() if x.startswith("type:"))
    draft = final.replace(kind, "type: Imputation")
    file.write_text(draft.replace(name, "name: TRTSDT"), encoding="utf-8")
    commit("Anna Meyer", "2026-11-02T09:14:00", "Import the study define")
    file.write_text(draft, encoding="utf-8")
    commit("Jonas Weber", "2026-11-19T16:42:00", f"Edit method {METHOD}: name")
    file.write_text(final, encoding="utf-8")
    commit("Priya Nair", "2026-12-04T17:58:00", f"Edit method {METHOD}: type")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        work = Path(tmp)
        (work / "home").mkdir()
        shutil.copytree(REPO / "defineyaml" / "examples" / "define", work / "define")
        commit_history(work)
        browser = playwright.chromium.launch(executable_path=CHROMIUM or None)
        server = Server(work, work / "home", 8841, work / "define")
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 720})
            if hasattr(server, "sign_in"):
                server.sign_in(context)
            capture(context.new_page(), server.base, work)
        finally:
            server.stop()
            browser.close()
        OUTPUT.parent.mkdir(exist_ok=True)
        # One palette for all frames; no dithering, which would blur text.
        filters = (
            "split[a][b];[a]palettegen=max_colors=96:stats_mode=full[p];"
            "[b][p]paletteuse=dither=none"
        )
        source = ["-framerate", str(1 / SECONDS), "-i", str(work / "%d.png")]
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", *source, "-vf", filters, str(OUTPUT)],
            check=True,
        )
    print(f"{OUTPUT.relative_to(REPO)}: {OUTPUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
