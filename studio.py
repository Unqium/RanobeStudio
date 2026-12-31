"""One Qt application, lazy workspaces and an independent launcher."""

import ctypes
import os
import sys
from pathlib import Path

import panorama
from accents import Feedback, TabRail
from appearance import BASE, MODES, Action, Sky, Title, apply
from entrance import Entrance, Farewell
from novel_translator.theme import btn, icon, layout
from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QLockFile,
    QPropertyAnimation,
    QSettings,
    QSize,
    Qt,
    QTimer,
)
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)
from transitions import Transition

ROOT = Path(
    os.environ.get(
        "RS_HOME", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RanobeStudio"
    )
)
APPNAME = "Ranobe Studio"
VERSION = "1.10.0"
WORKSPACES = (1, 2, 3, 5)
TAB_ORDER = (2, 5, 3, 1)  # Builder, publisher, editor, downloader


def message(parent, title, body="", choices=()):
    box = QMessageBox(parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(APPNAME)
    box.setText(title)
    if body:
        box.setInformativeText(body)
    buttons = [
        box.addButton(label, QMessageBox.ButtonRole.ActionRole) for label in choices
    ]
    cancel = box.addButton(
        "Отмена" if choices else "Закрыть", QMessageBox.ButtonRole.RejectRole
    )
    box.setDefaultButton(cancel)
    box.exec()
    return (
        buttons.index(box.clickedButton()) + 1 if box.clickedButton() in buttons else 0
    )


def dark_frame(w):
    if sys.platform == "win32":
        try:
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(w.winId())), 20, ctypes.byref(val), 4
            )
        except (OSError, AttributeError):
            pass


