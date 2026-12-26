"""The main window for tests. Not in conftest.py: two test folders have one, and
`import conftest` finds whichever was loaded first."""

from pathlib import Path

from defineyaml_qt.mainwindow import MainWindow


class Window(MainWindow):
    """Dialogs answer from `answers`; an unexpected one fails the test."""

    def __init__(self):
        self.answers: dict[str, list] = {}
        self.asked: list[tuple[str, str]] = []
        self.opened: list[Path] = []
        super().__init__()

    def _answer(self, kind: str, text: str):
        self.asked.append((kind, text))
        assert self.answers.get(kind), f"unexpected {kind}: {text}"
        return self.answers[kind].pop(0)

    def ask_save_changes(self, names):
        return self._answer("save_changes", ", ".join(names))

    def ask_conflict(self, message):
        return self._answer("conflict", message)

    def confirm(self, title, text):
        return self._answer("confirm", text)

    def ask_text(self, title, label, text=""):
        return self._answer("text", label)

    def show_error(self, title, text):
        self._answer("error", f"{title}: {text}")

    def show_note(self, title, text):
        self.asked.append(("note", f"{title}: {text}"))

    def show_report(self, report):
        self.asked.append(("report", report))

    def open_url(self, path):
        self.opened.append(path)
