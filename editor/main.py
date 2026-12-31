"""RanobeLib Editor 5. Windows desktop application."""

import csv
from interaction import defer
from transitions import fade_page
import io
import json
import os
import sys
import threading
import time
import traceback
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QGridLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from editor.book import Book, check
from editor.engine import Engine
from editor.service import Client, Project, Stopped, resolve
from editor.storage import (
    BLOCK,
    DEFAULT,
    DONE,
    DRY,
    ERROR,
    HOLD,
    HOME,
    PENDING,
    QUEUED,
    PLAN,
    REVIEW,
    SAME,
    SKIP,
    UNDO,
    UNKNOWN,
    WAIT,
    WRITE,
    Store,
    now,
)
from editor.style import (
    ACC,
    INK,
    MINT,
    MUTED,
    Badge,
    Banner,
    box,
    btn,
    cell,
    combo,
    field,
    icon,
    label,
    layout,
    row,
    style,
    table,
    value,
)
from editor.sync import Options, atomic, store_json
from editor.views import (
    PROFILES,
    Compare,
    ProjectDialog,
    Settings,
    ask,
    image_widget,
    profile_changed,
    tip,
    warn,
)

VERSION = "5.1.0"
UIHOME = Path(os.environ.get("RLE_TEST_HOME", HOME))
PAGES = ["Главы", "Иллюстрации", "На проверку", "Реестр", "История"]
SYMBOLS = [
    "list-bullets",
    "image",
    "warning-circle",
    "shield-check",
    "clock-counter-clockwise",
]


def plural(n):
    return (
        "глава"
        if n % 10 == 1 and n % 100 != 11
        else "главы"
        if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
        else "глав"
    )


