"""Help, About and Preferences. The texts are in defineyaml_editor.manual, shared with the
web editor; in the "My manager is watching" theme they come without the jokes.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QTabBar,
    QTextBrowser,
    QVBoxLayout,
)

from defineyaml.html_render import (
    DEFAULT_STYLESHEET,
    available_stylesheets,
    stylesheet_label,
)
from defineyaml_editor import preferences
from defineyaml_editor.manual import manual

from . import effects
from .cards import Hero
from .helper_strip import helpers_on
from .theme import TITLES, theme


def _entry(title: str, fact: str, joke: str = "") -> str:
    # A URL stands alone in the text or is followed by a space or a comma
    words = [
        f'<a href="{escape(w.rstrip(","))}">{escape(w.rstrip(","))}</a>'
        + ("," if w.endswith(",") else "")
        if w.startswith("https://")
        else escape(w)
        for w in fact.split(" ")
    ]
    text = f"<p><b>{escape(title)}</b><br>{' '.join(words)}"
    if joke:
        colour = theme.colours.dim if theme.colours else "gray"
        text += f'<br><i style="color:{colour}">{escape(joke)}</i>'
    return text + "</p>"


def _entries(entries: Sequence[dict]) -> str:
    return "".join(_entry(e["title"], e["fact"], e["joke"]) for e in entries)


class _Dialog(QDialog):
    """Rebuilt when the theme changes, and the boss key works in it: a window over the
    main one is exactly when it is needed."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.box = QVBoxLayout(self)
        QShortcut(QKeySequence("Ctrl+B"), self, theme.toggle_manager)
        theme.changed.connect(self._themed)
        self.finished.connect(
            self.deleteLater
        )  # or every later theme change redraws it

    def _themed(self, *_) -> None:
        self.refresh()

    def refresh(self) -> None:
        raise NotImplementedError

    def browser(self, name: str) -> QTextBrowser:
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setAccessibleName(name)
        view.document().setDocumentMargin(14)
        return view

    def close_button(self) -> QDialogButtonBox:
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        return buttons


class HelpDialog(_Dialog):
    def __init__(self, shortcuts: Sequence[tuple[str, str]], parent=None):
        super().__init__("Help", parent)
        self.shortcuts = shortcuts
        self.resize(780, 640)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setAccessibleName("Help topics")
        self.text = self.browser("Help")
        self.box.addWidget(self.tabs)
        self.box.addWidget(self.text, 1)
        self.box.addWidget(self.close_button())
        self.tabs.currentChanged.connect(self._show)
        self.refresh()
        self.tabs.setFocus()

    def refresh(self) -> None:
        self.sections = manual("desktop", plain=not theme.fun)["sections"]
        titles = [f"{s['face']} {s['title']}".strip() for s in self.sections]
        titles.append("⌨️ Shortcuts" if theme.fun else "Shortcuts")
        self.tabs.blockSignals(True)
        for n, title in enumerate(titles):
            if n < self.tabs.count():
                self.tabs.setTabText(n, title)
            else:
                self.tabs.addTab(title)
        self.tabs.blockSignals(False)
        self._show(self.tabs.currentIndex())

    def _show(self, index: int) -> None:
        if index < len(self.sections):
            section = self.sections[index]
            lead = f"<p><i>{escape(section['joke'])}</i></p>" if section["joke"] else ""
            self.text.setHtml(lead + _entries(section["entries"]))
            return
        rows = "".join(
            f'<tr><td><b>{escape(keys)}</b></td><td style="padding-left:24px">'
            f"{escape(what)}</td></tr>"
            for keys, what in self.shortcuts
        )
        self.text.setHtml(f'<table cellpadding="4">{rows}</table>')


