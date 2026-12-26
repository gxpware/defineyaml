"""Themes, overview, palette, helpers and the decorations around them."""

from __future__ import annotations

import sys
from datetime import datetime

import pytest
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from defineyaml_qt import effects, quips
from defineyaml_qt.checks import CheckResult, Finding
from defineyaml_qt.palette import score
from defineyaml_qt.theme import COLOURS, DUMPSTER, MANAGER, ROADKILL, TITLES, theme


@pytest.fixture(autouse=True)
def _dark(qapp):
    theme.use(DUMPSTER)
    yield
    theme.use(DUMPSTER)


def _luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (
        p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name", COLOURS)
def test_text_is_readable(name):
    """WCAG AA, 4.5:1. A joke nobody can read is just an error."""
    c = COLOURS[name]
    pairs = [(t, b) for t in (c.text, c.dim) for b in (c.back, c.panel, c.raised)]
    pairs += [(c.text, c.select), (c.gold, c.raised), (c.gold, c.panel)]
    pairs += [(c.on_hot, c.hot), (c.on_hot, c.pink), (c.back, c.text)]
    bad = [(p, round(_contrast(*p), 2)) for p in pairs if _contrast(*p) < 4.5]
    assert not bad


def test_the_boss_key_hides_all_fun_and_comes_back(window, qapp):
    theme.use(ROADKILL)
    qapp.processEvents()
    assert qapp.styleSheet() and window.sidebar.helper.isVisible()
    theme.toggle_manager()
    assert theme.name == MANAGER and not qapp.styleSheet()
    assert not window.sidebar.helper.isVisible()
    assert effects.toast(window, "x") is None and effects.rain(window, "x") is None
    shown = [w for w in window.findChildren(QLabel) if w.isVisible()]
    assert not [w.text() for w in shown if any(e in w.text() for e in "🦝🦡🔥")]
    assert "🦝" not in window.sidebar.tree.topLevelItem(0).text(0)
    theme.toggle_manager()
    assert theme.name == ROADKILL and qapp.styleSheet()
    theme.use("nonsense")
    assert theme.name in TITLES


def test_no_shortcut_is_used_twice(window):
    """Qt runs neither action then."""
    used = {}
    for action in window.findChildren(QAction):
        for keys in action.shortcuts():
            used.setdefault(keys.toString(), []).append(action.text())
    assert len(used) > 10
    assert {k: v for k, v in used.items() if len(v) > 1} == {}
    assert "Ctrl+Shift+O" not in used or sys.platform == "darwin"  # Overview on a Mac


def test_animations_can_be_off(window):
    effects.set_animations(False)
    assert effects.rain(window, "🦝") is None
    effects.set_animations(True)
    rain = effects.rain(window, "🦝")
    for _ in range(200):
        rain.step()
    assert not rain.timer.isActive()


def test_overview_counts_opens_and_returns(window):
    assert window.stack.currentWidget() is window.home and window.current() is None
    assert window.home.counts["datasets"] == 5
    window.home.cards["study"].click()
    assert window.current().document.kind == "study"
    window.show_home()
    window.home.cards["codelists"].click()
    kind, _key = window.sidebar.selected()
    assert kind == "codelists"
    window.tabs.setCurrentIndex(0)
    window.close_tab(0)  # the last tab: back to the overview
    assert window.stack.currentWidget() is window.home


def test_palette_finds_objects_and_commands(window, qapp):
    window.open_palette()
    box = window.palette_box
    QTest.keyClicks(box.edit, "adsl subject")
    QTest.keyClick(box.edit, Qt.Key.Key_Return)
    assert window.current().document.key == "adsl" and not box.isVisible()
    window.open_palette()
    QTest.keyClicks(box.edit, "overview")
    QTest.keyClick(box.edit, Qt.Key.Key_Return)
    assert window.current() is None
    window.open_palette()
    QTest.keyClicks(box.edit, "qqqqqq")
    QTest.keyClick(box.edit, Qt.Key.Key_Return)  # nothing to run
    QTest.keyClick(box.edit, Qt.Key.Key_Escape)
    assert not box.isVisible()


def test_palette_ranking():
    assert score("sex", "Sex codelists/sex") < score("sex", "Subject example x")
    assert score("sex", "adsl") is None
    assert score("sl ad", "datasets adsl") is not None  # words in any order


def _tip(window):
    QApplication.processEvents()
    return window.sidebar.helper.text.text()


def test_helper_follows_the_object_and_can_be_hidden(window):
    editor = window.open_object("codelists", "acn")
    assert "Nothing references this codelist" in _tip(window)
    tip = _tip(window)
    window.sidebar.helper.next_tip()
    assert _tip(window) != tip
    editor.document.set(("label",), "x")
    editor.changed.emit()
    assert "Unsaved changes" in _tip(window)
    window.sidebar.helper.hide_tips()
    assert not window.sidebar.helper.isVisible()
    assert not window.helper_action.isChecked()
    window.helper_action.trigger()
    assert window.sidebar.helper.isVisible()
    editor.document.set(("label",), editor.document.loaded["label"])


@pytest.mark.parametrize(
    ("severities", "level", "who"),
    [((), "clean", "🦝"), (("warning",), "warning", "🦝"), (("error",), "error", "🦡")],
)
def test_check_verdict_keeps_the_counts(window, severities, level, who):
    window.check_dock.show()
    findings = tuple(Finding(s, "rule", "message") for s in severities)
    window.checks.show_result(CheckResult(findings, True))
    checks = window.checks
    assert checks.banner.property("level") == level
    assert f"{severities.count('error')} error(s)" in checks.summary.text()
    assert checks.title.text() and checks.title.isVisible()
    assert checks.tip.text().startswith(who)
    checks.mark_stale()  # an old verdict isn't repeated as if it were current
    assert not checks.title.isVisible() and "Out of date" in checks.summary.text()


def test_a_real_check_updates_the_overview(window, qapp):
    window.run_check()
    QThreadPool.globalInstance().waitForDone()
    qapp.processEvents()
    assert "0 error(s)" in window.home.cards["check"].note.text()


def test_every_hour_has_a_greeting():
    for day in range(1, 8):
        for hour in range(24):
            assert quips.greeting(datetime(2026, 6, day, hour))
    for errors, warnings in ((0, 0), (0, 3), (1, 0), (99, 9)):
        assert all(quips.verdict(errors, warnings))
