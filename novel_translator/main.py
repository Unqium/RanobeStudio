"""Novel Translator 5 for Windows."""

import json
from transitions import fade_page
import os
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile

from lxml.etree import Error as XmlError
from PyQt6.QtCore import QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from novel_translator import engine, terms
from novel_translator.dialogs import (
    EPUB,
    GLOSS,
    TEXT,
    Settings,
    TextDialog,
    error,
    file_field,
    flag,
    number,
)
from novel_translator.theme import (
    ACC,
    ASSETS,
    GOLD,
    INK,
    MINT,
    MUTED,
    RED,
    Landscape,
    box,
    btn,
    cap,
    cell,
    clip,
    combo,
    glyph,
    label,
    layout,
    plural,
    row,
    style,
    table,
)

VERSION = "5.0.0"
HOME = Path(
    os.environ.get(
        "NT5_HOME",
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovelTranslator5",
    )
)
PAGES = [
    ("Сборка книги", "books"),
    ("Предпросмотр", "eye"),
    ("Проверка", "check-square"),
    ("История", "clock-counter-clockwise"),
]
INPUTS = [
    ("Оригинал", "Книга · EPUB", "book-open", ACC, "#2b100d", EPUB),
    ("Промпт", "Инструкции для ИИ", "chats", ACC, "#400b08", TEXT),
    ("Глоссарий", "Термины и их переводы", "translate", "#f44927", "#3a100d", GLOSS),
]


def open_path(path):
    if (
        not path
        or not path.exists()
        or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    ):
        raise ValueError("Не удалось открыть файл или папку. Проверьте путь.")


def panel(m=18, gap=12):
    b = box()
    return b, layout(False, b, gap, m)


class Job(QThread):
    progress = pyqtSignal(int, int, int)

    def __init__(self, parent, fn):
        super().__init__(parent)
        self.fn = fn
        self.stop = threading.Event()
        self.exception = None
        self.result = None

    def run(self):
        try:
            self.result = self.fn(self)
        except Exception as exc:  # noqa: BLE001 - carry worker errors back to the UI
            self.exception = exc


