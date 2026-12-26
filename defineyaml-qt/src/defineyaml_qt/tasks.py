"""Run slow work (check, build, import) off the GUI thread."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from shiboken6 import isValid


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


# a task must outlive its thread, whatever happens to the window that started it
RUNNING: set[Task] = set()


def background(owner: QObject, work, done, failed) -> None:
    """Run `work` off the GUI thread; call back only while `owner` still exists."""

    def finish(callback, value) -> None:
        RUNNING.discard(task)
        if isValid(owner):
            callback(value)

    task = Task(work, lambda v: finish(done, v), lambda e: finish(failed, e))
    RUNNING.add(task)
    task.start()
