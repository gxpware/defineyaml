"""Colours and stylesheet. Two themes with a personality, and one without: "My manager is
watching" is plain system Qt, one keystroke away (Ctrl+B).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QSettings, Qt, QTemporaryDir, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

DUMPSTER, ROADKILL, MANAGER = "dumpster", "roadkill", "manager"
TITLES = {
    DUMPSTER: "🔥 Dumpster fire (dark)",
    ROADKILL: "🌅 Roadkill at dawn (light)",
    MANAGER: "👔 My manager is watching",
}


@dataclass(frozen=True)
class Colours:
    back: str
    panel: str
    raised: str
    border: str
    text: str
    dim: str
    hot: str
    pink: str
    gold: str
    good: str
    bad: str
    select: str
    on_hot: str  # text on the hot/pink gradient


COLOURS = {
    DUMPSTER: Colours(
        back="#15101d",
        panel="#1d1628",
        raised="#2a2039",
        border="#45365e",
        text="#f5efff",
        dim="#b5a7cc",
        hot="#ff6b3d",
        pink="#ff4f9a",
        gold="#ffd23f",
        good="#3ddc97",
        bad="#ff6b81",
        select="#5a2c5c",
        on_hot="#1a0b12",
    ),
    ROADKILL: Colours(
        back="#fff4e6",
        panel="#fffcf7",
        raised="#ffe6cc",
        border="#dcb892",
        text="#2b1830",
        dim="#725468",
        hot="#c9340f",
        pink="#b81560",
        gold="#8f5600",
        good="#11704a",
        bad="#b3183a",
        select="#ffcdb0",
        on_hot="#ffffff",
    ),
}

_QSS = """
* {{ outline: none; }}
QMainWindow, QDialog, QMessageBox {{ background: {back}; }}
QWidget {{ color: {text}; }}
QToolTip {{ background: {raised}; color: {text}; border: 1px solid {hot}; padding: 5px; }}

QMenuBar {{ background: {back}; padding: 2px 6px; }}
QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
QMenuBar::item:selected {{ background: {raised}; }}
QMenu {{ background: {panel}; border: 1px solid {border}; padding: 6px; }}
QMenu::item {{ padding: 6px 26px 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {select}; }}
QMenu::item:disabled {{ color: {dim}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 5px 8px; }}

QToolBar {{ background: {back}; border: none; spacing: 4px; padding: 5px 8px; }}
QToolBar::separator {{ width: 1px; background: {border}; margin: 6px 6px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 9px;
    padding: 6px 11px; }}
QToolButton:hover {{ background: {raised}; border-color: {border}; }}
QToolButton:pressed, QToolButton:checked {{ background: {select}; }}
QToolButton:disabled {{ color: {border}; }}
QToolButton:focus {{ border-color: {gold}; }}
QToolButton::menu-indicator {{ image: none; }}
QToolBar QToolButton {{ font-size: 14px; }}
QScrollArea QToolButton:checked {{ background: transparent; }}
QToolButton#go {{ font-weight: 700; color: {on_hot};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {hot}, stop:1 {pink}); }}
QToolButton#go:hover {{ border-color: {gold}; }}
QToolButton#go:disabled {{ background: {raised}; color: {dim}; }}

QPushButton {{ background: {raised}; border: 1px solid {border}; border-radius: 8px;
    padding: 5px 13px; }}
QPushButton:hover {{ border-color: {hot}; }}
QPushButton:pressed {{ background: {select}; }}
QPushButton:focus {{ border-color: {gold}; }}
QPushButton:disabled {{ color: {dim}; background: transparent; border-color: {raised}; }}
QPushButton:default {{ font-weight: 700; color: {on_hot}; border-color: {hot};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {hot}, stop:1 {pink}); }}
QPushButton:default:disabled {{ color: {dim}; background: transparent;
    border-color: {border}; }}
QPushButton#link {{ background: transparent; border: none; color: {gold}; padding: 2px 4px; }}
QPushButton#link:hover, QPushButton#link:focus {{ text-decoration: underline; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {{ background: {panel};
    border: 1px solid {border}; border-radius: 7px; padding: 4px 7px;
    selection-background-color: {hot}; selection-color: {on_hot}; }}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {{ border-color: {dim}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border: 1px solid {gold}; }}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {{ color: {dim}; }}