class Home(Sky):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.actions = QWidget(self)
        self.title = Title(self.actions)
        self.cards = [Action(studio, i, "card") for i in WORKSPACES]
        v = layout(False, self.actions, 3)
        v.addWidget(self.title, 12)
        for card in self.cards:
            v.addWidget(card, 10)
        self.guide = Action(studio, 4, "guide")
        self.guide.setFixedHeight(53)
        v.addSpacing(6)
        v.addWidget(self.guide)
        self.updates = btn(
            "Обновления", self.open_updates, "arrow-circle-down", "ghost"
        )
        self.updates.setParent(self)
        self.updates.setFixedSize(152, 38)
        self.update_window = None
        self.toggle = btn("", studio.toggle_motion, "pause", "ghost")
        self.toggle.setParent(self)
        self.toggle.setFixedSize(44, 38)
        self.toggle.setIconSize(QSize(18, 18))
        self.setAcceptDrops(True)
        self.intro = True
        self.effect = QGraphicsOpacityEffect(self.title)
        self.effect.setOpacity(1)
        self.title.setGraphicsEffect(self.effect)
        self.fade = QPropertyAnimation(self.effect, b"opacity", self)
        self.fade.setStartValue(0.38)
        self.fade.setEndValue(1.0)
        self.fade.setDuration(300)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.finished.connect(lambda: self.effect.setEnabled(False))

    def open_updates(self):
        from updates import Updates

        if self.update_window is None:
            self.update_window = Updates(self.studio, VERSION)
        d = self.update_window
        if d.action.isEnabled() and not d.path:
            d.latest = None
            d.check()
        d.open()

    def resizeEvent(self, e):
        w, h = self.width(), self.height()
        wide = min(494, max(403, round(w * 0.405)))
        tall = min(618, max(464, round(h * 0.61) + 82))
        self.actions.setGeometry(
            round(w * 0.737 - wide / 2), round(h * 0.45 - tall / 2), wide, tall
        )
        self.toggle.move(w - 63, h - 55)
        self.updates.move(w - 221, h - 55)
        super().resizeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        self.motion_state()
        if self.intro and self.studio.motion:
            self.intro = False
            self.effect.setEnabled(True)
            self.fade.start()
        else:
            self.effect.setEnabled(False)

    def hideEvent(self, e):
        self.fade.stop()
        self.pause_motion()
        super().hideEvent(e)

    def mousePressEvent(self, e):
        if (
            e.button() == Qt.MouseButton.LeftButton
            and self.studio.motion
            and self.frame
            and (e.position() - self.cicada_center()).manhattanLength()
            < max(34, self.unit * 74)
        ):
            self.studio.entrance.begin()
            self.studio.entrance.ignite()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.studio.toggle_screen()
            e.accept()
        else:
            super().mouseDoubleClickEvent(e)

    def dragEnterEvent(self, e):
        if len(e.mimeData().urls()) == 1 and e.mimeData().urls()[
            0
        ].toLocalFile().lower().endswith(".epub"):
            from workspace_fx import accept_drop

            accept_drop(self, e)

    def dropEvent(self, e):
        path = Path(e.mimeData().urls()[0].toLocalFile())
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.studio.choose_book(path))


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APPNAME)
        self.setMinimumSize(954, 625)
        geo = self.screen().availableGeometry()
        self.resize(min(1260, geo.width() - 32), min(838, geo.height() - 50))
        self.pending_update = None
        self.preferences = QSettings(
            str(ROOT / "studio.ini"), QSettings.Format.IniFormat
        )
        self.motion = self.preferences.value("motion", True, type=bool)
        self.spaces = {}
        self.guide = None
        self.inbox = {i: [] for i in WORKSPACES}
        self.closing = False
        self.down_lock = None
        self.index = 0
        self.root = QWidget()
        self.setCentralWidget(self.root)
        outer = layout(False, self.root, 0)
        self.strip = TabRail()
        self.strip.setObjectName("strip")
        self.strip.setFixedHeight(56)
        outer.addWidget(self.strip)
        strip = layout(True, self.strip, 6, (5, 0, 10, 0))
        self.brand = Action(self, 0, "brand")
        self.brand.setFixedSize(178, 55)
        strip.addWidget(self.brand)
        strip.addStretch()
        self.tabs = []
        for i in TAB_ORDER:
            tab = Action(self, i, "tab")
            tab.setFixedHeight(55)
            tab.setMinimumWidth(127)
            tab.setMaximumWidth(158)
            self.tabs.append(tab)
            strip.addWidget(tab, 5)
        strip.addStretch()
        self.home_btn = btn("Главная", lambda: self.switch(0), "house", "ghost")
        self.home_btn.setToolTip("На главный экран   ·   Ctrl+0")
        self.home_btn.setFixedWidth(112)
        self.guide_btn = Action(self, 4, "shortcut")
        self.guide_btn.setFixedSize(85, 39)
        self.guide_btn.setCheckable(True)
        self.guide_btn.clicked.connect(
            lambda: self.guide_btn.setChecked(self.index == 4)
        )
        strip.addWidget(self.guide_btn)
        strip.addWidget(self.home_btn)
        self.strip.hide()
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.home = Home(self)
        self.stack.addWidget(self.home)
        self.feedback = {
            tab.i: Feedback(
                self, (tab, next(c for c in self.home.cards if c.i == tab.i))
            )
            for tab in self.tabs
        }
        self.show_motion()
        for i in range(6):
            QShortcut(
                QKeySequence(f"Ctrl+{i}"), self, activated=lambda i=i: self.switch(i)
            )
        QShortcut(
            QKeySequence("Ctrl+Tab"),
            self,
            activated=lambda: self.switch(self.adjacent(1)),
        )
        QShortcut(
            QKeySequence("Ctrl+Shift+Tab"),
            self,
            activated=lambda: self.switch(self.adjacent(-1)),
        )

        self.setup_screen()
        self.transitions = Transition(self)
        self.entrance = Entrance(self)
        self.outro = Farewell(self)
        from workspace_fx import Effects

        self.fx = Effects(self)
        # Release native windows while Qt and the Python signal handlers are
        # still alive. All active work has already finished at lastWindowClosed.
        QApplication.instance().aboutToQuit.connect(self.deleteLater)

    def adjacent(self, step):
        if self.index not in TAB_ORDER:
            return TAB_ORDER[0 if step == 1 else -1]
        return TAB_ORDER[(TAB_ORDER.index(self.index) + step) % len(TAB_ORDER)]

    def escape(self):
        if self.closing:
            return
        if self.entrance.active:
            self.entrance.finish()
        else:
            self.showNormal()

    def setup_screen(self):
        self.exit_full = QShortcut(QKeySequence("Esc"), self, activated=self.escape)
        self.exit_full.setEnabled(False)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_screen)
        self.root.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.root.installEventFilter(self)
        self.tools = QFrame(self.root)
        self.tools.setObjectName("edgeTools")
        self.tools.setStyleSheet("""
            QFrame#edgeTools {background:#190a08;border:1px solid #6b1c12;border-radius:9px}
            QFrame#edgeTools QPushButton {border:none;background:transparent;padding:0}
            QFrame#edgeTools QPushButton:hover {background:#51100a}
            QFrame#edgeTools QPushButton#exit:hover {background:#ac1008}
        """)
        buttons = layout(True, self.tools, 1, 3)
        for symbol, title, action in [
            ("minus", "Свернуть", self.showMinimized),
            ("corners-in", "Вернуть окно   ·   Esc или F11", self.showNormal),
            ("x", "Закрыть", self.close),
        ]:
            control = btn("", action, symbol, "ghost")
            control.setFixedSize(40, 29)
            control.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            control.setToolTip(title)
            control.setAccessibleName(title)
            buttons.addWidget(control)
        control.setObjectName("exit")
        self.tools.setFixedSize(128, 35)
        self.tools.hide()
        self.hide_tools = QTimer(self)
        self.hide_tools.setSingleShot(True)
        self.hide_tools.timeout.connect(self.dismiss_tools)

    def toggle_screen(self):
        if self.closing:
            return
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def from_maximized(self):
        if (
            self.isMaximized()
            and not self.isMinimized()
            and not self.isFullScreen()
            and self.isVisible()
        ):
            self.showFullScreen()

    def reveal_tools(self):
        if self.closing or not self.isFullScreen() or self.isMinimized():
            return
        self.tools.move(self.width() - self.tools.width() - 5, 2)
        self.tools.show()
        self.tools.raise_()
        self.hide_tools.start(1450)

    def dismiss_tools(self):
        if not self.tools.underMouse():
            self.tools.hide()

    def eventFilter(self, obj, event):
        if (
            obj is self.root
            and event.type() == QEvent.Type.HoverMove
            and self.isFullScreen()
        ):
            pos = event.position()
            if pos.y() <= 5:
                self.reveal_tools()
            elif self.tools.isVisible() and not self.tools.geometry().adjusted(
                -6, -3, 6, 6
            ).contains(pos.toPoint()):
                self.tools.hide()
        return super().eventFilter(obj, event)

    def show_motion(self):
        title = "Отключить анимацию" if self.motion else "Включить анимацию"
        self.home.toggle.setIcon(icon("pause" if self.motion else "play", "#c6b8b2"))
        self.home.toggle.setToolTip(title)
        self.home.toggle.setAccessibleName(title)

    def toggle_motion(self):
        self.motion = not self.motion
        self.preferences.setValue("motion", self.motion)
        self.preferences.sync()
        if not self.motion:
            self.entrance.finish()
            self.transitions.stop()
            self.home.fade.stop()
            self.home.effect.setEnabled(False)
            self.home.reset_response()
            self.strip.glide.stop()
            self.strip.update()
            for feedback in self.feedback.values():
                if feedback.phase is not None:
                    feedback.clear()
            for w in (
                self.tabs
                + self.home.cards
                + [self.brand, self.home.guide, self.guide_btn]
            ):
                w.gesture.stop()
                w.gesture.setCurrentTime(0)
                w.anim.stop()
                w.set_amount(float(w.underMouse()))
        self.show_motion()
        self.home.motion_state()
        for feedback in self.feedback.values():
            feedback.sync()
        for panel in self.spaces.values():
            for rim in panel.rims:
                rim.reset()
        self.home.update()
        for scene in self.findChildren(panorama.Banner):
            scene.sync()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.WindowStateChange and hasattr(self, "tools"):
            full = self.isFullScreen() and not self.isMinimized()
            self.exit_full.setEnabled(full or self.entrance.active)
            if full and not self.entrance.active:
                QTimer.singleShot(0, self.reveal_tools)
            else:
                self.tools.hide()
                if self.isMaximized() and not self.isMinimized():
                    QTimer.singleShot(0, self.from_maximized)
        if e.type() in (
            QEvent.Type.ActivationChange,
            QEvent.Type.WindowStateChange,
        ) and hasattr(self, "home"):
            self.home.motion_state()
            self.entrance.sync()
            for feedback in self.feedback.values():
                feedback.sync()

    def create(self, i, restore=True):
        if i == 1:
            from downloader.main import HOME, Window

            HOME.mkdir(parents=True, exist_ok=True)
            lock = QLockFile(str(HOME / "running.lock"))
            if not lock.tryLock(0):
                raise ValueError(
                    "Закройте отдельное окно RanobeLib Downloader, чтобы открыть его библиотеку в Студии."
                )
            panel = Window()
            self.down_lock = lock
            menu = panel.menu.menu()
            panel.transfer_actions.append(menu.addSeparator())
            for which in (2, 3, 5):
                act = menu.addAction(
                    {
                        2: "Открыть в сборщике",
                        3: "Открыть в редакторе",
                        5: "Добавить в публикацию…",
                    }[which]
                )
                act.triggered.connect(lambda _, j=which: self.from_library(j))
                panel.transfer_actions.append(act)
        elif i == 2:
            from novel_translator.main import HOME, Window

            HOME.mkdir(parents=True, exist_ok=True)
            panel = Window()
        elif i == 3:
            from editor.main import UIHOME, Window

            UIHOME.mkdir(parents=True, exist_ok=True)
            panel = Window(restore=restore)
        elif i == 5:
            from publisher.ui import Window

            panel = Window(ROOT, self.preferences)
        else:
            raise ValueError("Неизвестный раздел")
        panel.setParent(self.stack, Qt.WindowType.Widget)
        panel.activity.connect(self.update_activity)
        feedback = self.feedback[i]
        panel.completed.connect(feedback.complete)
        if i == 5:
            panel.sent_fraction.connect(feedback.track)
        else:
            bar = panel.bar if i == 1 else panel.progress
            bar.valueChanged.connect(
                lambda value: feedback.track(value / max(1, bar.maximum()))
            )
        self.fx.bind(panel, i)
        self.spaces[i] = panel
        self.stack.addWidget(panel)
        return panel

    def switch(self, i, restore=True):
        if self.closing:
            return None
        self.entrance.finish()
        if self.index == i:
            self.guide_btn.setChecked(i == 4)
            return self.guide if i == 4 else self.spaces.get(i)
        try:
            if i == 4:
                if self.guide is None:
                    from guide import Guide

                    self.guide = Guide(self)
                    self.stack.addWidget(self.guide)
                target = self.guide
            else:
                target = (
                    self.home
                    if not i
                    else self.spaces.get(i) or self.create(i, restore)
                )
        except Exception as ex:
            message(self, "Не удалось открыть раздел", str(ex))
            return None
        direction = 1 if self.index == 0 else -1 if i == 0 else 0
        shot = self.transitions.capture(
            self.root if direction else self.stack, direction
        )
        self.index = i
        self.guide_btn.setChecked(i == 4)
        self.strip.setVisible(bool(i))
        self.stack.setCurrentWidget(target)
        self.setWindowTitle((MODES[i - 1][0] + "   ·   " if i else "") + APPNAME)
        self.strip.select(
            next((tab for tab in self.tabs if tab.i == i), None),
            self.motion and not direction,
        )
        for tab in self.tabs:
            tab.current = i == tab.i
            tab.update()
            tab.change(1.0 if tab.underMouse() else 0.0)
        for k, space in self.spaces.items():
            for shortcut in space.findChildren(QShortcut):
                shortcut.setEnabled(k == i)
        if i and target.focusWidget() is None:
            target.setFocus()
        self.transitions.play(shot)
        if self.inbox.get(i):
            tasks = self.inbox[i][:]
            self.inbox[i].clear()
            for cb in tasks:
                cb()
        self.update_activity()
        if self.fx.toast.isVisible():
            self.fx.toast.raise_()
        return target

    def busy(self, i):
        w = self.spaces.get(i)
        if w is None:
            return False
        if i == 1:
            return bool(w.current or w.loader or w.pending)
        if i == 2:
            return bool(w.job)
        return w.busy

    def update_activity(self):
        # Launcher cards and workspace tabs have independent positions.
        for action in self.tabs + self.home.cards:
            busy = self.busy(action.i)
            pending = bool(self.inbox[action.i])
            if busy and not action.busy and action.kind == "tab":
                action.feedback.clear()
            if action.busy != busy or action.pending != pending:
                action.busy = busy
                action.pending = pending
                action.update()
        for feedback in self.feedback.values():
            feedback.sync()
        if self.closing and not any(self.busy(i) for i in self.spaces):
            QTimer.singleShot(0, self.close)

    def from_library(self, i):
        row = self.spaces[1].selected()
        if row and row.get("path"):
            self.open_book(Path(row["path"]), i)

    def choose_book(self, path):
        self.entrance.finish()
        n = message(
            self,
            "Открыть EPUB",
            path.name,
            ["В сборщике", "В редакторе", "В публикации"],
        )
        if n:
            self.open_book(path, (2, 3, 5)[n - 1])

    def open_book(self, path, i):
        if path.suffix.lower() != ".epub" or not path.is_file():
            return message(self, "Не удалось найти EPUB", str(path))
        if self.busy(i):
            return message(
                self,
                "В разделе ещё идёт обработка",
                "Откройте книгу после завершения операции.",
            )
        if self.inbox[i]:
            self.switch(i)
            return message(self, "Проверьте предыдущую операцию перед сменой книги.")
        w = self.spaces.get(i)
        if i == 2 and w and w.book and w.book.path != path.resolve():
            if not message(
                self,
                "Сменить оригинал?",
                "Промпт и глоссарий останутся в проекте. Сборку нужно будет запустить вручную.",
                ["Сменить"],
            ):
                return
        if i == 3 and w and w.book and w.book.path != path.resolve():
            if not message(
                self,
                "Открыть другую книгу в редакторе?",
                "Проверьте ссылку и ветку в проекте перед сверкой.",
                ["Открыть"],
            ):
                return
        w = self.switch(i, restore=False)
        if not w:
            return
        if i == 2:
            if w.ready() or w.prompt or w.gloss or w.opts.clean:
                w.auto.setChecked(False)
            w.add_files([(0, path)])
        elif i == 5:
            w.import_files([path])
        else:
            w.config["epub"] = str(path)
            w.save_config()
            w.read_book()

    def closeEvent(self, e):
        if self.outro.done:
            if self.down_lock:
                self.down_lock.unlock()
            e.accept()
            return
        if self.outro.frame is not None:
            e.ignore()
            return
        self.transitions.stop()
        active = [i for i in self.spaces if self.busy(i)]
        if active and self.pending_update:
            from shutil import rmtree

            rmtree(self.pending_update[0].parent, ignore_errors=True)
            self.pending_update = None
            e.ignore()
            message(self, "Дождись завершения текущих задач")
            return
        if active:
            e.ignore()
            if self.closing:
                return
            if not message(
                self,
                "Сейчас идёт обработка",
                ", ".join(MODES[i - 1][0] for i in active)
                + ". Дождаться остановки и закрыть Студию?",
                ["Остановить и выйти"],
            ):
                return
            self.closing = True
            self.root.setEnabled(False)
            self.setWindowTitle("Остановка задач…   ·   " + APPNAME)
            for i, w in self.spaces.items():
                if i == 1:
                    w.pending.clear()
                    if w.current:
                        w.stop()
                elif i == 2:
                    w.auto_timer.stop()
                    if w.job:
                        w.cancel_job()
                elif i == 5:
                    w.cancel()
                elif w.busy:
                    w.paused.clear()
                    w.stop.set()
            self.update_activity()
            return
        if 2 in self.spaces:
            self.spaces[2].auto_timer.stop()
        try:
            if 3 in self.spaces:
                self.spaces[3].save_config()
            if self.pending_update:
                self.preferences.sync()
                if self.preferences.status() != QSettings.Status.NoError:
                    raise OSError("Не удалось сохранить настройки Студии")
        except OSError as ex:
            if self.pending_update:
                from shutil import rmtree

                rmtree(self.pending_update[0].parent, ignore_errors=True)
                self.pending_update = None
                e.ignore()
                message(self, "Обновление отложено", str(ex))
                return
            if not message(
                self,
                "Не удалось сохранить настройки редактора",
                str(ex),
                ["Выйти без сохранения"],
            ):
                self.closing = False
                self.root.setEnabled(True)
                e.ignore()
                return
        # Run the visual exit only after all work and save prompts are settled.
        if (
            self.motion
            and self.isVisible()
            and not self.isMinimized()
            and not self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        ):
            e.ignore()
            self.outro.begin()
            return
        if self.down_lock:
            self.down_lock.unlock()
        e.accept()


def application():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APPNAME)
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(QIcon(str(BASE / "studio.ico")))
    ROOT.mkdir(exist_ok=True, parents=True)
    apply(app, ROOT)
    return app
