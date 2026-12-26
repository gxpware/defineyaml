"""Return in a list: Qt itself ignores the key on macOS."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QListWidget, QTreeWidget, QTreeWidgetItem

from defineyaml_qt.widgets import enter_activates


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
@pytest.mark.parametrize("kind", [QListWidget, QTreeWidget])
def test_return_activates_the_current_row_once(qapp, kind, key):
    view = kind()
    enter_activates(view)
    used = []
    view.itemActivated.connect(lambda *_: used.append(True))
    QTest.keyClick(view, key)  # nothing there
    assert used == []
    if kind is QListWidget:
        view.addItem("a")
        view.setCurrentRow(0)
    else:
        view.addTopLevelItem(QTreeWidgetItem(["a"]))
        view.setCurrentItem(view.topLevelItem(0))
    QTest.keyClick(view, key)
    assert used == [True]
    view.deleteLater()
