"""Run slow work (check, build, import) off the GUI thread."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class Task(QObject, QRunnable):
    """`done(result)` or `failed(exception)` is called back on the GUI thread."""

    finished = Signal(bool, object)

    def __init__(
        self,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[Exception], None],
    ):
        QObject.__init__(self)
        QRunnable.__init__(self)
        self.setAutoDelete(False)
        self.work, self.done, self.failed = work, done, failed
        self.finished.connect(self._deliver)

    def run(self) -> None:
        try:
            result = self.work()
        except Exception as exc:  # noqa: BLE001 - shown to the user, never a lost thread
            self.finished.emit(False, exc)
        else:
            self.finished.emit(True, result)

    @Slot(bool, object)
    def _deliver(self, ok: bool, value: Any) -> None:
        (self.done if ok else self.failed)(value)

    def start(self) -> None:
        QThreadPool.globalInstance().start(self)
