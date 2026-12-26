"""The settings of one tree, for one user: autosave and version control."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLayout,
    QRadioButton,
    QVBoxLayout,
)

_SWITCHES = {
    "auto_commit": (
        "Commit automatically",
        (
            "Every save, delete or rename becomes one commit with a message that says "
            "what changed."
        ),
    ),
    "auto_pull": (
        "Pull automatically",
        "Fetches other people's commits when the tree opens and after each commit.",
    ),
    "auto_push": (
        "Push automatically",
        "Sends your commits to the server as soon as they are made.",
    ),
}
_SVN_COMMIT = "svn has no local commits: every save goes to the server."
_SVN_PULL = "Updates from the server when the tree opens and after each commit."
_GROUPS = {
    "merge": (
        "When both sides have commits",
        {
            "ff": (
                "Fast-forward only",
                "Pulls only if you have no commits of your own.",
            ),
            "merge": ("Merge", "Combines both lines of history in a merge commit."),
        },
    ),
    "conflicts": (
        "When the same lines changed",
        {
            "ask": ("Ask me", "Shows both versions and waits for your choice."),
            "mine": ("Keep mine", "Your change wins, without asking."),
            "theirs": ("Take theirs", "Their change wins, without asking."),
        },
    ),
}


def _note(text: str) -> QLabel:
    # one line each: wrapped labels inside group boxes are cut off by Qt's layouts
    label = QLabel(text)
    label.setProperty("quiet", True)
    label.setContentsMargins(24, 0, 0, 4)
    return label


class SettingsDialog(QDialog):
    def __init__(self, info: dict, parent=None, *, autosave=False):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        self.available = info["available"]
        self.switches: dict[str, QCheckBox] = {}
        self.choices: dict[str, dict[str, QRadioButton]] = {}
        settings = info["settings"]
        box = QVBoxLayout(self)
        # as big as its text: squeezed to the minimum, Qt cuts the notes in half
        box.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.autosave = QCheckBox("Save automatically")
        self.autosave.setChecked(autosave)
        note = "About a second after each edit. A changed Name waits for Save."
        self.autosave.setAccessibleDescription(note)
        box.addWidget(self.autosave)
        box.addWidget(_note(note))
        box.addSpacing(8)
        status = info["status"]
        if not self.available:
            reason = QLabel(f"Version control not available: {info['reason']}.")
            reason.setWordWrap(True)
            box.addWidget(reason)
            buttons = QDialogButtonBox.StandardButton
            self._buttons(box, buttons.Ok | buttons.Cancel)
            return
        svn = status["system"] == "svn"
        facts = QFormLayout()
        box.addLayout(facts)
        for name, value in (
            ("System", status["system"]),
            ("Branch", status["branch"] or "none"),
            ("Remote", status["remote"] or "none"),
            ("Commits as", status["user"]),
        ):
            label = QLabel(value)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
            facts.addRow(f"{name}:", label)
        box.addSpacing(8)
        for name, (title, note) in _SWITCHES.items():
            if svn and name == "auto_push":
                continue
            if svn:
                note = _SVN_COMMIT if name == "auto_commit" else _SVN_PULL
            check = QCheckBox(title)
            check.setChecked(settings[name])
            check.setAccessibleDescription(note)
            box.addWidget(check)
            box.addWidget(_note(note))
            self.switches[name] = check
        for name, (title, options) in _GROUPS.items():
            if svn and name == "merge":
                continue
            group = QGroupBox(title)
            inner = QVBoxLayout(group)
            inner.setSpacing(2)
            self.choices[name] = {}
            for value, (text, note) in options.items():
                radio = QRadioButton(text)
                radio.setChecked(settings[name] == value)
                radio.setAccessibleDescription(note)
                inner.addWidget(radio)
                inner.addWidget(_note(note))
                self.choices[name][value] = radio
            box.addWidget(group)
        buttons = QDialogButtonBox.StandardButton
        self._buttons(box, buttons.Ok | buttons.Cancel)

    def _buttons(self, box: QVBoxLayout, which) -> None:
        buttons = QDialogButtonBox(which)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def values(self) -> dict:
        """What the dialog shows; settings it doesn't show are left alone."""
        out: dict = {name: box.isChecked() for name, box in self.switches.items()}
        for name, radios in self.choices.items():
            out[name] = next(v for v, r in radios.items() if r.isChecked())
        return out