class AboutDialog(_Dialog):
    def __init__(self, parent=None):
        super().__init__("About DefineYAML", parent)
        self.resize(760, 720)
        self.hero = Hero("🦡🦝", "DefineYAML")
        self.box.addWidget(self.hero)
        self.version = QLabel()
        self.version.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.box.addWidget(self.version)
        self.joke_box = QFrame()
        self.joke_box.setObjectName("joke")
        row = QHBoxLayout(self.joke_box)
        row.setContentsMargins(16, 12, 16, 12)
        self.joke_face = QLabel()
        self.joke_face.setObjectName("helperFace")
        self.joke = QLabel()
        self.joke.setObjectName("jokeText")
        self.joke.setWordWrap(True)
        self.joke.setMinimumHeight(66)  # three lines: the dialog doesn't jump
        row.addWidget(self.joke_face)
        row.addWidget(self.joke, 1)
        self.box.addWidget(self.joke_box)
        self.text = self.browser("About DefineYAML")
        self.box.addWidget(self.text, 1)
        buttons = self.close_button()
        self.another = QPushButton("Another one")
        self.release = QPushButton()
        for button, slot in (
            (self.another, self.tell),
            (self.release, self.release_raccoons),
        ):
            button.clicked.connect(lambda _=False, s=slot: s())
            button.setAutoDefault(False)
            buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
        self.box.addWidget(buttons)
        self.left: list[dict] = []
        self.refresh()

    def refresh(self) -> None:
        self.about = about = manual("desktop", plain=not theme.fun)["about"]
        self.left = []
        self.version.setText(f"Version {about['version']}")
        self.hero.face.setVisible(theme.fun)
        self.hero.line.setVisible(theme.fun)
        for widget in (self.joke_box, self.another, self.release):
            widget.setVisible(theme.fun)
        self.release.setText(about["rain_button"])
        text = _entries(about["facts"])
        if theme.fun:
            self.hero.line.setText(random.choice(about["taglines"]))
            self.tell()
            text += "<h3>The staff</h3>" + "".join(
                _entry(f"{s['face']} {s['name']}, {s['role']}", s["note"])
                for s in about["staff"]
            )
        else:
            self.joke.clear()
            self.joke_face.clear()
        self.text.setHtml(text)

    def tell(self) -> None:
        """Every joke once before any comes back."""
        if not self.left:
            self.left = random.sample(self.about["jokes"], len(self.about["jokes"]))
        joke = self.left.pop()
        self.joke_face.setText(joke["face"])
        self.joke.setText(joke["text"])

    def release_raccoons(self) -> None:
        if effects.rain(self, "🦝🦝🦡") is None:
            self.joke_face.setText("🦝")
            self.joke.setText(self.about["rain_off"])


class PreferencesDialog(QDialog):
    """For this user on this machine. What belongs to one tree is in its Settings."""

    def __init__(self, parent=None, *, tree_open: bool):
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.wants_tree_settings = False
        box = QVBoxLayout(self)
        # as big as its text: squeezed to the minimum, Qt cuts wrapped labels in half
        box.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        form = QFormLayout()
        box.addLayout(form)
        self.theme = QComboBox()
        for name, title in TITLES.items():
            self.theme.addItem(title if theme.fun else title.split(" ", 1)[1], name)
        self.theme.setCurrentIndex(self.theme.findData(theme.name))
        form.addRow("&Look:", self.theme)
        self.stylesheet = QComboBox()
        for name in available_stylesheets():
            default = " (default)" if name == DEFAULT_STYLESHEET else ""
            self.stylesheet.addItem(stylesheet_label(name) + default, name)
        self.stylesheet.setCurrentIndex(
            self.stylesheet.findData(preferences.get()["stylesheet"])
        )
        form.addRow("&define.html stylesheet:", self.stylesheet)
        self.animations = QCheckBox("&Animations")
        self.animations.setChecked(effects.animations())
        self.helpers = QCheckBox("&Badger and raccoon tips")
        self.helpers.setChecked(helpers_on())
        form.addRow("", self.animations)
        form.addRow("", self.helpers)
        note = QLabel("The stylesheet is shared with the web editor.")
        note.setProperty("quiet", True)
        form.addRow("", note)
        kinds = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(kinds.Ok | kinds.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.tree_settings = QPushButton("OK, and settings of this &tree...")
        self.tree_settings.setToolTip("Autosave and version control")
        self.tree_settings.setAutoDefault(False)
        self.tree_settings.clicked.connect(self._tree_settings)
        buttons.addButton(self.tree_settings, QDialogButtonBox.ButtonRole.ActionRole)
        self.tree_settings.setVisible(tree_open)  # after adding, which shows it
        box.addWidget(buttons)

    def _tree_settings(self) -> None:
        self.wants_tree_settings = True
        self.accept()
