"""The main window: start screen, object tree, tabs, check results and the actions."""

from __future__ import annotations

import copy
import random
import sys
from pathlib import Path

from pydantic import ValidationError
from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDesktopServices,
    QKeySequence,
    QUndoGroup,
)
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QStyle,
    QTabWidget,
)

from defineyaml import tree
from defineyaml.io.yaml_io import LOAD_ERRORS
from defineyaml_editor import config, preferences, usages

from . import quips
from .actions import TreeActions
from .autosave import AutosaveActions
from .check_dock import CheckPanel
from .document import ChangedOnDiskError, Document
from .edit_actions import EditActions
from .editor import ObjectEditor
from .effects import animations, set_animations, toast
from .help_dialogs import AboutDialog, HelpDialog, PreferencesDialog
from .helper_strip import helpers_on
from .hints import StandardHints
from .home import FACES, Home, face_icon
from .launcher import Launcher
from .palette import Entry, Palette
from .refs import RefIndex, Target
from .sidebar import Sidebar
from .standards_actions import StandardsActions
from .theme import TITLES, theme
from .version_actions import VersionActions


class MainWindow(
    VersionActions,
    AutosaveActions,
    TreeActions,
    EditActions,
    StandardsActions,
    QMainWindow,
):
    def __init__(self) -> None:
        super().__init__()
        self.root: Path | None = None
        self.refs: RefIndex | None = None
        self.hints: StandardHints | None = None
        self.editors: dict[tuple[str, str], ObjectEditor] = {}
        self.tasks: set = set()
        self.preview_dirs: list[Path] = []
        self._helper_dirty = False
        self.setWindowTitle("DefineYAML")
        self.resize(1400, 900)

        self.undo_group = QUndoGroup(self)
        self.launcher = Launcher()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)  # document mode draws a white line
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.launcher)
        self.home = Home()
        self.home.open_kind.connect(self.open_kind)
        self.home.check_requested.connect(self.run_check)
        self.stack.addWidget(self.home)
        self.palette_box = Palette(self)
        self.helper_timer = QTimer(self)
        self.helper_timer.setSingleShot(True)
        self.helper_timer.timeout.connect(self._show_helper)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self.sidebar = Sidebar()
        self.sidebar.open_requested.connect(self.open_object)
        self.side_dock = self._dock(
            "Objects", "objects", self.sidebar, Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.checks = CheckPanel()
        self.checks.open_finding.connect(self.open_finding)
        self.checks.changed.connect(self._show_findings)
        self.check_dock = self._dock(
            "Check", "check", self.checks, Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.check_dock.hide()
        self.resizeDocks([self.side_dock], [270], Qt.Orientation.Horizontal)

        self.launcher.open_tree.connect(self.open_tree)
        self.launcher.open_folder.connect(self.choose_folder)
        self.launcher.new_tree.connect(self.new_tree_dialog)
        self.launcher.import_tree.connect(self.import_dialog)
        self.sidebar.helper.hidden_by_user.connect(self._helpers_switched)
        self._make_actions()
        theme.changed.connect(self._theme_changed)
        self._theme_changed()
        self.init_editing()
        self.init_standards()
        self.init_versioning()
        self.init_autosave()
        self._help_menu()
        self.statusBar().showMessage("")

        settings = QSettings()
        if settings.value("window/geometry") is not None:
            self.restoreGeometry(settings.value("window/geometry"))
            self.restoreState(settings.value("window/state"))
        self.show_launcher()

    # -- construction -------------------------------------------------------------
    def _dock(self, title: str, name: str, widget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(name)  # saveState needs it
        dock.setWidget(widget)
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
        )
        self.addDockWidget(area, dock)
        return dock

    def _action(self, text, slot, shortcut=None, icon=None, *, tree_only=True):
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        if icon is not None:
            action.setIcon(self.style().standardIcon(icon))
        action.triggered.connect(lambda _=False: slot())
        if tree_only:
            self.tree_actions.append(action)
        return action

    def _make_actions(self) -> None:
        key = QKeySequence.StandardKey
        icon = QStyle.StandardPixmap
        self.tree_actions: list[QAction] = []
        a = self._action
        open_ = a(
            "&Open folder...",
            self.choose_folder,
            key.Open,
            icon.SP_DirOpenIcon,
            tree_only=False,
        )
        new_tree = a("New &tree...", self.new_tree_dialog, tree_only=False)
        import_ = a("&Import define.xml...", self.import_dialog, tree_only=False)
        close_tree = a("Close tree", self.close_tree)
        quit_ = a("&Quit", self.close, key.Quit, tree_only=False)
        new = a("&New object...", self.new_object_dialog, key.New, icon.SP_FileIcon)
        self.save_action = a(
            "&Save", self.save_current, key.Save, icon.SP_DialogSaveButton
        )
        save_all = a("Save &all", self.save_all, "Ctrl+Shift+S")
        reload_ = a("Re&load from disk", self.reload_current, "Ctrl+R")
        close_tab = a(
            "&Close tab", lambda: self.close_tab(self.tabs.currentIndex()), key.Close
        )
        undo = self.undo_group.createUndoAction(self, "Undo")
        undo.setShortcut(QKeySequence(key.Undo))
        redo = self.undo_group.createRedoAction(self, "Redo")
        redo.setShortcut(QKeySequence(key.Redo))
        rename = a("&Rename...", self.rename_dialog, "F2")
        delete = a("&Delete...", self.delete_current)
        find = a("&Filter objects", self._focus_filter, "Ctrl+K")
        check = a("&Check", self.run_check, "F5", icon.SP_DialogApplyButton)
        export = a("&Export define.xml...", self.export_dialog, "Ctrl+E")
        preview = a("&Preview define.html", self.preview, "Ctrl+Shift+P")

        # Cmd+H hides the program on a Mac
        home = "Ctrl+Shift+O" if sys.platform == "darwin" else "Ctrl+H"
        overview = a("&Overview", self.show_home, home)
        jump = a("&Go to anything...", self.open_palette, "Ctrl+P")

        menus = self.menuBar()
        for title, actions in (
            (
                "&File",
                [
                    new,
                    open_,
                    new_tree,
                    import_,
                    None,
                    self.save_action,
                    save_all,
                    reload_,
                    None,
                    close_tab,
                    close_tree,
                    quit_,
                ],
            ),
            ("&Edit", [undo, redo, None, rename, delete, None, jump, find]),
            ("&Build", [check, export, preview]),
        ):
            menu = menus.addMenu(title)
            for action in actions:
                menu.addSeparator() if action is None else menu.addAction(action)
        view = menus.addMenu("&View")
        view.addAction(self.side_dock.toggleViewAction())
        view.addAction(self.check_dock.toggleViewAction())
        view.addAction(overview)
        view.addSeparator()
        self._look_menu(view)

        bar = self.addToolBar("Main")
        bar.setObjectName("main-toolbar")
        bar.setMovable(False)
        bar.addActions([overview, open_, new, self.save_action])
        bar.addSeparator()
        bar.addActions([undo, redo])
        bar.addSeparator()
        bar.addActions([check, export, preview])
        bar.addSeparator()
        bar.addAction(jump)
        bar.widgetForAction(check).setObjectName("go")
        self.toolbar = bar
        self.faces = {
            overview: "🦝 Overview",
            open_: "📂 Open",
            new: "🌱 New",
            self.save_action: "💾 Save",
            check: "🦡 Check",
            export: "🚀 Export",
            preview: "👀 Preview",
            jump: "🔦 Go to",
        }
        self.sidebar.menu_actions = [new, rename, delete]

    def _look_menu(self, view: QMenu) -> None:
        group = QActionGroup(self)
        self.theme_actions = {}
        for name, title in TITLES.items():
            action = group.addAction(title)
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, n=name: theme.use(n))
            self.theme_actions[name] = action
        view.addActions(group.actions())
        boss = QAction("Boss key", self)
        boss.setShortcut(QKeySequence("Ctrl+B"))
        boss.setToolTip("To plain grey and back")
        boss.triggered.connect(lambda _=False: theme.toggle_manager())
        view.addAction(boss)
        view.addSeparator()
        self.animation_action = QAction(
            "&Animations", self, checkable=True, checked=animations()
        )
        self.animation_action.triggered.connect(set_animations)
        self.helper_action = QAction(
            "&Badger and raccoon", self, checkable=True, checked=helpers_on()
        )
        self.helper_action.triggered.connect(self.sidebar.helper.set_on)
        self.helper_action.triggered.connect(self._helpers_switched)
        view.addActions([self.animation_action, self.helper_action])

    def _help_menu(self) -> None:
        """After every other menu exists: Help is the last one."""
        edit = next(a.menu() for a in self.menuBar().actions() if a.text() == "&Edit")
        role = QAction.MenuRole
        settings = self._action(
            "Pre&ferences...", self.show_preferences, "Ctrl+,", tree_only=False
        )
        settings.setMenuRole(role.PreferencesRole)
        edit.addSeparator()
        edit.addAction(settings)
        menu = self.menuBar().addMenu("&Help")
        help_ = self._action(
            "DefineYAML &help",
            self.show_help,
            QKeySequence.StandardKey.HelpContents,
            tree_only=False,
        )
        help_.setMenuRole(role.NoRole)
        about = self._action("&About DefineYAML", self.show_about, tree_only=False)
        about.setMenuRole(role.AboutRole)
        menu.addActions([help_, about])

    def show_help(self) -> None:
        shortcuts = [
            (keys, action.text().replace("&", "").removesuffix("..."))
            for menu in self.menuBar().findChildren(QMenu)
            for action in menu.actions()
            if (
                keys := action.shortcut().toString(
                    QKeySequence.SequenceFormat.NativeText
                )
            )
        ]
        self.run_dialog(HelpDialog(shortcuts, self))

    def show_about(self) -> None:
        self.run_dialog(AboutDialog(self))

    def show_preferences(self) -> None:
        dialog = PreferencesDialog(self, tree_open=self.root is not None)
        if not self.run_dialog(dialog):
            return
        try:
            preferences.update({"stylesheet": dialog.stylesheet.currentData()})
        except OSError as exc:
            self.show_error("Preferences not saved", str(exc))
        set_animations(dialog.animations.isChecked())
        self.animation_action.setChecked(dialog.animations.isChecked())
        if dialog.helpers.isChecked() != helpers_on():
            self.sidebar.helper.set_on(dialog.helpers.isChecked())
            self._helpers_switched()
        if dialog.theme.currentData() != theme.name:
            theme.use(dialog.theme.currentData())
        if dialog.wants_tree_settings:
            self.version_settings()

    def _helpers_switched(self, *_) -> None:
        self.helper_action.setChecked(helpers_on())
        self.checks.refresh_look()
        self.update_helper()

    def _theme_changed(self, *_) -> None:
        self.theme_actions[theme.name].setChecked(True)
        icons = Qt.ToolButtonStyle
        self.toolbar.setToolButtonStyle(
            icons.ToolButtonTextOnly if theme.fun else icons.ToolButtonTextBesideIcon
        )
        for action, text in self.faces.items():
            action.setIconText(text if theme.fun else text.split(" ", 1)[1])
        self.launcher.refresh()
        self.checks.refresh_look()
        self.sidebar.helper.refresh_look()
        if self.root is not None:
            self.sidebar.load(self.root)
            self.refresh_home()

    # -- overview, palette, helpers -------------------------------------------------
    def show_home(self) -> None:
        self.refresh_home()
        self.stack.setCurrentWidget(self.home)
        self.update_helper()

    def refresh_home(self) -> None:
        if self.root is not None:
            self.home.load(self.root, self.checks.totals())

    def open_kind(self, kind: str) -> None:
        """A card of the overview: the only object, or its group in the sidebar."""
        if tree.KIND_SPECS[kind].singleton:
            self.open_object(kind, kind)
            return
        self.side_dock.show()
        self.sidebar.show_kind(kind)

    def open_palette(self) -> None:
        entries = [
            Entry(
                f"{FACES[kind]}  {' '.join(item['label'].split())}  ·  {kind}/{item['key']}",
                lambda k=kind, key=item["key"]: self.open_object(k, key),
            )
            for kind in tree.KIND_SPECS
            for item in tree.list_items(self.root, kind)
        ]
        for menu in self.menuBar().findChildren(QMenu):
            entries += [
                Entry(f"⚡  {a.text().replace('&', '')}", a.trigger)
                for a in menu.actions()
                if a.text() and a.isEnabled() and a.isVisible() and not a.menu()
            ]
        self.palette_box.open(entries)

    def update_helper(self) -> None:
        """Soon, once: after navigation, a save or a check - not per keystroke."""
        self.helper_timer.start(0)

    def _show_helper(self) -> None:
        if self.root is None:
            return
        check = self.checks.totals()
        editor = self.current()
        if editor is None:
            self.sidebar.helper.show_for(
                {
                    "kind": "overview",
                    "counts": dict(self.home.counts),
                    "unused_total": self.home.unused,
                    "check": check,
                }
            )
            return
        document = editor.document
        found = [
            f.severity
            for f in (self.checks.result.findings if self.checks.result else ())
            if (f.kind, f.key) == (document.kind, document.key) and f.rule != "orphan"
        ]
        unused = not document.is_new and document.key in usages.orphan_keys(
            self.root, document.kind
        )
        self.sidebar.helper.show_for(
            {
                "kind": document.kind,
                "data": copy.deepcopy(document.data),
                "new": document.is_new,
                "dirty": document.dirty,
                "unused": unused,
                "findings": {
                    "errors": found.count("error"),
                    "warnings": found.count("warning"),
                },
                "check": check,
            }
        )

    # -- trees --------------------------------------------------------------------
    def show_launcher(self) -> None:
        self.close_standards()
        self.close_versioning()
        self.stop_autosave()
        self.root = self.refs = None
        self.drop_hints()
        self.launcher.refresh()
        self.stack.setCurrentWidget(self.launcher)
        self.side_dock.hide()
        self.check_dock.hide()
        for action in self.tree_actions:
            action.setEnabled(False)
        self.setWindowTitle("DefineYAML")

    def close_tree(self) -> None:
        if self.close_all():
            self.show_launcher()

    def open_tree(self, path: Path) -> bool:
        path = Path(path)
        is_tree = path.is_dir() and any(
            (path / (spec.filename or spec.subdir)).exists()
            for spec in tree.KIND_SPECS.values()
        )
        if not is_tree:
            self.show_error(
                "Not a tree", f"{path} is not a DefineYAML tree (no study.yaml)."
            )
            return False
        if not self.close_all():
            return False
        self.close_standards()
        self.close_versioning()
        self.root = path.resolve()
        self.refs = RefIndex(self.root)
        self.drop_hints()
        self.hints = StandardHints(self.root, self)
        self.hints.changed.connect(self._show_hints)
        try:
            config.remember_tree(self.root)
        except OSError as exc:
            self.statusBar().showMessage(f"Recent list not saved: {exc}", 8000)
        self.checks.show_result(None)
        self.sidebar.filter.clear()
        self.sidebar.root = None
        self.sidebar.load(self.root)
        self.show_home()
        self.side_dock.show()
        for action in self.tree_actions:
            action.setEnabled(True)
        self.setWindowTitle(f"DefineYAML - {self.root}[*]")
        self.open_versioning()
        self.load_autosave()
        return True

    def drop_hints(self) -> None:
        if self.hints is not None:
            self.hints.deleteLater()
            self.hints = None

    def _show_hints(self) -> None:
        for editor in self.editors.values():
            editor.show_hints()

    def choose_folder(self) -> None:
        start = str(self.root or config.get_last_tree() or Path.home())
        path = QFileDialog.getExistingDirectory(self, "Open tree", start)
        if path:
            self.open_tree(Path(path))

    # -- tabs ----------------------------------------------------------------------
    def current(self) -> ObjectEditor | None:
        """The tab in view; None on the overview."""
        if self.stack.currentWidget() is self.home:
            return None
        return self.tabs.currentWidget()

    def open_object(self, kind: str, key: str, path: tuple = ()) -> ObjectEditor | None:
        editor = self.editors.get((kind, key))
        if editor is None:
            try:
                if kind in ("standards", "documents") and not (
                    tree.object_path(self.root, kind, key).exists()
                ):
                    document = Document.absent_singleton(self.root, kind)
                else:
                    document = Document.open(self.root, kind, key)
            except (*LOAD_ERRORS, tree.NotFoundError, ValueError) as exc:
                self.show_error(f"Can't open {kind}/{key}", str(exc))
                return None
            editor = self.add_editor(document)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentWidget(editor)
        editor.focus_path(tuple(path))
        return editor

    def add_editor(self, document: Document) -> ObjectEditor:
        editor = ObjectEditor(document, self.refs, self.hints)
        editor.changed.connect(lambda: self._edited(editor))
        editor.undo_stack.indexChanged.connect(lambda _: self.autosave_soon(editor))
        editor.goto_requested.connect(self.open_target)
        editor.message.connect(lambda m: self.statusBar().showMessage(m, 6000))
        editor.rename_row_requested.connect(self.rename_row)
        self.editors[(document.kind, document.key)] = editor
        self.connect_editor(editor)
        self.undo_group.addStack(editor.undo_stack)
        self.tabs.addTab(editor, "")
        self._show_problems(editor)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentWidget(editor)
        self._retitle()
        return editor

    def _show_findings(self) -> None:
        result = self.checks.result
        self.sidebar.set_findings(result.findings if result else (), self.checks.stale)
        for editor in self.editors.values():
            self._show_problems(editor)

    def _show_problems(self, editor: ObjectEditor) -> None:
        at = (editor.document.kind, editor.document.key)
        result = self.checks.result
        found = [f for f in result.findings if (f.kind, f.key) == at] if result else []
        editor.problems.show_findings(found, self.checks.stale)

    def open_target(self, target: Target) -> None:
        self.open_object(target.kind, target.key, target.path)

    def open_finding(self, finding) -> None:
        if not finding.kind:
            return
        editor = self.open_object(finding.kind, finding.key)
        if editor and finding.variable:
            editor.select_variable(finding.variable)

    def _tab_changed(self, index: int) -> None:
        editor = self.tabs.widget(index)
        if editor is not None:
            self.undo_group.setActiveStack(editor.undo_stack)
            self.sidebar.select(editor.document.kind, editor.document.key)
            self.update_helper()

    def _edited(self, editor: ObjectEditor) -> None:
        if editor.document.dirty != self._helper_dirty:
            self._helper_dirty = editor.document.dirty
            self.update_helper()
        self.checks.mark_stale()
        self._retitle()

    def _retitle(self) -> None:
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            star = "*" if editor.document.dirty else ""
            self.tabs.setTabText(i, editor.display_name() + star)
            # an icon, so the text stays the object's name
            self.tabs.setTabIcon(i, face_icon(editor.document.kind))
            self.tabs.setTabToolTip(i, str(editor.document.path))
        self.setWindowModified(any(e.document.dirty for e in self.editors.values()))

    def dirty_editors(self) -> list[ObjectEditor]:
        for editor in self.editors.values():
            editor.commit_pending()
        return [e for e in self.editors.values() if e.document.dirty]

    def drop_editor(self, editor: ObjectEditor) -> None:
        self.editors.pop((editor.document.kind, editor.document.key), None)
        self.undo_group.removeStack(editor.undo_stack)
        self.tabs.removeTab(self.tabs.indexOf(editor))
        editor.hide()
        editor.deleteLater()
        self._retitle()
        if not self.tabs.count() and self.root is not None:
            self.show_home()
        self.watch_files()

    def close_tab(self, index: int) -> bool:
        editor = self.tabs.widget(index)
        if editor is None:
            return True
        editor.commit_pending()
        if editor.document.dirty:
            answer = self.ask_save_changes([editor.display_name()])
            if answer == "cancel":
                return False
            if answer == "save" and not self.save_editor(editor):
                return False
        self.drop_editor(editor)
        return True

    def close_all(self) -> bool:
        """Close every tab, asking once about unsaved ones. False if cancelled."""
        self.stop_autosave()
        if self._waiting:
            self.flush_autosaves()
        self.vcs_settle()
        dirty = self.dirty_editors()
        if dirty:
            answer = self.ask_save_changes([e.display_name() for e in dirty])
            if answer == "cancel" or (
                answer == "save" and not self.save_editors(dirty)
            ):
                self.autosave_soon_again()  # staying: carry on
                return False
        for editor in list(self.editors.values()):
            self.drop_editor(editor)
        return True

    def closeEvent(self, event) -> None:
        if not self.close_all():
            event.ignore()
            return
        settings = QSettings()
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState())
        self.close_versioning()
        self.remove_previews()
        event.accept()

    def _focus_filter(self) -> None:
        self.side_dock.show()
        self.sidebar.filter.setFocus()
        self.sidebar.filter.selectAll()

    # -- save / reload ----------------------------------------------------------------
    def save_current(self) -> None:
        if self.current():
            self.save_editor(self.current())

    def save_all(self) -> bool:
        return self.save_editors(self.dirty_editors())

    def save_editor(self, editor: ObjectEditor) -> bool:
        """True when nothing of this tab is left unsaved."""
        return self.save_editors([editor])

    def save_editors(self, editors: list[ObjectEditor]) -> bool:
        """Save every one that can be saved, then rename. A rename rewrites files and
        reads all open tabs again, so it waits until no tab has unsaved edits."""
        if self.queue_save(editors):
            return False
        for editor in editors:
            editor.commit_pending()
        paths = {e.document.path for e in editors if e.document.dirty}
        if not paths:  # nothing to write; autosaves get their commit
            if self._waiting:
                self.flush_autosaves()
            return True
        if self._waiting and not self._waiting & paths:  # another object's autosaves
            self.flush_autosaves()
            if self.queue_save(editors):
                return False
        with self.recorded():  # save all is one commit
            renames: list[tuple[ObjectEditor, str]] = []
            saved = [self._save(e, renames) for e in editors]  # try every tab
            for i, (editor, new_name) in enumerate(renames):
                others = [e.display_name() for e in self.dirty_editors()]
                if others:
                    # still unsaved: show the new names as edits
                    for pending, name in renames[i:]:
                        pending.document.data["name"] = name
                    self._retitle()
                    self.show_error(
                        "Not renamed",
                        "Renaming rewrites other files. Save or close these tabs first: "
                        + ", ".join(others),
                    )
                    return False
                document = editor.document
                self._rename(document.kind, document.key, "", new_name)
            return all(saved)

    def _save(self, editor: ObjectEditor, renames: list) -> bool:
        """Save one tab; a changed name to propagate goes to `renames`."""
        editor.commit_pending()
        document = editor.document
        if not document.dirty:
            return True
        errors = document.errors()
        if errors:
            self.tabs.setCurrentWidget(editor)
            editor.focus_path(errors[0][0])
            self.statusBar().showMessage(
                f"Not saved: {editor.display_name()} has {len(errors)} validation error(s)",
                8000,
            )
            return False
        new_name = self._renamed_to(document)
        if not new_name:
            return bool(self._write(editor))
        # save under the old name, then let the rename move name and references
        document.data["name"] = document.loaded["name"]
        outcome = ""
        try:
            outcome = self._write(editor)
        finally:
            if outcome != "reloaded":
                document.data["name"] = new_name
        if outcome == "saved":
            document.data["name"] = document.loaded["name"]
            renames.append((editor, new_name))
        return bool(outcome)

    def _new_name(self, document: Document) -> str:
        """The changed name of a dataset or codelist, which references go by."""
        if document.is_new or document.kind not in ("datasets", "codelists"):
            return ""
        old, new = document.loaded.get("name"), document.data.get("name")
        if not (isinstance(old, str) and isinstance(new, str)) or old == new:
            return ""
        return new

    def _renamed_to(self, document: Document) -> str:
        """The new name, if references should follow it."""
        new = self._new_name(document)
        if not new:
            return ""
        old = document.loaded["name"]
        if self.confirm(
            "Name changed",
            f"Rename {old} to {new} and update every reference to it?\n"
            "No saves the new name only, leaving references broken.",
        ):
            return new
        return ""

    def _write(self, editor: ObjectEditor) -> str:
        """ "saved", "reloaded" (their version taken) or "" (still unsaved)."""
        document = editor.document
        try:
            try:
                document.save()
            except ChangedOnDiskError as exc:
                answer = self.ask_conflict(str(exc))
                if answer == "reload":
                    return "reloaded" if self.reload_editor(editor) else ""
                if answer != "overwrite":
                    return ""
                document.save(force=True)
        except (ValidationError, ValueError, OSError, *LOAD_ERRORS) as exc:
            self.show_error("Not saved", str(exc))
            return ""
        self.tree_changed()
        editor.refresh()
        self.statusBar().showMessage(f"Saved {document.path}", 5000)
        toast(self, random.choice(quips.SAVED))
        self._helper_dirty = False
        self.update_helper()
        return "saved"

    def tree_changed(self) -> None:
        self.refs.invalidate()
        if editor := self.current():
            editor.load_used_by()
        self.sidebar.load(self.root)
        self.checks.mark_stale()
        self._retitle()
        self.check_disk()

    def reload_current(self) -> None:
        editor = self.current()
        if editor is None:
            return
        editor.commit_pending()
        if editor.document.is_new:
            return
        if editor.document.dirty and not self.confirm(
            "Reload", "Discard your changes and read the file again?"
        ):
            return
        self.reload_editor(editor)
        self.tree_changed()

    def reload_editor(self, editor: ObjectEditor) -> bool:
        try:
            editor.document.reload()
        except tree.NotFoundError:
            self.drop_editor(editor)  # deleted on disk
            return True
        except (*LOAD_ERRORS, ValueError) as exc:
            self.show_error("Can't reload", str(exc))
            return False
        self.refs.invalidate()
        editor.reset()
        return True

    # -- questions (tests replace these) ------------------------------------------------
    def save_changes_box(self, names: list[str]) -> QMessageBox:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Unsaved changes")
        box.setText(f"Save changes to {', '.join(names)}?")
        buttons = QMessageBox.StandardButton
        box.setStandardButtons(buttons.Save | buttons.Discard | buttons.Cancel)
        box.setDefaultButton(buttons.Save)
        return box

    def ask_save_changes(self, names: list[str]) -> str:
        buttons = QMessageBox.StandardButton
        answer = self.save_changes_box(names).exec()
        return {buttons.Save: "save", buttons.Discard: "discard"}.get(answer, "cancel")

    def conflict_box(self, message: str) -> QMessageBox:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Changed on disk")
        box.setText(message + ".")
        box.setInformativeText(
            "Reload reads the file again and discards your changes. Overwrite saves "
            "yours over it, discarding theirs."
        )
        role = QMessageBox.ButtonRole
        box.reload_button = box.addButton("Reload", role.AcceptRole)
        box.overwrite_button = box.addButton("Overwrite", role.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        return box

    def ask_conflict(self, message: str) -> str:
        box = self.conflict_box(message)
        box.exec()
        clicked = box.clickedButton()
        if clicked is box.reload_button:
            return "reload"
        return "overwrite" if clicked is box.overwrite_button else "cancel"

    def confirm(self, title: str, text: str) -> bool:
        buttons = QMessageBox.StandardButton
        return (
            QMessageBox.question(
                self, title, text, buttons.Yes | buttons.No, buttons.No
            )
            == buttons.Yes
        )

    def ask_text(self, title: str, label: str, text: str = "") -> str:
        value, ok = QInputDialog.getText(self, title, label, text=text)
        return value.strip() if ok else ""

    def show_error(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def open_url(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