QTableView QLineEdit, QTableView QComboBox {{ border-radius: 0; padding: 0 3px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{images}/arrow.png"); width: 12px; height: 12px; }}
QCheckBox::indicator, QTableView::indicator {{ width: 16px; height: 16px;
    border: 1px solid {dim}; border-radius: 5px; background: {panel}; }}
QCheckBox::indicator:hover, QTableView::indicator:hover {{ border-color: {hot}; }}
QCheckBox::indicator:focus {{ border: 2px solid {gold}; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{ background: {hot};
    border-color: {hot}; image: url("{images}/tick.png"); }}
QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {dim};
    border-radius: 8px; background: {panel}; }}
QRadioButton::indicator:hover {{ border-color: {hot}; }}
QRadioButton::indicator:focus {{ border: 2px solid {gold}; }}
QRadioButton::indicator:checked {{ width: 8px; height: 8px; border: 4px solid {hot};
    background: {text}; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {border};
    selection-background-color: {select}; selection-color: {text}; }}

QTreeView, QListView, QTableView {{ background: {panel}; border: 1px solid {border};
    border-radius: 10px; alternate-background-color: {back}; gridline-color: {raised};
    selection-background-color: {select}; selection-color: {text}; }}
QTreeView::item {{ padding: 4px 2px; border-radius: 6px; }}
QTreeView::item:hover, QListView::item:hover {{ background: {raised}; }}
QTreeView::item:selected, QListView::item:selected {{ background: {select}; color: {text}; }}
QTableView {{ border-radius: 0; }}
QTableView::item:focus {{ border: 2px solid {gold}; }}
QHeaderView {{ background: {raised}; }}
QHeaderView::section {{ background: {raised}; color: {dim}; border: none;
    border-right: 1px solid {border}; padding: 5px 7px; font-weight: 700; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid {hot}; }}
QHeaderView::section:vertical {{ border-bottom: 1px solid {border}; font-weight: 400; }}
QTableCornerButton::section {{ background: {raised}; border: none; }}

QTabWidget::pane {{ border: none; border-top: 2px solid {border}; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {dim}; padding: 8px 12px; margin-right: 2px;
    border-top-left-radius: 10px; border-top-right-radius: 10px;
    border-bottom: 3px solid transparent; }}
QTabBar::tab:hover {{ background: {raised}; color: {text}; }}
QTabBar::tab:selected {{ background: {raised}; color: {text}; font-weight: 700;
    border-bottom: 3px solid {hot}; }}

QDockWidget {{ font-weight: 700; color: {dim}; }}
QDockWidget::title {{ background: {back}; padding: 7px 10px; }}
QMainWindow::separator {{ background: {back}; width: 6px; height: 6px; }}
QMainWindow::separator:hover {{ background: {hot}; }}
QSplitter::handle {{ background: {back}; }}
QSplitter::handle:hover {{ background: {hot}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QStatusBar {{ background: {back}; color: {dim}; }}
QStatusBar QToolButton {{ padding: 2px 10px; border-color: {border}; }}
QStatusBar QToolButton#vcs[level="warning"] {{ border-color: {gold}; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 1px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 1px; }}
QScrollBar::handle {{ background: {border}; border-radius: 4px; min-height: 28px;
    min-width: 28px; }}
QScrollBar::handle:hover {{ background: {hot}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

#banner {{ background: {raised}; border: 1px solid {gold}; border-radius: 10px; }}
QLabel[quiet="true"] {{ color: {dim}; }}
QLabel[caution="true"] {{ color: {gold}; }}
QToolButton#columns {{ background: {raised}; border-color: {border}; border-radius: 8px;
    padding: 5px 13px; }}
QToolButton#columns:hover {{ border-color: {hot}; }}
QToolButton#columns:focus {{ border-color: {gold}; }}

#hero {{ border-radius: 18px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {hot}, stop:1 {pink}); }}
#hero QLabel {{ color: {on_hot}; background: transparent; }}
#heroTitle {{ font-size: 34px; font-weight: 900; }}
#heroFace {{ font-size: 62px; }}
#heroLine {{ font-size: 15px; }}
#section {{ color: {dim}; font-weight: 800; }}
#card {{ background: {panel}; border: 1px solid {border}; border-radius: 14px;
    text-align: left; padding: 0; }}
#card:hover {{ background: {raised}; border-color: {hot}; }}
#card:focus {{ border: 2px solid {gold}; }}
#card QLabel {{ background: transparent; }}
#cardFace {{ font-size: 26px; }}
#cardNumber {{ font-size: 28px; font-weight: 900; color: {gold}; }}
#cardTitle {{ font-size: 14px; font-weight: 800; }}
#cardNote {{ color: {dim}; }}
#helper {{ background: {raised}; border: 1px solid {border}; border-radius: 12px; }}
#helper QLabel {{ background: transparent; }}
#helperFace, #verdictFace {{ font-size: 24px; }}
#verdict {{ border-radius: 12px; background: {raised}; border: 2px solid {border}; }}
#verdict[level="error"] {{ border-color: {bad}; }}
#verdict[level="warning"] {{ border-color: {gold}; }}
#verdict[level="clean"] {{ border-color: {good}; }}
#verdict QLabel {{ background: transparent; }}
#verdictTitle {{ font-size: 17px; font-weight: 900; }}
#joke {{ background: {raised}; border: 1px dashed {gold}; border-radius: 12px; }}
#joke QLabel {{ background: transparent; }}
#joke #jokeText {{ font-size: 15px; }}
#toast {{ background: {text}; color: {back}; border-radius: 14px; padding: 11px 18px;
    font-weight: 700; }}