def openpath(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def selected(t):
    return sorted(value(t, i.row()) for i in t.selectionModel().selectedRows())


def fit(win, w, h):
    s = win.screen().availableGeometry()
    win.resize(min(w, s.width() - 34), min(h, s.height() - 46))


class Worker(QThread):
    progress = pyqtSignal(int, str, str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn
        self.error = None
        self.result = None

    def run(self):
        try:
            self.result = self.fn()
        except Stopped:
            self.error = "Остановлено"
        except Exception as ex:
            self.error = str(ex) or type(ex).__name__
            if os.environ.get("RLE_TEST_HOME"):
                traceback.print_exc()


class Window(QMainWindow):
    activity = pyqtSignal()
    completed = pyqtSignal()

    def __init__(self, restore=True):
        super().__init__()
        self.setWindowTitle("RanobeLib Editor   •   " + VERSION)
        self.setMinimumSize(900, 565)
        fit(self, 1280, 852)
        self.store = Store(UIHOME)
        self.cfgfile = UIHOME / "settings5.json"
        self.config = {}
        self.token = ""
        self.book = None
        self.key = ""
        self.records = {}
        self.job = None
        self.options = Options()
        self.busy = False
        self.worker = None
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.indexes = {}
        self.page = 0
        self.gallery_page = 0
        self.hold_rows = []
        try:
            src = self.cfgfile if self.cfgfile.exists() else UIHOME / "settings.json"
            raw = json.loads(src.read_text("utf-8-sig"))
            self.config = {
                k: v
                for k, v in raw.items()
                if k
                in (
                    "url",
                    "team",
                    "volume",
                    "branch_id",
                    "epub",
                    "reports_dir",
                    "from",
                    "to",
                )
            }
            self.options = (
                Options(**raw["opts"])
                if "opts" in raw
                else Options(
                    delay=max(1, float(raw.get("interval", 1))),
                    captions="Описание"
                    if raw.get("captions") == "description"
                    else "Абзац",
                )
            )
        except (OSError, ValueError, TypeError):
            pass
        self.config.setdefault("reports_dir", str(DEFAULT))
        self.base = QWidget()
        self.setCentralWidget(self.base)
        shell = layout(True, self.base, 0)
        self.rail = box("rail")
        self.rail.setFixedWidth(198)
        shell.addWidget(self.rail)
        nav = layout(False, self.rail, 5, (13, 22, 13, 18))
        self.tabs = []
        for i, name in enumerate(PAGES):
            if i == 2:
                nav.addSpacing(14)
            b = btn(name, lambda i=i: self.navigate(i), SYMBOLS[i], "nav")
            b.setCheckable(True)
            b.setIconSize(QSize(20, 20))
            nav.addWidget(b)
            self.tabs.append(b)
        nav.addStretch()
        self.settingsbtn = btn("Настройки", self.settings, "sliders-horizontal", "nav")
        self.mapbtn = btn("Сверить список", self.list_only, "clipboard-text", "nav")
        self.folderbtn = btn("Отчёты", self.open_reports, "folder-open", "nav")
        self.mapbtn.setToolTip(
            "Сверить номера и уточнить названия выбранного диапазона в вашей ветке. Для части глав нужны отдельные запросы."
        )
        nav.addWidget(self.mapbtn)
        nav.addWidget(self.folderbtn)
        nav.addWidget(self.settingsbtn)
        nav.addSpacing(7)
        nav.addWidget(box("rule"))
        nav.addSpacing(10)
        self.token_state = label("", 12, MUTED)
        self.connectbtn = btn("API-токен", self.project_dialog, "key", "nav")
        nav.addWidget(self.connectbtn)
        nav.addLayout(row(4, self.token_state, None))
        self.body = layout(False, gap=14, m=(24, 18, 24, 17))
        shell.addLayout(self.body, 1)
        self.title = label("Главы", 24, INK, True)
        self.project_meta = label("", 13, MUTED)
        self.editbtn = btn("Проект", self.project_dialog, "pencil-simple")
        self.body.addLayout(row(self.title, None, self.project_meta, self.editbtn))
        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.make_library()
        self.make_gallery()
        self.make_holds()
        self.make_history()
        self.make_footer()
        self.navigate(0)
        self.setAcceptDrops(True)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.project_dialog)
        QShortcut(
            QKeySequence("Ctrl+F"), self, activated=lambda: self.search.setFocus()
        )
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.settings)
        self.load_config()
        if restore and self.config.get("epub") and Path(self.config["epub"]).is_file():
            self.read_book()
        else:
            self.banner.setbook(None)
            self.message("Выберите проект или перетащите EPUB в окно")

    def make_library(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 13)
        self.banner = Banner()
        v.addWidget(self.banner)
        self.a = field("", self.config.get("from", "1"))
        self.b = field("", self.config.get("to", "100"))
        for x in (self.a, self.b):
            x.setFixedWidth(69)
            x.setMaxLength(7)
            x.setClearButtonEnabled(False)
            x.textChanged.connect(self.range_changed)
        self.allbtn = btn("Вся книга", self.all_book, kind="ghost")
        self.profile = combo(PROFILES, self.options.profile)
        self.profile.setFixedWidth(158)
        self.profile.activated.connect(self.profile_set)
        self.optsbtn = btn("", self.settings, "sliders-horizontal")
        self.optsbtn.setToolTip("Правила синхронизации, модерация и скорость")
        self.scope = QWidget()
        r = layout(True, self.scope, 9)
        r.addLayout(
            row(
                label("С главы", 13, MUTED),
                self.a,
                label("по", 13, MUTED),
                self.b,
                self.allbtn,
                None,
                label("Профиль", 13, MUTED),
                self.profile,
                self.optsbtn,
                gap=8,
            )
        )
        v.addWidget(self.scope)
        panel = box()
        v.addWidget(panel, 1)
        pane = layout(False, panel, 0, (1, 1, 1, 1))
        self.search = field("Номер или название главы")
        self.search.setMaximumWidth(360)
        self.search.addAction(
            icon("magnifying-glass"), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self.search_updated)
        self.filterbox = combo(
            [
                "Все главы",
                "В диапазоне",
                "Есть арты",
                "С изменениями",
                "Требуют проверки",
                "На модерации",
                "Ждут отправки",
            ]
        )
        self.filterbox.currentIndexChanged.connect(self.filter)
        self.amount = label("", 12, MUTED)
        self.cmpbtn = btn(
            "Сравнить", self.inspect_selected, "arrows-left-right", "ghost"
        )
        bar = row(self.search, self.filterbox, None, self.amount, self.cmpbtn, gap=9)
        bar.setContentsMargins(12, 9, 10, 9)
        pane.addLayout(bar)
        self.table = table(
            ["№", "Название главы", "Абзацы", "Арты", "Статус", ""],
            1,
            [66, 0, 81, 68, 167, 40],
        )
        self.table.setItemDelegateForColumn(4, Badge(self.table))
        self.table.cellDoubleClicked.connect(
            lambda r, c: self.inspect(value(self.table, r))
        )
        self.table.cellClicked.connect(
            lambda r, c: self.inspect(value(self.table, r)) if c == 5 else None
        )
        pane.addWidget(self.table, 1)
        self.range_caption = label("", 12, MUTED)
        self.range_caption.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.attend = btn("Открыть план", self.view_current, "file-search")
        self.backlist = btn("Все главы", lambda: self.navigate(0), "rows")
        self.historybar = QWidget()
        l = layout(True, self.historybar)
        l.addWidget(self.range_caption)
        l.addStretch()
        l.addWidget(self.attend)
        l.addWidget(self.backlist)
        v.addWidget(self.historybar)

    def make_gallery(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 12)
        self.galsearch = field("Глава или персонаж")
        self.galsearch.setMaximumWidth(380)
        self.galsearch.textChanged.connect(lambda *_: self.gallery(0))
        self.galcount = label("", 13, MUTED)
        v.addLayout(
            row(
                self.galsearch,
                None,
                self.galcount,
                btn("", lambda: self.gallery(self.gallery_page - 1), "caret-left"),
                btn("", lambda: self.gallery(self.gallery_page + 1), "caret-right"),
            )
        )
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        v.addWidget(self.scroll, 1)

    def make_holds(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 12)
        v.addWidget(
            tip(
                "Реестр защищает главы от повторной записи. После решения модератора отметьте результат вручную. Возврат в очередь разрешает следующую обработку."
            )
        )
        self.ht = table(
            ["Глава", "ID", "Статус", "Примечание", "Изменено"],
            3,
            [78, 110, 162, 0, 166],
        )
        self.ht.setItemDelegateForColumn(2, Badge(self.ht))
        v.addWidget(self.ht)
        self.hactions = QWidget()
        h = layout(True, self.hactions)
        h.addLayout(
            row(
                btn("На сайте", self.site, "arrow-square-out"),
                btn("Статус", self.hold_action, "pencil-simple"),
                btn("Импорт 403", self.import403, "folder-open"),
                None,
                btn("Экспорт CSV", self.export, "download-simple"),
            )
        )
        v.addWidget(self.hactions)

    def make_history(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page)
        self.jt = table(
            ["Дата и время", "Проект", "Действие", "Глав", "Статус"],
            1,
            [166, 0, 122, 66, 156],
        )
        self.jt.setItemDelegateForColumn(4, Badge(self.jt))
        self.jt.cellDoubleClicked.connect(
            lambda r, c: self.history_job(value(self.jt, r))
        )
        v.addWidget(self.jt)
        self.jt.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        v.addLayout(
            row(
                btn("Папка операции", lambda: self.job_action(True), "folder-open"),
                None,
                btn("Открыть", self.job_action, "arrow-right", "primary"),
            )
        )

    def make_footer(self):
        self.body.addWidget(box("rule"))
        self.flow = label("", 12, ACC, True)
        self.flow.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.flow.hide()
        self.body.addWidget(self.flow)
        self.flow_timer = QTimer(self)
        self.flow_timer.setInterval(1000)
        self.flow_timer.timeout.connect(self.update_flow)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.body.addWidget(self.progress)
        self.note = label("", 13, INK, True)
        self.note.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.hint = label("", 12, MUTED)
        self.hint.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        status = layout(False, gap=3)
        status.addWidget(self.note)
        status.addWidget(self.hint)
        self.preview = btn("Сверить без записи", lambda: self.begin(DRY), "file-search")
        self.preview.setToolTip("Проверить диапазон без записи на сайт")
        self.start = btn("Обновить…", self.launch_write, "arrows-clockwise", "primary")
        self.pausebtn = btn("Пауза", self.pause, "pause")
        self.stopbtn = btn("Стоп", self.cancel, "stop")
        self.pausebtn.setFixedWidth(158)
        self.stopbtn.setFixedWidth(118)
        self.preview.setFixedWidth(193)
        self.start.setFixedWidth(154)
        self.body.addLayout(
            row(status, self.preview, self.start, self.pausebtn, self.stopbtn)
        )
        self.lock(False)

    def update_flow(self):
        counts = self.flow_counts
        suffix = ""
        if counts[QUEUED]:
            remaining = max(0, int(self.next_post - time.time() + 0.99))
            if remaining:
                suffix = f"    ·    Пауза заявок {remaining // 60}:{remaining % 60:02d}"
        text = f"Сохранено {counts[DONE]}    ·    Ждут отправки {counts[QUEUED]}    ·    На модерации {counts[PENDING]}    ·    Проверить {sum(counts[s] for s in (UNKNOWN, ERROR, BLOCK, REVIEW))}"
        if self.flow.width() < 710:
            text = f"Сохранено {counts[DONE]}  ·  В очереди {counts[QUEUED]}  ·  На модерации {counts[PENDING]}"
        self.flow.setText(text + suffix)
        self.flow.setToolTip(text + suffix)

    def message(self, s, sub=None):
        self.note.setText(s)
        self.note.setToolTip(s)
        if sub is not None:
            self.hint.setText(sub)
            self.hint.setToolTip(sub)

    def task(self, fn, ok, err=None, operation=False, progress=None):
        if self.busy:
            return
        self.worker = w = Worker(fn, self)
        self.stop.clear()
        self.paused.clear()
        self.lock(True, operation)

        def end():
            self.lock(False)
            if getattr(self.window(), "closing", False):
                w.deleteLater()
                return
            if w.error:
                if err:
                    err(w.error)
                else:
                    self.message("Не удалось завершить", w.error)
                    warn(self, w.error)
            else:
                try:
                    ok(w.result)
                except Exception as ex:
                    warn(self, ex)
            w.deleteLater()

        w.progress.connect(progress or self.tick)
        w.finished.connect(end)
        w.start()

    def lock(self, b, operation=False):
        self.busy = b
        self.activity.emit()
        for w in [
            self.settingsbtn,
            self.connectbtn,
            self.editbtn,
            self.mapbtn,
            self.scope,
            self.hactions,
            self.start,
            self.preview,
        ]:
            w.setEnabled(not b)
        self.start.setEnabled(not b and bool(self.book))
        self.preview.setEnabled(not b and bool(self.book))
        self.start.setVisible(not operation)
        self.preview.setVisible(not operation)
        self.pausebtn.setVisible(operation)
        self.stopbtn.setVisible(operation)
        self.progress.setVisible(operation)
        self.attend.setEnabled(bool(self.key) and not b)
        if not b:
            self.flow_timer.stop()
            self.flow.hide()
        if operation:
            self.pausebtn.setText("  Пауза")
            self.pausebtn.setIcon(icon("pause"))

    def cancel(self):
        self.stop.set()
        self.message("Остановка после текущего запроса…")

    def pause(self):
        if self.paused.is_set():
            self.paused.clear()
            self.pausebtn.setText("  Пауза")
            self.pausebtn.setIcon(icon("pause"))
        else:
            self.paused.set()
            self.pausebtn.setText("  Продолжить")
            self.pausebtn.setIcon(icon("play"))
            self.message("Пауза после текущего запроса")

    def wait(self, s):
        end = time.monotonic() + s
        while self.paused.is_set() or time.monotonic() < end:
            if self.stop.wait(0.1):
                raise Stopped()
        if self.stop.is_set():
            raise Stopped()

    @fade_page("page")
    def navigate(self, i):
        self.page = i
        for j, t in enumerate(self.tabs):
            t.setChecked(j == i)
            t.setIcon(icon(SYMBOLS[j], ACC if j == i else MUTED))
        self.title.setText(PAGES[i])
        self.stack.setCurrentIndex([0, 1, 0, 2, 3][i])
        self.scope.setVisible(i == 0)
        self.banner.setVisible(i == 0)
        self.historybar.setVisible(bool(self.key) or i == 2)
        if i == 2 and not self.key:
            self.range_caption.setText(
                "Нет активной сверки текста. Прошлые операции доступны в истории."
            )
        self.backlist.setVisible(i == 2)
        self.attend.setEnabled(bool(self.key))
        if i in (0, 2):
            self.filterbox.setCurrentIndex(4 if i == 2 else 1)
            self.filterbox.setEnabled(i != 2)
            self.filter()
        elif i == 1:
            self.gallery(0)
        elif i == 3:
            self.holds()
        else:
            self.history()

    def load_config(self):
        self.token_state.setText(
            "  ●  " + ("Токен введён" if self.token else "Без токена")
        )
        self.token_state.setStyleSheet(
            "font-size:12px;color:" + (MINT if self.token else MUTED)
        )
        self.project_meta.setText(
            "Ветка "
            + str(self.config.get("branch_id") or "авто")
            + "    /    Том "
            + str(self.config.get("volume") or "все")
            if self.config.get("url")
            else "Локальная книга"
        )
        self.range_changed()

    def save_config(self):
        self.config.update(
            {
                "from": self.a.text(),
                "to": self.b.text(),
                "opts": asdict(self.options),
            }
        )
        store_json(self.cfgfile, self.config)

    def project(self):
        c = self.config
        return Project.parse(
            c.get("url", ""),
            c.get("team", ""),
            c.get("volume", ""),
            str(c.get("branch_id") or ""),
        )

    def project_dialog(self):
        if self.busy:
            return
        dialog = ProjectDialog(self)
        if dialog.exec():
            old = dict(self.config)
            self.config.update(dialog.result_config)
            self.token = dialog.token.text().strip()
            self.load_config()
            self.save_config()
            fields = ("epub", "branch_id", "team", "volume")
            if (
                self.book
                and self.book.path == Path(self.config["epub"]).resolve()
                and self.book.stamp() == self.book.signature
                and all(old.get(f) == self.config.get(f) for f in fields)
                and old.get("url", "").split("?")[0]
                == self.config.get("url", "").split("?")[0]
            ):
                return
            self.read_book()

    def settings(self):
        if self.busy:
            return
        dialog = Settings(self)
        if dialog.exec():
            self.options = dialog.options()
            self.profile.setCurrentText(self.options.profile)
            self.save_config()
            self.range_changed()

    def profile_set(self, i):
        self.options.profile = PROFILES[i]
        profile_changed(self.options)
        self.save_config()
        self.range_changed()
        if i == 3:
            self.settings()

    def read_book(self):
        path = self.config.get("epub")
        self.book = None
        self.records = {}
        self.key = ""
        self.job = None
        self.banner.setbook(None)
        self.table.setRowCount(0)
        self.indexes.clear()
        self.search.clear()
        self.navigate(0)
        self.start.setText("  Обновить…")
        self.message("Читаю книгу…", Path(path).name)

        def loaded(b):
            self.book = b
            self.banner.setbook(b)
            if not self.a.text().isdecimal() or int(self.a.text()) not in b:
                self.a.setText(str(min(b)))
            if not self.b.text().isdecimal() or int(self.b.text()) > max(b):
                self.b.setText(str(max(b)))
            self.lock(False)
            self.populate()
            self.range_changed()
            self.navigate(0)
            self.filterbox.setCurrentIndex(1)

        self.task(lambda: Book(path), loaded)

    def populate(self):
        t = self.table
        t.setUpdatesEnabled(False)
        t.setRowCount(len(self.book))
        self.indexes.clear()
        for r, (n, ch) in enumerate(self.book.items()):
            self.indexes[n] = r
            cell(t, r, 0, n, MUTED, n)
            cell(t, r, 1, ch.name or "Без названия")
            cell(t, r, 2, len(ch.lines), MUTED)
            x = cell(
                t,
                r,
                3,
                str(len(ch.art)) if ch.art else "—",
                ACC if ch.art else "#84332c",
            )
            if ch.art:
                x.setIcon(icon("image", ACC))
            cell(t, r, 4, "Из EPUB", MUTED)
            cell(t, r, 5, "").setIcon(icon("caret-right", "#998480"))
        t.setUpdatesEnabled(True)
        self.filter()
        if self.a.text().isdigit() and int(self.a.text()) in self.indexes:
            t.scrollToItem(
                t.item(self.indexes[int(self.a.text())], 0),
                QAbstractItemView.ScrollHint.PositionAtTop,
            )

    def all_book(self):
        if self.book:
            self.a.setText(str(min(self.book)))
            self.b.setText(str(max(self.book)))
            self.filterbox.setCurrentIndex(0)

    def range_changed(self):
        if not hasattr(self, "note"):
            return
        self.start.setText("  Открыть план" if self.using_plan() else "  Обновить…")
        if self.book and self.a.text().isdecimal() and self.b.text().isdecimal():
            count = sum(
                int(self.a.text()) <= n <= int(self.b.text()) for n in self.book
            )
            self.message(
                f"Выбрано   {count} {plural(count)}",
                f"Арты · {self.options.mode}    /    Модерация "
                + ("вкл." if self.options.moderate else "выкл."),
            )
            if self.filterbox.currentIndex() == 1:
                self.filter()

    def search_updated(self, text):
        if text and self.filterbox.currentIndex() == 1:
            self.filterbox.setCurrentIndex(0)
        self.filter()

    def filter(self):
        if not self.book:
            return
        q = self.search.text().casefold().strip()
        i = self.filterbox.currentIndex()
        min_n = int(self.a.text()) if self.a.text().isdecimal() else 0
        max_n = int(self.b.text()) if self.b.text().isdecimal() else 0
        shown = 0
        self.table.setUpdatesEnabled(False)
        for n, r in self.indexes.items():
            ch = self.book[n]
            rec = self.records.get(n, {})
            state = rec.get("state")
            ok = not q or q in ch.name.casefold() or str(n) == q
            ok = (
                ok
                and (
                    True,
                    min_n <= n <= max_n,
                    bool(ch.art),
                    state in (PLAN, DONE, REVIEW, PENDING, QUEUED)
                    or rec.get("renamed", False),
                    state in (REVIEW, BLOCK, SKIP, UNKNOWN, ERROR, "Не сверено"),
                    state == PENDING,
                    state == QUEUED,
                )[i]
            )
            self.table.setRowHidden(r, not ok)
            shown += int(ok)
        self.table.setUpdatesEnabled(True)
        self.amount.setText(f"{shown} из {len(self.book)}")
        if not shown:
            self.amount.setText("Нет глав")

    def gallery(self, page):
        q = self.galsearch.text().casefold().strip()
        arts = [
            (n, a)
            for n, c in (self.book or {}).items()
            for a in c.art
            if not q
            or q in (a["caption"] + " " + a["alt"] + " " + c.name).casefold()
            or q == str(n)
        ]
        self.gallery_page = max(0, min(page, (len(arts) - 1) // 12))
        start = self.gallery_page * 12
        self.galcount.setText(
            f"{start + 1}–{min(start + 12, len(arts))} из {len(arts)}"
            if arts
            else "Нет иллюстраций"
        )
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(1, 1, 12, 6)
        grid.setSpacing(12)
        cols = max(3, min(6, (self.width() - 250) // 188))
        for i, (n, im) in enumerate(arts[start : start + 12]):
            fr = box()
            fr.setMinimumWidth(140)
            v = layout(False, fr, 6, 9)
            pic = image_widget(self.book.bytes(im["src"]), 151, 200)
            v.addWidget(pic, 0, Qt.AlignmentFlag.AlignCenter)
            cap = im["caption"] or im["alt"] or Path(im["src"]).name
            name = label(cap, 13, INK, True)
            name.setToolTip(cap)
            name.setWordWrap(True)
            name.setMinimumHeight(36)
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            v.addWidget(name)
            v.addWidget(label(f"Глава {n}   ·   Абзац {im['pos']}", 12, ACC))
            fr.setCursor(Qt.CursorShape.PointingHandCursor)
            fr.mousePressEvent = lambda e, n=n: self.inspect(n, True)
            grid.addWidget(fr, i // cols, i % cols)
        for j in range(cols):
            grid.setColumnStretch(j, 1)
        grid.setRowStretch(5, 1)
        self.scroll.setWidget(body)

    def holds(self):
        try:
            p = self.project()
            self.hold_rows = self.store.holds(p)
        except ValueError:
            self.hold_rows = []
        t = self.ht
        t.setRowCount(len(self.hold_rows))
        for r, v in enumerate(self.hold_rows):
            cell(t, r, 0, v["n"], INK, r)
            cell(t, r, 1, v["cid"], MUTED)
            cell(t, r, 2, v["state"])
            reason = v["reason"]
            if v["state"] == QUEUED:
                reason = reason.split()[0] + "  ·  Продолжите через историю"
            cell(t, r, 3, reason, MUTED)
            cell(t, r, 4, v["changed"], MUTED)

    def site(self):
        if not selected(self.ht):
            return
        p = self.project()
        item = self.hold_rows[selected(self.ht)[0]]
        v = p.volume
        if not v:
            try:
                v = self.store.load(item["reason"].split()[0], item["n"])["row"][
                    "volume"
                ]
            except Exception:
                return warn(self, "Укажите номер тома в проекте.")
        QDesktopServices.openUrl(QUrl(p.page(dict(volume=v, number=item["n"]))))

    def hold_action(self):
        idx = selected(self.ht)
        if not idx:
            return warn(self, "Выберите главы в реестре.")
        from PyQt6.QtWidgets import QInputDialog

        s, ok = QInputDialog.getItem(
            self,
            "Состояние главы",
            "Установить статус",
            [PENDING, "Готово", REVIEW, "Вернуть в очередь"],
            0,
            False,
        )
        if not ok:
            return
        if s == "Вернуть в очередь" and not ask(
            self,
            "Разрешить повторное обновление?",
            f"Глав в списке — {len(idx)}. Убедитесь, что на сайте нет ожидающих заявок.",
        ):
            return
        for r in idx:
            v = self.hold_rows[r]
            self.store.mark(
                self.project(),
                v["n"],
                v["cid"],
                None if s == "Вернуть в очередь" else s,
                v["reason"],
            )
        self.holds()

    def import403(self):
        try:
            p = self.project()
            path = QFileDialog.getOpenFileName(
                self,
                "Импорт 403",
                self.config["reports_dir"],
                "denied_403.jsonl (denied_403.jsonl)",
            )[0]
            if not path:
                return
            importrows = [
                json.loads(line)
                for line in Path(path).read_text("utf-8-sig").splitlines()
                if line.strip()
            ]
            check(
                all(
                    type(x["chapter"]) == int
                    and type(x["id"]) == int
                    and x["http"] == 403
                    for x in importrows
                ),
                "Неверный формат отчёта",
            )
            if not ask(
                self,
                "Добавить главы в реестр?",
                f"{p.key}   ·   {len(importrows)} записей. Существующие статусы сохранятся.",
            ):
                return
            with self.store.db() as c:
                c.executemany(
                    "INSERT OR IGNORE INTO holds VALUES(?,?,?,?,?,?)",
                    [
                        (p.key, x["chapter"], x["id"], REVIEW, "Импорт 403", now())
                        for x in importrows
                    ],
                )
            self.holds()
        except Exception as e:
            warn(self, e)

    def export(self):
        path = QFileDialog.getSaveFileName(
            self, "Экспорт реестра", "Реестр.csv", "CSV (*.csv)"
        )[0]
        if path:
            s = io.StringIO()
            w = csv.writer(s, delimiter=";")
            w.writerow(["Проект", "Глава", "ID", "Статус", "Причина", "Дата"])
            for item in self.hold_rows:
                w.writerow(item.values())
            atomic(path, s.getvalue().encode("utf-8-sig"))

    def history(self):
        jobs = self.store.jobs()
        self.jt.setRowCount(len(jobs))
        for r, j in enumerate(jobs):
            cell(self.jt, r, 0, j["started"], MUTED, j["id"])
            pp = Project(**json.loads(j["project"]))
            cell(self.jt, r, 1, pp.slug.split("--")[-1] + f"  /  {pp.bid or 'main'}")
            cell(self.jt, r, 2, j["kind"])
            cell(self.jt, r, 3, j["count"], MUTED)
            cell(self.jt, r, 4, j["state"])

    def open_reports(self):
        path = Path(self.job["folder"] if self.job else self.config["reports_dir"])
        path.mkdir(parents=True, exist_ok=True)
        openpath(path)

    def job_action(self, folder=False):
        items = selected(self.jt)
        if not items:
            return warn(self, "Выберите операцию в истории.")
        if folder:
            openpath(self.store.job(items[0])["folder"])
        else:
            self.history_job(items[0])

    def view_current(self):
        if self.key:
            self.history_job(self.key)

    def inspect_selected(self):
        idx = selected(self.table)
        if idx:
            self.inspect(idx[0])
        else:
            warn(self, "Выберите главу в таблице.")

    def inspect(self, n, art=False, key=None):
        try:
            k = key or self.key
            plan = (
                self.store.load(k, n) if k and self.store.file(k, n).exists() else None
            )
            if key and not plan:
                return warn(self, "Для этой главы нет подготовленной версии.")
            Compare(self, n, plan, art, self.records.get(n, {}).get("site")).exec()
        except Exception as ex:
            warn(self, ex)

    def history_job(self, key):
        if defer(self, lambda: self.history_job(key)):
            return
        if self.busy:
            return warn(self, "Дождитесь завершения операции или нажмите «Стоп».")
        job = self.store.job(key)
        records = self.store.rows(key)
        dialog = QDialog(self)
        dialog.setWindowTitle("Операция   /   " + job["started"])
        fit(dialog, 1000, 690)
        v = layout(False, dialog, 12, 17)
        p = Project(**json.loads(job["project"]))
        v.addWidget(label(job["kind"] + "   ·   " + job["started"], 20, INK, True))
        v.addWidget(
            tip(
                f"{p.slug}    /    Ветка {p.bid or 'основная'}    /    {Path(job['path']).name}"
            )
        )
        t = table(
            ["Глава", "Статус", "Сходство", "Изменения и пояснения"],
            3,
            [78, 160, 91, 0],
        )
        t.setItemDelegateForColumn(1, Badge(t))
        t.setRowCount(len(records))
        for i, (n, r) in enumerate(records.items()):
            cell(t, i, 0, n, INK, n)
            cell(t, i, 1, r["state"])
            cell(t, i, 2, str(r["score"]) + " %" if r["score"] != None else "—", MUTED)
            cell(t, i, 3, r["detail"], MUTED)
        t.cellDoubleClicked.connect(lambda r, c: self.inspect(value(t, r), key=key))
        v.addWidget(t, 1)
        totals = Counter(x["state"] for x in records.values())
        v.addWidget(tip("   ·   ".join(f"{s} {v}" for s, v in totals.items())))
        if totals[QUEUED]:
            v.addWidget(
                tip(
                    "«Продолжить» обработает очередь заявок и оставшиеся главы. Подтверждённые заявки повторно не отправляются."
                )
            )
        opt = Options(**json.loads(job["options"]))
        v.addWidget(
            tip(
                f"Сохранённый план   ·   {opt.profile}   ·   Арты — {opt.mode}   ·   Модерация {'вкл.' if opt.moderate else 'выкл.'}"
            )
        )
        v.addWidget(
            tip(
                "Двойной щелчок открывает сравнение. Для нескольких глав используйте Ctrl или Shift. Главы с риском требуют отдельного выбора."
            )
        )

        def go(mode, allrows=False):
            if mode == "resume":
                dialog.accept()
                self.begin(job["kind"], resume=key)
                return
            eligible = (DONE,) if mode == UNDO else (PLAN, REVIEW)
            nums = [
                n
                for n in (list(records) if allrows else selected(t))
                if records[n]["state"] in eligible
                and (not allrows or mode == UNDO or records[n]["risk"] == 0)
            ]
            if not nums:
                return warn(
                    dialog,
                    "Нет подходящих глав. Выберите строки с доступным действием.",
                )
            dialog.accept()
            self.begin(mode, base=key, nums=nums)

        bar = row(btn("Отчёт", lambda: openpath(job["folder"]), "folder-open"), None)
        states = [r["state"] for r in records.values()]
        if any(s in states for s in (WAIT, ERROR, UNKNOWN, QUEUED)):
            bar.addWidget(btn("Продолжить", lambda: go("resume"), "play"))
        if REVIEW in states or PLAN in states:
            bar.addWidget(btn("Применить выбор…", lambda: go(WRITE)))
            bar.addWidget(
                btn("Без риска…", lambda: go(WRITE, True), "check", "primary")
            )
        if DONE in states:
            bar.addWidget(btn("Откатить выбор…", lambda: go(UNDO)))
            bar.addWidget(btn("Откатить все…", lambda: go(UNDO, True)))
        v.addLayout(bar)
        dialog.exec()

    def using_plan(self):
        return bool(
            self.job
            and self.job["kind"] == DRY
            and self.records
            and self.a.text().isdecimal()
            and self.b.text().isdecimal()
            and min(self.records) == int(self.a.text())
            and max(self.records) == int(self.b.text())
        )

    def launch_write(self):
        if self.using_plan():
            self.view_current()
        else:
            self.begin(WRITE)

    def list_only(self):
        if not self.book or self.busy:
            return
        try:
            p = self.project()
            check(
                self.a.text().isdecimal() and self.b.text().isdecimal(),
                "Укажите номера глав.",
            )
            lo, hi = int(self.a.text()), int(self.b.text())
            check(
                min(self.book) <= lo <= hi <= max(self.book),
                "Диапазон вне границ книги.",
            )
            self.save_config()
        except Exception as e:
            return warn(self, e)
        api = Client(self.token, self.wait)

        def work():
            pp = resolve(p, api.branches(p))
            return pp, api.chapters(pp)

        def show(result):
            pp, rows = result
            if pp != p:
                self.config["branch_id"] = pp.bid
                self.save_config()
                self.load_config()
            self.key = ""
            self.records = {}
            self.job = None
            self.navigate(0)
            self.search.clear()
            self.start.setText("  Обновить…")
            pending = {
                (h["n"], h["cid"])
                for h in self.store.holds(pp)
                if h["state"] == PENDING
            }
            todo = []
            branch = str(pp.bid or "основная")

            def display(n, state, detail, **extra):
                x = self.table.item(self.indexes[n], 4)
                x.setText(state)
                x.setToolTip(detail)
                self.records[n] = dict(state=state, detail=detail, **extra)

            def title(n, name):
                target = self.book[n].name
                diff = name != target
                cid = rows[n]["id"]
                state = "Другое название" if diff else "Название верно"
                detail = f"Ветка {branch}   ·   ID {cid}\nСайт — {name or 'Без названия'}\nEPUB — {target or 'Без названия'}"
                if (n, cid) in pending or (n, 0) in pending:
                    detail += "\nВ реестре есть заявка на модерацию."
                    if diff:
                        state = PENDING
                display(n, state, detail, site=name, renamed=diff)

            selected = [n for n in self.indexes if lo <= n <= hi]
            for n in self.indexes:
                if n not in rows:
                    display(n, SKIP, "Нет однозначного соответствия")
                elif not lo <= n <= hi:
                    display(n, "Номер найден", "Название вне диапазона сверки")
                elif rows[n]["site"] == self.book[n].name:
                    title(n, rows[n]["site"])
                else:
                    # Missing branch title or a possible change in the catalogue.
                    display(n, "Не сверено", "Нужно прочитать главу выбранной ветки")
                    todo.append(n)
            self.filter()

            def summary(reason=""):
                results = [self.records[n] for n in selected]
                checked = sum("site" in r for r in results)
                changes = sum(r.get("renamed", False) for r in results)
                waiting = sum(r["state"] == PENDING for r in results)
                self.filter()
                self.message(
                    f"Названия   ·   Сверено {checked} из {len(results)}   ·   Отличий {changes}",
                    reason
                    or f"Из них на модерации {waiting}   /   Ветка {branch}   /   Без проверки текста и артов",
                )

            if not todo:
                summary()
                return
            delay = self.options.delay
            self.progress.setRange(0, len(todo))
            self.progress.setValue(0)
            self.message(
                f"Уточняю названия   ·   Ветка {branch}",
                f"Осталось проверить {len(todo)} глав",
            )

            def verify():
                for i, n in enumerate(todo):
                    self.wait(delay if i else 0)
                    try:
                        actual, _ = api.read(pp, rows[n])
                    except ValueError as ex:
                        self.worker.progress.emit(n, ERROR, str(ex))
                    else:
                        self.worker.progress.emit(n, SAME, actual["name"])

            def progress(n, state, detail):
                if state == ERROR:
                    display(n, ERROR, detail)
                else:
                    title(n, detail)
                done = self.progress.value() + 1
                self.progress.setValue(done)
                self.message(
                    f"Уточняю названия   ·   {done} из {len(todo)}",
                    f"Ветка {branch}   /   Глава {n}",
                )

            self.task(
                verify, lambda _: summary(), summary, operation=True, progress=progress
            )

        self.message("Сверяю номера и названия…", f"Главы {lo}–{hi}   /   Без записи")
        self.task(work, show, self.fail)

    def begin(self, kind, base="", nums=None, resume=""):
        if self.busy:
            return
        try:
            src = self.store.job(base or resume) if base or resume else None
            p = self.project()
            opt = replace(self.options)
            book = self.book
            check(kind == DRY or self.token, "Введите API-токен в разделе «Проект».")
            if src:
                pp = Project(**json.loads(src["project"]))
                check(
                    p == pp,
                    "Выберите тот же проект, команду, ветку и том, что в истории.",
                )
                opt = Options(**json.loads(src["options"]))
                if kind == UNDO:
                    opt.fast = False
                    opt.moderate = self.options.moderate
                if resume:
                    nums = [
                        n
                        for n, x in self.store.rows(resume).items()
                        if x["state"] in (ERROR, UNKNOWN, WAIT, QUEUED)
                    ]
                if kind != UNDO:
                    check(
                        book and src["hash"] == book.digest,
                        "Откройте исходный EPUB этой операции.",
                    )
            else:
                check(book is not None, "Откройте книгу EPUB.")
                check(
                    self.a.text().isdecimal() and self.b.text().isdecimal(),
                    "Укажите целые номера глав",
                )
                lo, hi = int(self.a.text()), int(self.b.text())
                check(
                    min(book) <= lo <= hi <= max(book) and hi - lo <= 50000,
                    "Диапазон вне границ книги.",
                )
                nums = list(range(lo, hi + 1))
            check(nums, "Нет выбранных глав.")
            if kind != UNDO and book.identifier.startswith("ranobelib-"):
                check(
                    book.identifier == "ranobelib-" + str(p.mid),
                    "Идентификатор книги в EPUB не совпадает с проектом.",
                )
            self.save_config()

            def ready(actual):
                if kind != DRY and defer(self, lambda: ready(actual)):
                    return
                if p != actual:
                    self.config["branch_id"] = actual.bid
                    self.load_config()
                    self.save_config()
                if kind != DRY:
                    scope = ", ".join(map(str, nums[:12])) + (
                        "…" if len(nums) > 12 else ""
                    )
                    detail = f"{actual.slug}\nВетка {actual.bid or 'основная'}   ·   Том {actual.volume or 'все'}   ·   Команда {actual.team or 'по ветке'}\nГлавы {scope}\n"
                    if kind == UNDO:
                        detail += "Восстановить сохранённые версии. Более поздние изменения останутся нетронутыми."
                    else:
                        detail += f"\nИсточник — {book.path.name}\nНазвание из EPUB — {'да' if opt.titles else 'нет'}\nАрты — {opt.mode}. Подписи — {opt.captions}."
                        if opt.mode == "Синхронизация":
                            detail += "\nВсе лишние арты сайта будут удалены по EPUB."
                    if opt.fast:
                        detail += (
                            "\nУскоренный режим. Не редактируйте главы параллельно."
                        )
                    if opt.moderate:
                        detail += (
                            "\nВключена автоматическая отправка замен на модерацию."
                        )
                    if base and kind != UNDO:
                        detail += "\nБудут применены выбранные версии из истории, включая отмеченные предупреждения."
                    if not ask(
                        self,
                        f"{kind} на сайте   ·   {len(nums)} {plural(len(nums))}",
                        detail,
                    ):
                        return
                key = resume or self.store.create(
                    actual,
                    opt,
                    src["path"] if src else book.path,
                    src["hash"] if src else book.digest,
                    nums,
                    self.config["reports_dir"],
                    kind,
                    base,
                )
                self.execute(key, book)

            if src:
                ready(p)
            else:
                self.message("Проверяю ветку и команду…")
                api = Client(self.token, self.wait)
                self.task(lambda: resolve(p, api.branches(p)), ready, self.fail)
        except Exception as ex:
            warn(self, ex)

    def fail(self, s):
        from workspace_fx import notify
        notify(self,"Редактор · Операция прервана","error")
        self.message("Операция прервана", s)
        if self.key:
            self.refresh_rows()
        if s != "Остановлено":
            warn(self, s)

    def execute(self, key, book):
        self.key = key
        self.job = self.store.job(key)
        self.store.finish(key, "В работе")
        self.records = self.store.rows(key)
        self.progress.setRange(0, len(self.records))
        self.done_ids = {
            n
            for n, x in self.records.items()
            if x["state"] not in (WAIT, UNKNOWN, ERROR, QUEUED)
        }
        self.progress.setValue(len(self.done_ids))
        self.flow_counts = Counter(r["state"] for r in self.records.values())
        self.next_post = self.store.pacing()[0]
        if self.job["kind"] != DRY:
            self.update_flow()
            self.flow.show()
            self.flow_timer.start()
        self.search.clear()
        self.navigate(0)
        self.refresh_rows()
        self.filterbox.setCurrentIndex(1)
        self.message("Подготовка очереди…", self.job["kind"])
        engine = Engine(
            self.store,
            Client(self.token, self.wait),
            self.wait,
            lambda *a: self.worker.progress.emit(*a),
        )

        def end(state):
            self.refresh_rows()
            counts = Counter(r["state"] for r in self.records.values())
            summary = "   ·   ".join(f"{s} {v}" for s, v in counts.items())
            self.message(state, summary)
            if state == "Завершено" and not any(k in counts for k in (QUEUED,PENDING,UNKNOWN,REVIEW,BLOCK,ERROR)):
                self.completed.emit()
            elif state=="Завершено":
                from workspace_fx import notify
                notify(self,"Редактор · Есть главы для проверки")
            if self.page == 3:
                self.holds()
            if self.page == 4:
                self.history()
            if state != "Остановлено" and (
                self.job["kind"] == DRY
                or any(
                    k in counts
                    for k in (REVIEW, BLOCK, PENDING, UNKNOWN, ERROR, QUEUED)
                )
            ):
                self.history_job(key)

        self.task(lambda: engine.run(key, book), end, self.fail, True)

    def refresh_rows(self):
        self.records = self.store.rows(self.key)
        self.job = self.store.job(self.key)
        for n, r in self.indexes.items():
            rec = self.records.get(n, {})
            x = self.table.item(r, 4)
            x.setText(rec.get("state", "Из EPUB"))
            x.setToolTip(rec.get("detail", ""))
        self.range_caption.setText(self.job["kind"] + "   ·   " + self.job["started"])
        self.historybar.setVisible(True)
        self.attend.setEnabled(not self.busy)
        self.start.setText("  Открыть план" if self.using_plan() else "  Обновить…")
        self.filter()

    def tick(self, n, state, detail):
        if state == "Ожидание":
            if detail.startswith("Очередь заявок"):
                self.message(
                    f"Очередь заявок   ·   Глава {n}",
                    "Отправка продолжится автоматически",
                )
            else:
                self.message(
                    detail, (f"Глава {n}   ·   " if n else "") + "Ожидание сервера"
                )
            return
        if n in self.indexes:
            r = self.indexes[n]
            x = self.table.item(r, 4)
            x.setText(state)
            x.setToolTip(detail)
            self.table.scrollToItem(x)
        if state in (
            QUEUED,
            PLAN,
            DONE,
            REVIEW,
            SKIP,
            HOLD,
            ERROR,
            UNKNOWN,
            BLOCK,
            PENDING,
            SAME,
        ):
            if state != QUEUED:
                self.done_ids.add(n)
            self.progress.setValue(len(self.done_ids))
            self.flow_counts[self.records[n]["state"]] -= 1
            self.flow_counts[state] += 1
            self.records[n]["state"] = state
            self.records[n]["detail"] = detail
            if state in (QUEUED, PENDING):
                self.next_post = self.store.pacing()[0]
            self.update_flow()
            if self.filterbox.currentIndex() >= 3:
                self.filter()
        self.message(
            f"{len(self.done_ids)} из {len(self.records)}    ·    Глава {n}    ·    {state}",
            detail,
        )

    def dragEnterEvent(self, e):
        if (
            not self.busy
            and e.mimeData().hasUrls()
            and e.mimeData().urls()[0].toLocalFile().lower().endswith(".epub")
        ):
            from workspace_fx import accept_drop
            accept_drop(self,e)

    def dropEvent(self, e):
        if self.busy:
            return
        e.acceptProposedAction()
        self.config["epub"] = e.mimeData().urls()[0].toLocalFile()
        self.save_config()
        self.read_book()

    def closeEvent(self, e):
        if self.busy:
            self.stop.set()
            e.ignore()
            self.message("Дождитесь остановки и закройте окно ещё раз")
            return
        self.save_config()
        e.accept()