class Window(QMainWindow):
    activity = pyqtSignal()
    completed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Сборщик   ·   Ranobe Studio")
        self.setMinimumSize(930, 565)
        geo = self.screen().availableGeometry()
        self.resize(min(1110, geo.width() - 40), min(710, geo.height() - 54))
        self.job = None
        self.closing = False
        self.book = None
        self.prompt = self.gloss = ""
        self.folder = None
        self.result = None
        self.opts = engine.Options()
        self.page_data = None
        self.inputs = [""] * 3
        self.edits = []
        self.history = []
        self.auto_timer = QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.auto_timer.timeout.connect(self.start_build)
        self.setAcceptDrops(True)
        self.root = QWidget()
        self.setCentralWidget(self.root)
        outer = layout(True, self.root, 0)
        rail = box("rail")
        rail.setFixedWidth(198)
        outer.addWidget(rail)
        nav = layout(False, rail, 5, (13, 23, 13, 18))
        self.tabs = []
        for i, (name, symbol) in enumerate(PAGES):
            b = btn(name, lambda i=i: self.navigate(i), symbol, "nav")
            b.setIconSize(QSize(20, 20))
            b.setCheckable(True)
            nav.addWidget(b)
            self.tabs.append(b)
        nav.addStretch()
        self.settings_button = btn(
            "Настройки", self.settings, "sliders-horizontal", "nav"
        )
        self.go_folder = btn("Открыть папку", self.open_folder, "folder-open", "nav")
        nav.addWidget(self.go_folder)
        nav.addWidget(self.settings_button)
        self.body = layout(False, gap=15, m=(24, 18, 24, 18))
        outer.addLayout(self.body, 1)
        self.heading = label("", 25, INK, True)
        self.reset_button = btn(
            "Начать заново", self.reset, "arrow-counter-clockwise", "ghost"
        )
        self.body.addLayout(row(self.heading, None, self.reset_button))
        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.home_page()
        self.preview_page()
        self.validation_page()
        self.history_page()
        self.footer()
        self.navigate(0)
        self.refresh()
        QShortcut(QKeySequence("Ctrl+O"), self, activated=lambda: self.pick(0))
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.settings)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_build)

    def home_page(self):
        page = QWidget()
        self.stack.addWidget(page)
        self.home = layout(False, page, 16)
        self.banner = Landscape(lambda: self.pick(0))
        self.home.addWidget(self.banner)
        self.selects = [self.banner.pick]
        self.details = [None]
        self.headers = [None]
        self.materials, v = panel((20, 7, 20, 7), 0)
        self.home.addWidget(self.materials, 1)
        for i in (1, 2):
            name, hint, symbol, tint, bg, _ = INPUTS[i]
            if i == 2:
                v.addWidget(box("rule"))
            tile = QWidget()
            h = layout(True, tile, 14)
            ic = glyph(symbol, tint, bg, 46)
            h.addWidget(ic)
            col = layout(False, gap=4)
            head = label(name, 17, INK, True)
            info = clip(hint, 14)
            self.headers.append(head)
            self.details.append(info)
            col.addStretch()
            col.addWidget(head)
            col.addWidget(info)
            col.addStretch()
            h.addLayout(col, 1)
            edit = btn(
                "Вставить текст",
                lambda k=i: self.edit_text(k),
                "clipboard-text",
                "mini",
            )
            self.edits.append(edit)
            h.addWidget(edit)
            pick = btn("Из файла", lambda k=i: self.pick(k), "file-text")
            pick.setToolTip("TXT или MD" if i == 1 else "JSON, TXT или TSV")
            self.selects.append(pick)
            h.addWidget(pick)
            v.addWidget(tile, 1)
        self.clean_message = label(
            "Только оригинал. Добавить промпт и глоссарий можно в настройках.",
            14,
            MUTED,
        )
        self.home.addWidget(self.clean_message, 1)
        options, u = panel((20, 15, 20, 15), 12)
        self.home.addWidget(options)
        self.all = combo(["Все главы", "Диапазон"])
        self.all.setMinimumWidth(140)
        self.all.currentIndexChanged.connect(lambda i: self.range_mode(i == 0))
        self.start, self.end = number(1), number(1)
        for w in (self.start, self.end):
            w.setFixedWidth(85)
            w.textEdited.connect(self.range_edit)
        self.range_fields = QWidget()
        layout(True, self.range_fields).addLayout(
            row(label("от", 14, MUTED), self.start, label("до", 14, MUTED), self.end)
        )
        self.auto = flag("Собрать автоматически")
        self.auto.setToolTip("Начать через 3 секунды после добавления всех материалов")
        self.auto.toggled.connect(self.auto_changed)
        u.addLayout(row(self.all, self.range_fields, None, self.auto, gap=15))
        u.addWidget(box("rule"))
        self.location = clip("Рядом с оригиналом", 14, INK)
        self.location.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        choose = btn("Сменить папку", self.choose_folder, "folder-open", "ghost")
        u.addLayout(row(label("Сохранить", 14, MUTED), self.location, choose, gap=16))
        self.countdown = QTimer(self)
        self.countdown.setInterval(120)
        self.countdown.timeout.connect(self.timer_status)

    def timer_status(self):
        if not self.auto_timer.isActive():
            self.countdown.stop()
            return
        n = max(1, (self.auto_timer.remainingTime() + 999) // 1000)
        self.info(f"Начало сборки через {n} с")

    def footer(self):
        self.body.addWidget(box("rule"))
        self.status = clip("", 14, INK, True)
        self.hint = clip("", 13, MUTED)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        col = layout(False, gap=4)
        col.addWidget(self.status)
        col.addWidget(self.hint)
        col.addWidget(self.progress)
        self.footer_row = layout(True, gap=10)
        self.footer_row.addLayout(col, 1)
        self.primary = btn("Создать EPUB", self.start_build, "export", "primary")
        self.open_file = btn("Открыть книгу", self.open_result, "book-open", "primary")
        self.cancel = btn("Отменить", self.cancel_job, "x")
        for b in [self.primary, self.open_file, self.cancel]:
            self.footer_row.addWidget(b)
        self.body.addLayout(self.footer_row)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "banner"):
            compact = self.height() < 705
            self.banner.setFixedHeight(
                max(137, min(192, round(self.height() * 0.28 - 35)))
            )
            self.home.setSpacing(10 if compact else 16)
            self.body.setSpacing(10 if compact else 15)
            self.body.setContentsMargins(
                17 if compact else 24,
                12 if compact else 18,
                17 if compact else 24,
                12 if compact else 18,
            )

    @fade_page("stack")
    def navigate(self, i):
        if self.job:
            return
        self.auto_timer.stop()
        self.stack.setCurrentIndex(i)
        self.heading.setText(PAGES[i][0])
        for j, b in enumerate(self.tabs):
            b.setChecked(i == j)
        self.refresh()
        if i == 1 and self.ready():
            self.load_preview()

    def ready(self):
        return bool(
            self.book
            and (self.opts.clean or (self.prompt.strip() and self.gloss.strip()))
        )

    def dest(self):
        return self.folder or (self.book.path.parent if self.book else None)

    def project(self):
        if not self.ready():
            raise ValueError("Добавьте недостающие материалы в разделе «Сборка книги».")
        if not self.start.text() or not self.end.text():
            raise ValueError("Укажите обе границы диапазона глав.")
        return engine.Project(
            self.book,
            self.prompt,
            self.gloss,
            int(self.start.text()),
            int(self.end.text()),
            self.dest(),
            self.opts,
        )

    def info(self, s, h=""):
        for w, t in [(self.status, s), (self.hint, h)]:
            w.setText(t)
            w.setToolTip(t)
            if w is self.hint:
                w.setVisible(bool(t))

    def refresh(self):
        page = self.stack.currentIndex()
        ext = "TXT" if self.opts.txt else "EPUB"
        ready = self.ready()
        waiting = self.auto_timer.isActive()
        busy = bool(self.job)
        self.reset_button.setVisible(not page and bool(any(self.inputs)))
        self.primary.setText("  " + ("Собрать сейчас" if waiting else "Создать " + ext))
        self.primary.setEnabled(ready)
        self.primary.setVisible(not page and not busy and not self.result)
        self.open_file.setVisible(not page and not busy and bool(self.result))
        self.cancel.setVisible(busy or waiting)
        self.progress.setVisible(busy)
        self.stack.setEnabled(not busy)
        for b in self.tabs + [self.settings_button, self.reset_button]:
            b.setEnabled(not busy)
        self.go_folder.setVisible(bool(self.result))
        self.go_folder.setEnabled(not busy)
        self.tabs[1].setEnabled(not busy and ready)
        self.tabs[1].setToolTip(
            "" if ready else "Сначала добавьте материалы для сборки"
        )
        self.all.setEnabled(bool(self.book))
        self.range_fields.setVisible(self.all.currentIndex() == 1)
        self.materials.setVisible(not self.opts.clean)
        self.clean_message.setVisible(self.opts.clean)
        for i in (1, 2):
            item = INPUTS[i]
            name = self.inputs[i]
            self.details[i].setText(Path(name).name if name else item[1])
            self.details[i].setToolTip(name or item[1])
            self.selects[i].setText("  Другой файл" if name else "  Из файла")
            self.headers[i].setText(item[0] + ("   ✓" if name else ""))
            self.edits[i - 1].setText(
                "  Изменить текст" if name else "  Вставить текст"
            )
        self.location.setText(str(self.folder) if self.folder else "Рядом с оригиналом")
        self.location.setToolTip(str(self.dest() or ""))
        if busy:
            return
        if page == 1:
            self.info("")
        elif page == 2:
            self.info("Выберите перевод главы и EPUB с мини-глоссарием.")
        elif page == 3:
            self.info("" if self.history else "Здесь появятся готовые книги.")
        elif self.result:
            r = self.result
            details = (
                f"{r.count} {plural(r.count)}   ·   {r.path.stat().st_size / 1048576:.1f} МБ"
                if r.path.exists()
                else "Файл перемещён"
            )
            if not self.opts.clean:
                if r.empty:
                    details += f"   ·   Глав без терминов — {r.empty}"
                if r.ambiguous:
                    details += f"   ·   Неоднозначных — {r.ambiguous}"
                if self.opts.previous:
                    details += f"   ·   С контекстом — {r.previous}"
            self.info(f"{ext} создан   ·   {r.path.name}", details)
        elif waiting:
            self.timer_status()
            self.countdown.start()
        elif ready and self.book.by_order:
            self.info(
                "Разделы пронумерованы по порядку чтения",
                "Проверьте главы и запустите сборку вручную.",
            )
        elif ready:
            try:
                self.info(self.project().filename())
            except ValueError:
                self.info("Укажите номера глав")
        elif not self.book:
            self.info("")
        else:
            self.info("Добавьте " + ("промпт" if not self.prompt else "глоссарий"))

    def changed(self, auto=False):
        self.result = None
        self.auto_timer.stop()
        self.page_data = None
        self.preview_text.clear()
        self.preview_meta.setText("")
        if (
            auto
            and self.ready()
            and not self.book.by_order
            and self.auto.isChecked()
            and self.stack.currentIndex() == 0
        ):
            self.auto_timer.start(3000)
        self.refresh()

    def auto_changed(self, on):
        if not on:
            self.auto_timer.stop()
        self.refresh()

    def reset(self):
        if self.job:
            return
        self.auto_timer.stop()
        self.refresh()
        if not self.result and any(self.inputs):
            ask = QMessageBox(self)
            ask.setWindowTitle("Начать заново")
            ask.setText("Очистить выбранные материалы и введённый текст?")
            ok = ask.addButton("Очистить", QMessageBox.ButtonRole.AcceptRole)
            ask.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
            ask.exec()
            if ask.clickedButton() != ok:
                return
        self.book = self.folder = None
        self.prompt = self.gloss = ""
        self.inputs = [""] * 3
        self.opts = engine.Options()
        self.translation.clear()
        self.package.clear()
        self.banner.showBook(None)
        self.start.setText("1")
        self.end.setText("1")
        self.all.setCurrentIndex(0)
        self.changed()

    def range_mode(self, on):
        if on and self.book:
            self.start.setText(str(min(self.book.files)))
            self.end.setText(str(max(self.book.files)))
        self.range_edit()

    def range_edit(self):
        self.which.setText(self.start.text())
        self.changed()

    def choose_folder(self):
        self.auto_timer.stop()
        d = QFileDialog.getExistingDirectory(
            self, "Папка результата", str(self.dest() or "")
        )
        if d:
            self.folder = Path(d)
            self.changed()
        else:
            self.refresh()

    def open_folder(self):
        try:
            open_path(self.dest())
        except (OSError, ValueError, RuntimeError) as e:
            error(self, e)

    def open_result(self):
        try:
            open_path(self.result.path)
        except (OSError, ValueError, RuntimeError) as e:
            error(self, e)

    def settings(self):
        if self.job:
            return
        self.auto_timer.stop()
        d = Settings(self, self.opts)
        if d.exec():
            self.opts = d.options
            self.navigate(0)
            self.changed()
        else:
            self.refresh()

    def edit_text(self, k):
        self.auto_timer.stop()
        self.refresh()
        old = self.prompt if k == 1 else self.gloss
        dlg = TextDialog(self, k, old)
        if (
            not old
            and QApplication.clipboard().mimeData()
            and QApplication.clipboard().mimeData().hasText()
        ):
            dlg.text.setPlainText(QApplication.clipboard().text())
            dlg.text.selectAll()
        if dlg.exec():
            self.set_text(k, dlg.result_text, "")

    def set_text(self, k, s, path):
        s = s.strip()
        if not s:
            raise ValueError("Добавленный файл пуст.")
        if k == 2:
            index = terms.GlossaryIndex(terms.parse_glossary(s))
            self.gloss = s
            caption = f"{len(index.items):,} терминов".replace(",", " ")
        else:
            self.prompt = s
            caption = f"{len(s):,} знаков".replace(",", " ")
        self.inputs[k] = str(path) or "Текст · " + caption
        self.changed(True)

    def pick(self, k):
        if self.job:
            return
        self.auto_timer.stop()
        self.refresh()
        path = QFileDialog.getOpenFileName(self, INPUTS[k][0], "", INPUTS[k][-1])[0]
        if path:
            self.add_files([(k, Path(path))])

    def add_files(self, pairs):
        if self.job:
            return
        self.navigate(0)
        try:
            self.auto_timer.stop()
            for k, path in pairs:
                if k:
                    self.set_text(k, terms.read_txt_flexibly(path), path)
            for k, path in pairs:
                if not k:
                    self.auto_timer.stop()
                    self.run(
                        "Читаю книгу…",
                        lambda job, path=path: engine.inspect(path, job.stop.is_set),
                        self.got_book,
                    )
                    break
        except (OSError, ValueError, RuntimeError) as e:
            self.auto_timer.stop()
            self.refresh()
            error(self, e)

    def got_book(self, book):
        self.book = book
        self.inputs[0] = str(book.path)
        self.banner.showBook(book)
        self.all.setCurrentIndex(0)
        self.range_mode(True)
        self.changed(not book.by_order)
        if book.by_order:
            self.info(
                "Разделы пронумерованы по порядку чтения",
                "Проверьте главы в предпросмотре перед сборкой.",
            )

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.job:
            from workspace_fx import accept_drop
            accept_drop(self,e)

    def text_slot(self,path,pos,single=True):
        tile=self.selects[2].parentWidget()
        if path.suffix.lower() in (".json",".tsv") or any(word in path.stem.lower() for word in ("глосс","gloss","словар")):
            return 2
        if single and (tile.rect().contains(tile.mapFrom(self,pos)) or (self.prompt and not self.gloss)):
            return 2
        return 1

    def dragMoveEvent(self,e):
        urls=e.mimeData().urls()
        fx=getattr(self.window(),"fx",None)
        if fx and len(urls)==1:
            path=Path(urls[0].toLocalFile())
            if path.suffix.lower() in (".txt",".md"):
                fx.drop.begin(self,path.name,self.selects[self.text_slot(path,e.position().toPoint())].parentWidget())
        super().dragMoveEvent(e)

    def dropEvent(self, e):
        if self.job:
            return
        self.auto_timer.stop()
        self.refresh()
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls()]
        pairs = []
        for path in sorted(
            paths, key=lambda p: p.suffix.lower() not in (".json", ".epub", ".tsv")
        ):
            ext = path.suffix.lower()
            if ext == ".epub":
                k = 0
            elif ext in (".json", ".tsv"):
                k = 2
            elif ext in (".md", ".txt"):
                k = self.text_slot(path,e.position().toPoint(),len(paths)==1)
            else:
                return error(self, "Поддерживаются EPUB, JSON, TXT, MD и TSV.")
            if k in dict(pairs):
                return error(
                    self,
                    "Не удалось различить файлы. Добавьте их по одному через «Из файла».",
                )
            pairs.append((k, path))
        self.add_files(pairs)
        e.acceptProposedAction()

    def run(self, title, fn, done):
        if self.job:
            return
        self.auto_timer.stop()
        self.job = Job(self, fn)
        self.progress.setRange(0, 0)
        self.job.progress.connect(self.tick)
        self.callback = done
        self.job.finished.connect(self.finished)
        self.refresh()
        self.info(title, "")
        self.job.finished.connect(self.activity.emit)
        self.activity.emit()
        self.job.start()

    def tick(self, i, total, n):
        if not self.job:
            return
        self.progress.setRange(0, total)
        self.progress.setValue(i)
        self.info(f"Глава {n}   ·   {i} из {total}", f"{i * 100 // total}%")

    def finished(self):
        job = self.job
        self.job = None
        job.deleteLater()
        self.refresh()
        if self.closing:
            self.close()
            return
        try:
            if job.exception:
                raise job.exception
            self.callback(job.result)
        except engine.Cancelled:
            self.info("Операция отменена", "Незавершённая книга не сохранена.")
        except Exception as ex:  # noqa: BLE001 - display the original worker exception
            from workspace_fx import notify
            notify(self,"Сборщик · Ошибка обработки","error")
            self.info("Не удалось завершить операцию", str(ex))
            error(self, ex)

    def cancel_job(self):
        if self.job:
            self.job.stop.set()
            self.info("Останавливаю операцию…")
        else:
            self.auto_timer.stop()
            self.refresh()

    def closeEvent(self, e):
        if self.job:
            self.closing = True
            self.cancel_job()
            e.ignore()
        else:
            e.accept()

    def start_build(self):
        if self.job or self.stack.currentIndex() != 0:
            return
        self.auto_timer.stop()
        try:
            p = self.project()
            p.numbers()
        except (OSError, ValueError, RuntimeError, BadZipFile, XmlError) as ex:
            self.refresh()
            return error(self, ex)
        self.result = None
        self.run(
            "Подбираю термины и собираю книгу…",
            lambda job: engine.build(p, job.progress.emit, job.stop.is_set),
            self.built,
        )

    def built(self, r):
        self.result = r
        self.history.insert(
            0,
            [
                datetime.now().strftime("%d.%m.%Y %H:%M"),
                str(r.path),
                str(r.count),
                str(r.hits),
            ],
        )
        self.history = self.history[:50]
        self.store_history()
        if not self.opts.clean and not self.opts.txt:
            self.translation.clear()
            self.package.setText(str(r.path))
            self.validate_n.setText(self.start.text())
        self.refresh()
        self.completed.emit()

    def preview_page(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 13)
        self.which = number(1)
        self.which.setFixedWidth(90)
        self.which.returnPressed.connect(self.load_preview)
        self.which.textEdited.connect(self.clear_preview)
        self.mode = combo(
            ["Вся глава", "Мини-глоссарий", "Оригинал", "Подбор терминов"]
        )
        self.mode.setMinimumWidth(211)
        self.mode.currentIndexChanged.connect(self.render_page)
        v.addLayout(
            row(
                label("Глава"),
                btn("", lambda: self.step(-1), "caret-left"),
                self.which,
                btn("", lambda: self.step(1), "caret-right"),
                btn("Показать", self.load_preview),
                None,
                self.mode,
            )
        )
        panel_w, u = panel(15)
        self.preview_meta = clip("", 14, ACC, True)
        self.preview_meta.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        u.addLayout(
            row(self.preview_meta, btn("Копировать", self.copy_preview, "copy"))
        )
        self.preview_text = QPlainTextEdit()
        self.preview_text.setReadOnly(True)
        self.preview_text.setPlaceholderText(
            "Здесь появится текст главы для отправки в ИИ."
        )
        u.addWidget(self.preview_text, 1)
        v.addWidget(panel_w, 1)

    def clear_preview(self):
        self.preview_text.clear()
        self.preview_meta.clear()
        self.page_data = None
        self.info("Нажмите «Показать», чтобы открыть главу.")

    def step(self, delta):
        if not self.book:
            return
        n = int(self.which.text() or 0)
        opts = [i for i in self.book.files if (i - n) * delta > 0]
        if opts:
            self.which.setText(str(min(opts) if delta > 0 else max(opts)))
            self.load_preview()

    def load_preview(self):
        self.page_data = None
        self.preview_text.clear()
        self.preview_meta.clear()
        try:
            p = self.project()
            n = int(self.which.text())

            def done(data):
                self.page_data = data
                self.render_page()

            self.run("Готовлю предпросмотр…", lambda job: engine.preview(p, n), done)
        except (OSError, ValueError, RuntimeError, BadZipFile, XmlError) as ex:
            error(self, ex)

    def render_page(self):
        d = self.page_data
        if not d:
            return
        names = {
            "hits": "Число совпадений",
            "title_hits": "В заголовке",
            "nested_only": "Вложенные термины",
            "notes_hidden_before_first_seen": "Скрытые примечания",
            "ambiguous_forms_skipped": "Пропущенные неоднозначные формы",
            "partial_overlaps_kept": "Частичные пересечения",
        }
        blocks = []
        for k, val in d.details.items():
            if not val:
                continue
            if isinstance(val, dict):
                lines = [f"{a}  —  {b}" for a, b in val.items()]
            else:
                lines = [
                    " / ".join(a) if isinstance(a, (tuple, list)) else a for a in val
                ]
            blocks.append(names[k] + "\n" + "\n".join(lines))
        report = "\n\n".join(blocks)
        text = [
            d.text,
            terms.format_local_glossary(d.matches, self.opts.notes) or "Нет терминов",
            d.title + "\n\n" + d.body,
            report or "Нет совпадений",
        ][self.mode.currentIndex()]
        self.preview_text.setPlainText(text)
        self.preview_meta.setText(d.title)
        self.preview_meta.setToolTip(d.title)
        self.info(
            f"Терминов — {len(d.matches)}   ·   Всего знаков — {len(d.text)}",
            ("Контекст — " + (d.previous or "нет предыдущего перевода"))
            if self.opts.previous
            else "",
        )

    def copy_preview(self):
        if self.page_data:
            QApplication.clipboard().setText(self.preview_text.toPlainText())
            self.info("Текст скопирован", self.mode.currentText())

    def validation_page(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 14)
        w, u = panel(16)
        v.addWidget(w)
        self.validate_n = number(1)
        self.validate_n.setFixedWidth(90)

        def pair(path):
            m = terms.CHAPTER_NAME_RE.search(path.stem)
            if m:
                self.validate_n.setText(m[1])
            candidate = terms.find_matching_package(path)
            if candidate and not self.package.text().lower().endswith(".epub"):
                self.package.setText(str(candidate))

        self.translation, rx = file_field(
            "Перевод одной главы на русском (TXT)", TEXT, callback=pair
        )
        self.package, px = file_field(
            "Готовый EPUB или TXT одной главы",
            "Книга или пакет (*.epub *.txt)",
        )
        u.addLayout(row(label("Перевод", 14, MUTED), rx))
        u.addLayout(row(label("Книга", 14, MUTED), 16, px))
        self.save_report = btn("Сохранить отчёт", self.report_file, "download-simple")
        self.save_report.setEnabled(False)
        for f in [self.package, self.translation, self.validate_n]:
            f.textChanged.connect(self.invalidate)
        u.addLayout(
            row(
                label("Глава в EPUB"),
                self.validate_n,
                None,
                self.save_report,
                btn("Проверить", self.validate, "check", "primary"),
            )
        )
        self.checks = table(
            ["Оригинал", "Перевод", "Результат", "Возможная форма"],
            1,
            [140, 200, 170, 190],
        )
        v.addWidget(self.checks, 1)

    def invalidate(self):
        self.save_report.setEnabled(False)
        self.checks.setRowCount(0)

    def validate(self):
        try:
            a, b = Path(self.translation.text()), Path(self.package.text())
            if not a.is_file() or not b.is_file():
                raise ValueError("Выберите перевод и книгу с пакетами.")
            n = int(self.validate_n.text() or 0)
            terms_here = terms.extract_package_glossary(engine.package_text(b, n))
            translation = terms.read_txt_flexibly(a)
            if not translation.strip():
                raise ValueError("В переводе нет текста.")

            def done(results):
                self.report = terms.build_validation_report(a, b, results)
                if b.suffix.lower() == ".epub":
                    self.report = re.sub(
                        r"Глава: .*", f"Глава: {n}", self.report, count=1
                    )
                self.save_report.setEnabled(True)
                self.checks.setRowCount(len(results))
                statuses = {
                    "review": ("Проверить", RED),
                    "likely": ("Вероятно", GOLD),
                    "found": ("Найдено", MINT),
                }
                for i, x in enumerate(
                    sorted(results, key=lambda x: list(statuses).index(x.status))
                ):
                    cell(self.checks, i, 0, x.original)
                    cell(self.checks, i, 1, x.russian)
                    cell(self.checks, i, 2, *statuses[x.status])
                    cell(self.checks, i, 3, x.evidence if x.status == "likely" else "")
                self.info(
                    "   ·   ".join(
                        f"{title} — {sum(x.status == k for x in results)}"
                        for k, (title, _) in statuses.items()
                    ),
                    "Возможные формы требуют ручной проверки.",
                )

            def work(job):
                results = []
                for term in terms_here:
                    engine.check(job.stop.is_set)
                    results += terms.validate_translation([term], translation)
                return results

            self.run("Проверяю термины…", work, done)
        except (OSError, ValueError, RuntimeError, BadZipFile, XmlError) as ex:
            error(self, ex)

    def report_file(self):
        path = QFileDialog.getSaveFileName(
            self, "Отчёт", "Проверка терминов.txt", "Текст (*.txt)"
        )[0]
        if path:
            try:
                Path(path).write_text(self.report, encoding="utf-8-sig")
            except (OSError, ValueError, RuntimeError, BadZipFile, XmlError) as ex:
                error(self, ex)

    def history_page(self):
        page = QWidget()
        self.stack.addWidget(page)
        v = layout(False, page, 14)
        self.recent = table(
            ["Дата", "Книга", "Глав", "Терминов"], 1, [162, 250, 86, 115]
        )
        self.recent.doubleClicked.connect(lambda _: self.history_open(False))
        v.addWidget(self.recent, 1)
        v.addLayout(
            row(
                btn("Очистить историю", self.clear_history, "trash", "ghost"),
                None,
                btn("Папка", lambda: self.history_open(True), "folder-open"),
                btn(
                    "Открыть", lambda: self.history_open(False), "book-open", "primary"
                ),
            )
        )
        self.logfile = HOME / "history.json"
        try:
            data = json.loads(self.logfile.read_text("utf8"))
            self.history = [
                r
                for r in data
                if isinstance(r, list)
                and len(r) == 4
                and all(isinstance(s, str) for s in r)
            ][:50]
        except (OSError, ValueError, TypeError):
            pass
        self.store_history(False)

    def clear_history(self):
        self.history = []
        self.store_history()

    def store_history(self, save=True):
        self.recent.setRowCount(len(self.history))
        for i, (date, path, n, hits) in enumerate(self.history):
            cell(self.recent, i, 0, date, MUTED)
            cell(self.recent, i, 1, Path(path).name).setToolTip(path)
            cell(self.recent, i, 2, n, ACC)
            cell(self.recent, i, 3, hits, MINT)
        if save:
            try:
                tmp = self.logfile.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(self.history, ensure_ascii=False), encoding="utf8"
                )
                tmp.replace(self.logfile)
            except OSError as ex:
                error(self, "Не удалось обновить историю. " + str(ex))

    def history_open(self, folder):
        i = self.recent.currentRow()
        if i < 0:
            return self.info("Сначала выберите книгу в списке.")
        try:
            path = Path(self.history[i][1])
            if path.suffix.lower() not in (".epub", ".txt"):
                raise ValueError("Допустимы только EPUB и TXT.")
            open_path(path.parent if folder else path)
        except (OSError, ValueError, RuntimeError, BadZipFile, XmlError) as ex:
            error(self, ex)