#palette {{ background: {panel}; border: 2px solid {hot}; border-radius: 14px; }}
#palette QLineEdit {{ font-size: 17px; padding: 9px; }}
#palette QListWidget {{ border: none; }}
#palette QListWidget::item {{ padding: 7px; border-radius: 7px; }}
"""


class Theme(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.name = ""
        self._plain = ("", QPalette())
        self._folder = QTemporaryDir()  # removed with the program

    @property
    def fun(self) -> bool:
        return self.name != MANAGER

    @property
    def colours(self) -> Colours | None:
        return COLOURS.get(self.name)

    def start(self, app: QApplication) -> None:
        self._plain = (app.style().objectName(), QPalette(app.palette()))
        self.use(str(QSettings().value("theme") or _system_theme(app)), save=False)

    def use(self, name: str, *, save: bool = True) -> None:
        app = QApplication.instance()
        if name not in TITLES:
            name = _system_theme(app)
        self.name = name
        colours = self.colours
        if colours is None:
            app.setStyle(self._plain[0])
            app.setPalette(self._plain[1])
            app.setStyleSheet("")
        else:
            app.setStyle("Fusion")  # the same everywhere, and it obeys the palette
            app.setPalette(_palette(colours))
            app.setStyleSheet(
                _QSS.format(images=self._images(colours), **vars(colours))
            )
        if save:
            QSettings().setValue("theme", name)
        self.changed.emit(name)

    def _images(self, c: Colours) -> str:
        """Styling a combo or check box drops Qt's own arrow and tick, and a stylesheet
        takes replacements only as files: draw them in this theme's colours."""
        folder = Path(self._folder.path()) / self.name
        if not folder.is_dir():
            folder.mkdir()
            _draw(folder / "arrow.png", c.dim, [(6, 12), (16, 22), (26, 12)])
            _draw(folder / "tick.png", c.on_hot, [(6, 17), (13, 24), (26, 8)])
        return folder.as_posix()

    def toggle_manager(self) -> None:
        """The boss key: to plain grey, and back to whatever it was."""
        settings = QSettings()
        if self.fun:
            settings.setValue("theme_before_manager", self.name)
            self.use(MANAGER)
        else:
            self.use(str(settings.value("theme_before_manager") or ""))


def _draw(path: Path, colour: str, points: list[tuple[int, int]]) -> None:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(
        QPen(
            QColor(colour),
            5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPolyline([QPointF(*p) for p in points])
    painter.end()
    pixmap.save(str(path))


def _system_theme(app) -> str:
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return DUMPSTER if dark else ROADKILL


def _palette(c: Colours) -> QPalette:
    role = QPalette.ColorRole
    palette = QPalette()
    for r, colour in (
        (role.Window, c.back),
        (role.WindowText, c.text),
        (role.Base, c.panel),
        (role.AlternateBase, c.back),
        (role.Text, c.text),
        (role.Button, c.raised),
        (role.ButtonText, c.text),
        (role.BrightText, c.gold),
        (role.ToolTipBase, c.raised),
        (role.ToolTipText, c.text),
        (role.Highlight, c.select),
        (role.HighlightedText, c.text),
        (role.Link, c.gold),
        (role.PlaceholderText, c.dim),
        (role.Mid, c.border),
        (role.Dark, c.border),
    ):
        palette.setColor(r, QColor(colour))
    for r in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, r, QColor(c.dim))
    return palette


theme = Theme()
