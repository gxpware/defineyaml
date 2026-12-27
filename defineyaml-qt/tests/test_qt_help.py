"""Help, About and Preferences."""

from __future__ import annotations

import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from defineyaml_editor import preferences
from defineyaml_qt import checks, effects
from defineyaml_qt.help_dialogs import AboutDialog, HelpDialog, PreferencesDialog
from defineyaml_qt.helper_strip import helpers_on
from defineyaml_qt.theme import DUMPSTER, MANAGER, ROADKILL, theme

EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u231a-\u23ff]")


@pytest.fixture(autouse=True)
def _dark(qapp):
    theme.use(DUMPSTER)
    yield
    theme.use(DUMPSTER)


def shown(dialog) -> str:
    texts = [w.text() for w in dialog.findChildren(QLabel) if w.isVisible()]
    texts += [b.text() for b in dialog.findChildren(QPushButton) if b.isVisible()]
    if isinstance(dialog, HelpDialog):
        for n in range(dialog.tabs.count()):
            dialog.tabs.setCurrentIndex(n)
            texts += [dialog.tabs.tabText(n), dialog.text.toPlainText()]
    else:
        texts.append(dialog.text.toPlainText())
    return "\n".join(texts)


def opened(window, monkeypatch, action) -> object:
    """The dialog `action` opens, left open."""
    seen = []
    monkeypatch.setattr(window, "run_dialog", lambda d: seen.append(d) or d.show())
    action.trigger()
    assert len(seen) == 1
    seen[0].activateWindow()  # shortcuts go to the active window only
    assert QTest.qWaitForWindowActive(seen[0])
    return seen[0]


def named(window, text: str) -> QAction:
    return next(a for a in window.findChildren(QAction) if a.text() == text)


def test_help_lists_the_real_shortcuts(window, monkeypatch):
    dialog = opened(window, monkeypatch, named(window, "DefineYAML &help"))
    text = shown(dialog)
    keys = QKeySequence("Ctrl+Shift+P")  # a Mac shows its own symbols
    shown_as = keys.toString(QKeySequence.SequenceFormat.NativeText)
    assert "Preview define.html" in text and shown_as in text
    assert "Controlled Terminology" in text and "DEFINEYAML_SCHEMA_DIR" in text
    assert "trench coat" in text


def test_the_boss_key_works_inside_help_and_about(window, monkeypatch):
    for text in ("DefineYAML &help", "&About DefineYAML"):
        dialog = opened(window, monkeypatch, named(window, text))
        fun = shown(dialog)
        assert EMOJI.search(fun)
        QTest.keyClick(dialog, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        assert theme.name == MANAGER
        plain = shown(dialog)
        assert not EMOJI.search(plain) and "raccoon" not in plain.lower()
        assert len(plain) > 500  # the facts are still there
        QTest.keyClick(dialog, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        assert EMOJI.search(shown(dialog))
        dialog.close()


def test_about_tells_every_joke_before_repeating_one(window):
    dialog = AboutDialog(window)
    count = len(dialog.about["jokes"])
    told = {dialog.joke.text()}
    for _ in range(count - 1):
        dialog.another.click()
        told.add(dialog.joke.text())
    assert len(told) == count


def test_the_raccoons_walk_when_animations_are_off(window):
    dialog = AboutDialog(window)
    dialog.release.click()
    assert dialog.findChildren(effects.EmojiRain)
    effects.set_animations(False)
    dialog.release.click()
    assert dialog.joke.text() == dialog.about["rain_off"]


def test_preferences_are_applied_together(window, monkeypatch, tree_dir):
    def fill(dialog):
        assert not dialog.tree_settings.isHidden()
        dialog.theme.setCurrentIndex(dialog.theme.findData(ROADKILL))
        dialog.stylesheet.setCurrentIndex(dialog.stylesheet.findData("define2-1"))
        dialog.animations.setChecked(False)
        dialog.helpers.setChecked(False)
        return True

    monkeypatch.setattr(window, "run_dialog", fill)
    before = checks.preview_html(tree_dir, tree_dir.parent).read_bytes()
    named(window, "Pre&ferences...").trigger()
    assert theme.name == ROADKILL and window.theme_actions[ROADKILL].isChecked()
    assert not effects.animations() and not window.animation_action.isChecked()
    assert not helpers_on() and not window.helper_action.isChecked()
    assert preferences.get()["stylesheet"] == "define2-1"
    assert checks.preview_html(tree_dir, tree_dir.parent).read_bytes() != before


def test_cancelled_preferences_change_nothing(window, monkeypatch):
    def fill(dialog):
        dialog.theme.setCurrentIndex(dialog.theme.findData(ROADKILL))
        return False

    monkeypatch.setattr(window, "run_dialog", fill)
    named(window, "Pre&ferences...").trigger()
    assert theme.name == DUMPSTER


def test_all_three_work_without_a_tree(window):
    window.close_tree()
    for text in ("DefineYAML &help", "&About DefineYAML", "Pre&ferences..."):
        assert named(window, text).isEnabled()
    dialog = PreferencesDialog(window, tree_open=False)
    assert dialog.tree_settings.isHidden()


def test_macos_moves_the_right_actions(window):
    role = QAction.MenuRole
    assert named(window, "Pre&ferences...").menuRole() == role.PreferencesRole
    assert named(window, "&About DefineYAML").menuRole() == role.AboutRole
    assert window.settings_action.menuRole() == role.NoRole
