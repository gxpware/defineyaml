"""Toasts and falling emoji. Overlays that ignore the mouse and take no focus; none in
the "My manager is watching" theme, no movement when View > Animations is off.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QLabel, QWidget

from .theme import theme

_TICK = 33
_FRAMES = 100


def animations() -> bool:
    return str(QSettings().value("animations", "true")).lower() != "false"


def set_animations(on: bool) -> None:
    QSettings().setValue("animations", "true" if on else "false")


def toast(window: QWidget, text: str) -> QLabel | None:
    """A line at the bottom that goes away by itself. The status bar keeps the fact."""
    if not theme.fun:
        return None
    for old in window.findChildren(QLabel, "toast"):
        old.hide()
        old.deleteLater()
    label = QLabel(text, window)
    label.setObjectName("toast")
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    label.adjustSize()
    label.move(
        (window.width() - label.width()) // 2, window.height() - label.height() - 48
    )
    label.show()
    label.raise_()
    timer = QTimer(label)
    timer.setSingleShot(True)
    timer.timeout.connect(label.deleteLater)
    timer.start(3200)
    return label


class EmojiRain(QWidget):
    def __init__(self, window: QWidget, faces: str):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(window.rect())
        w, h = max(self.width(), 1), max(self.height(), 1)
        self.drops = [
            [
                random.choice(faces),
                random.uniform(0, w),
                random.uniform(-h * 0.9, -20),
                random.uniform(h / 70, h / 40),
                random.uniform(-6, 6),
                random.uniform(0, 360),
            ]
            for _ in range(46)
        ]
        self.frame = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.timer.start(_TICK)
        self.show()
        self.raise_()

    def step(self) -> None:
        self.frame += 1
        if self.frame > _FRAMES:
            self.timer.stop()
            self.deleteLater()
            return
        for drop in self.drops:
            drop[2] += drop[3]
            drop[5] += drop[4]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setOpacity(min(1.0, (_FRAMES - self.frame) / 25))
        font = QFont(self.font())
        font.setPixelSize(30)
        painter.setFont(font)
        for face, x, y, _speed, _spin, angle in self.drops:
            painter.save()
            painter.translate(QPointF(x, y))
            painter.rotate(angle)
            painter.drawText(QPointF(-15, 11), face)
            painter.restore()


def rain(window: QWidget, faces: str) -> EmojiRain | None:
    if not (theme.fun and animations()):
        return None
    return EmojiRain(window, faces)
