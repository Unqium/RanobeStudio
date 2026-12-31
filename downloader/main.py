import panorama
import sys, os, traceback, time
from pathlib import Path
from interaction import defer
from transitions import fade_page
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QStackedWidget,
    QSizePolicy,
    QScrollArea,
    QProgressBar,
    QLineEdit,
    QMessageBox,
    QAbstractItemView,
    QMenu,
)
from PyQt6.QtCore import QThread, pyqtSignal, QTimer, Qt, QUrl, QLockFile, QSize
from PyQt6.QtGui import (
    QPixmap,
    QIcon,
    QDesktopServices,
    QPainter,
    QPainterPath,
    QColor,
    QLinearGradient,
    QShortcut,
    QKeySequence,
)
from downloader.style import (
    label,
    btn,
    icon,
    box,
    combo,
    layout,
    row,
    field,
    table,
    cell,
    style,
    rounded,
    INK,
    ACC,
    MUTED,
    GOLD,
    MINT,
)
from downloader.dialogs import (
    fit,
    clipped,
    warn,
    Options,
    Gallery,
    preview,
    small,
    checkmark,
)
from downloader.network import spec, GATE, Client, Control, select, check, parse, Cancel
from downloader.engine import Store, HOME, run, key
from downloader.content import fingerprint, convert, render

BASE = Path(__file__).parent
VERSION = "2.1.1"


def showfile(path):
    if not path or not Path(path).exists():
        raise ValueError("Файл или папка недоступны.")
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve())))


def say(n):
    return (
        str(n)
        + " "
        + (
            "глав"
            if 11 <= n % 100 <= 14
            else {1: "глава", 2: "главы", 3: "главы", 4: "главы"}.get(n % 10, "глав")
        )
    )


def name(row):
    return row["title"]


class Worker(QThread):
    tick = pyqtSignal(object)

    def __init__(self, parent, fn):
        super().__init__(parent)
        self.fn = fn
        self.error = ""
        self.result = None

    def run(self):
        try:
            self.result = self.fn()
        except Cancel:
            self.error = "Отменено"
        except Exception as e:
            self.error = str(e) or type(e).__name__
            if os.getenv("RLD_HOME"):
                traceback.print_exc()


class Banner(panorama.Banner):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(172)
        self.pic = QLabel()
        self.pic.setFixedSize(94, 132)
        self.pic.hide()
        art = layout(True, self, 18, (24, 16, 24, 16))
        art.addWidget(self.pic)
        v = layout(False, gap=8)
        art.addLayout(v, 1)
        self.cap = label("", 11, "#e6ded7", True)
        self.cap.setStyleSheet(self.cap.styleSheet() + "letter-spacing:1.9px")
        self.title = clipped("", 25, INK, True)
        self.by = clipped("", 14, "#e2dcd7")
        v.addStretch()
        for w in [self.cap, self.title, self.by]:
            v.addWidget(w)
        v.addStretch()
        self.reset()

    def reset(self):
        self.pic.hide()
        self.cover = None
        self.cap.hide()
        self.title.setText("Скачать книгу")
        self.by.setText("Вставьте ссылку на новеллу и выберите перевод.")
        self.update()

    def book(self, m, data):
        pic = QPixmap()
        if data:
            pic.loadFromData(data)
        self.cover = pic if not pic.isNull() else None
        self.pic.setPixmap(rounded(pic, self.pic.width(), self.pic.height(), 8))
        self.pic.setVisible(self.cover is not None)
        self.cap.show()
        self.cap.setText("ВЫБРАННАЯ КНИГА")
        self.title.setText(m["title"])
        self.title.setToolTip(m["title"])
        self.by.setText(m["author"] or m["genres"] or "RanobeLib")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), 16, 16)
        p.setClipPath(path)
        self.draw_scene(p, path)
        if self.cover:
            w = int(self.width() * 0.55)
            pic = self.cover.scaledToWidth(
                w, Qt.TransformationMode.SmoothTransformation
            )
            p.drawPixmap(
                self.width() - w, int(self.height() * 0.5 - pic.height() * 0.35), pic
            )
            g = QLinearGradient(0, 0, self.width(), 0)
            for i, c in [(0, "#200806"), (0.46, "#250a08"), (1, "#40160403")]:
                g.setColorAt(i, QColor(c))
            p.fillRect(self.rect(), g)
        p.end()


class Window(QMainWindow):
    activity = pyqtSignal()
    completed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("RanobeLib Downloader   •   " + VERSION)
        self.setMinimumSize(820, 565)
        fit(self, 1120, 782)
        self.db = Store()
        self.opts = self.db.options()
        self.token = ""
        self.loader = self.current = None
        self.uid = ""
        self.meta = None
        self.pending = []
        for j in self.db.jobs():
            if j["state"] in ("Загрузка", "В очереди"):
                self.db.status(
                    j["id"],
                    "Остановлено",
                    j["done"],
                    "Операция прервана. Нажмите «Продолжить».",
                )
        root = QWidget()
        self.setCentralWidget(root)
        shell = layout(True, root, 0)
        rail = box("rail")
        rail.setFixedWidth(198)
        shell.addWidget(rail)
        l = layout(False, rail, 6, (14, 24, 14, 18))
        self.nav = []
        self.pages = QStackedWidget()
        for i, (s, ic) in enumerate(
            [
                ("Новая книга", "plus-circle"),
                ("Загрузки", "download-simple"),
                ("Библиотека", "books"),
                ("История", "clock-counter-clockwise"),
            ]
        ):
            w = btn(s, lambda i=i: self.go(i), ic, "nav")
            w.setCheckable(True)
            l.addWidget(w)
            self.nav.append(w)
        l.addStretch()
        l.addWidget(btn("Папка книг", self.openfolder, "folder-open", "nav"))
        l.addWidget(btn("Настройки", self.settings, "sliders-horizontal", "nav"))
        body = layout(False, gap=18, m=(27, 23, 27, 22))
        shell.addLayout(body, 1)
        self.heading = label("Новая книга", 25, INK, True)
        self.optbtn = btn("Параметры", self.settings, "sliders-horizontal", "ghost")
        self.optbtn.hide()
        body.addLayout(row(self.heading, None, self.optbtn))
        body.addWidget(self.pages, 1)
        self.home()
        self.library()
        self.footer = box()
        f = layout(False, self.footer, 9, 14)
        self.note = clipped("", 14, INK, True)
        self.info = clipped("", 12, MUTED)
        desc = layout(False, gap=3)
        desc.addWidget(self.note)
        desc.addWidget(self.info)
        self.pausebtn = btn("Пауза", self.pause, "pause")
        self.stopbtn = btn("Стоп", self.stop, "stop")
        f.addLayout(row(desc, self.pausebtn, self.stopbtn))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        f.addWidget(self.bar)
        body.addWidget(self.footer)
        self.footer.hide()
        self.wait_timer = QTimer(self)
        self.wait_timer.timeout.connect(self.show_wait)
        self.wait_timer.setInterval(400)
        self.go(0)
        self.recent()
        self.url.setFocus()
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.focusurl)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.settings)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "banner"):
            compact = self.height() < 705
            self.banner.setFixedHeight(125 if compact else 172)
            self.banner.pic.setFixedSize(72 if compact else 94, 94 if compact else 132)
            if self.banner.cover:
                self.banner.pic.setPixmap(
                    rounded(
                        self.banner.cover,
                        self.banner.pic.width(),
                        self.banner.pic.height(),
                    )
                )
            self.previewbtn.setText("" if self.width() < 955 else "  Пример")

    def focusurl(self):
        self.go(0)
        self.url.setFocus()
        self.url.selectAll()

    def home(self):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        area.setWidget(page)
        self.pages.addWidget(area)
        v = layout(False, page, 16, (0, 0, 6, 0))
        self.banner = Banner()
        v.addWidget(self.banner)
        source = box()
        sl = layout(False, source, 11, 18)
        sl.addWidget(label("Ссылка на RanobeLib", 14, INK, True))
        self.url = field("https://ranobelib.me/ru/book/…")
        self.url.addAction(icon("link"), QLineEdit.ActionPosition.LeadingPosition)
        self.url.returnPressed.connect(self.find)
        self.url.textChanged.connect(self.invalidate)
        self.findbtn = btn("Найти книгу", self.find, "magnifying-glass", "primary")
        paste = btn("", self.paste, "clipboard-text")
        paste.setToolTip("Вставить ссылку и найти книгу")
        sl.addLayout(row(self.url, paste, self.findbtn, gap=8))
        v.addWidget(source)
        self.startbox = QWidget()
        self.recentbox = layout(False, self.startbox, 10, (0, 7, 0, 0))
        v.addWidget(self.startbox)
        self.form = box()
        v.addWidget(self.form)
        self.form.hide()
        z = layout(False, self.form, 12, 18)
        self.branch = combo([])
        self.volume = combo([])
        for c in (self.branch, self.volume):
            c.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.branch.currentIndexChanged.connect(self.changed)
        self.volume.currentIndexChanged.connect(self.count)
        a = layout(False, gap=7)
        a.addWidget(label("Перевод", 13, MUTED, True))
        a.addWidget(self.branch)
        b = layout(False, gap=7)
        b.addWidget(label("Том", 13, MUTED, True))
        b.addWidget(self.volume)
        top = row(a, b)
        top.setStretch(0, 3)
        top.setStretch(1, 1)
        z.addLayout(top)
        self.mode = combo(
            ["Вся книга", "Диапазон", "Свой список", "Последние главы", "Только новые"]
        )
        self.mode.currentIndexChanged.connect(self.toggle)
        self.first = field("С главы")
        self.last = field("По главу")
        self.custom = field("1–50, 72, 81.5, 90–")
        self.volumes = field("Номера томов, например 1, 3–5")
        self.volumes.hide()
        self.volumes.textChanged.connect(self.count)
        z.addWidget(self.volumes)
        self.excl = field("Исключить главы, например 5, 17–20")
        self.file = field("Название файла по умолчанию")
        self.more = btn("Опции", self.expand, "caret-down", "ghost")
        self.more.setCheckable(True)
        self.reload = checkmark("Скачать заново, даже если главы есть в кэше", False)
        self.previewbtn = btn("Пример", self.sample, "eye", "ghost")
        self.previewbtn.setToolTip("Прочитать первую выбранную главу")
        z.addLayout(
            row(
                self.mode,
                self.first,
                self.last,
                self.custom,
                None,
                self.previewbtn,
                self.more,
                gap=6,
            )
        )
        for w in (self.first, self.last, self.custom, self.excl):
            w.textChanged.connect(self.count)
        self.extra = QWidget()
        ex = layout(False, self.extra, 8)
        ex.addLayout(row(self.excl, self.file))
        ex.addWidget(self.reload)
        self.extra.hide()
        self.reload.clicked.connect(self.count)
        z.addWidget(self.extra)
        z.addWidget(box("rule"))
        self.summary = clipped("", 14, INK, True)
        self.dest = clipped("", 12, MUTED)
        summ = layout(False, gap=4)
        summ.addWidget(self.summary)
        summ.addWidget(self.dest)
        self.start = btn("Скачать EPUB", self.enqueue, "download-simple", "primary")
        self.start.setMinimumHeight(28)
        self.start.setMinimumWidth(178)
        self.start.setMaximumWidth(229)
        z.addLayout(row(summ, self.start))
        self.toggle()
        v.addStretch()

    def recent(self):
        while self.recentbox.count():
            w = self.recentbox.takeAt(0).widget()
            if w:
                w.deleteLater()
        jobs = self.db.jobs()
        if jobs:
            self.recentbox.addWidget(label("Последние книги", 17, INK, True))
            for j in jobs[:3]:
                p = box()
                a = layout(True, p, 10, (14, 7, 9, 7))
                a.addWidget(clipped(j["title"], 14, INK, True), 1)
                a.addWidget(label(j["state"], 12, MINT if j["path"] else GOLD))
                a.addWidget(
                    btn(
                        "Открыть" if j["path"] else "К задаче",
                        lambda j=j: showfile(j["path"]) if j["path"] else self.go(1),
                        "caret-right",
                        "ghost",
                    )
                )
                self.recentbox.addWidget(p)

    def expand(self):
        self.extra.setVisible(self.more.isChecked())
        self.count()

    def toggle(self):
        i = self.mode.currentIndex()
        self.first.setVisible(i in (1, 3))
        self.first.setPlaceholderText("Количество" if i == 3 else "С главы")
        self.last.setVisible(i == 1)
        self.custom.setVisible(i == 2)
        self.first.clear()
        self.last.clear()
        self.reload.setEnabled(i != 4)
        if i == 4:
            self.reload.setChecked(False)
        self.count()

    def selection(self):
        check(self.branch.currentIndex() >= 0, "Выберите перевод.")
        b = self.branch.currentData()
        i = self.mode.currentIndex()
        start = self.first.text().strip()
        if i == 3:
            check(start.isdecimal() and int(start) > 0, "Введите количество глав.")
        source = self.groups[b]["rows"]
        v = self.volume.currentData()
        if v == "multi":
            chosen = spec(self.volumes.text())
            source = [r for r in source if chosen(r["v"])]
            v = ""
        rows = select(
            source,
            v,
            i,
            start,
            self.last.text().strip(),
            self.custom.text(),
            self.excl.text() if self.more.isChecked() else "",
            int(start) if i == 3 else 50,
        )
        if i == 4:
            rows = [r for r in rows if key(self.meta, r) not in self.cache]
            check(rows, "Все выбранные главы уже в кэше.")
        return rows

    def count(self, *_):
        if not self.meta:
            return
        self.volumes.setVisible(self.volume.currentData() == "multi")
        fmt = self.opts["format"]
        self.start.setText("  " + ("В очередь" if self.current else "Скачать " + fmt))
        self.dest.setText(fmt + "   ·   " + self.opts["folder"])
        self.dest.setToolTip(self.opts["folder"])
        try:
            rows = self.selection()
            n = sum(key(self.meta, r) in self.cache for r in rows)
            self.summary.setText(
                say(len(rows))
                + ("   ·   из кэша " + str(n) if n and not self.force() else "")
            )
            self.start.setEnabled(True)
            self.previewbtn.setEnabled(True)
        except Exception as e:
            self.summary.setText(str(e))
            self.start.setEnabled(False)
            self.previewbtn.setEnabled(False)
        self.summary.setToolTip(self.summary.text())

    def force(self):
        return (
            self.more.isChecked()
            and self.reload.isChecked()
            and self.mode.currentIndex() != 4
        )

    def changed(self, *_):
        if not self.meta:
            return
        b = self.branch.currentData()
        self.cache = self.db.cached(self.meta, b)
        self.volume.clear()
        self.volume.addItem("Все тома", "")
        if b:
            for v in dict.fromkeys(r["v"] for r in self.groups[b]["rows"]):
                self.volume.addItem("Том " + v, v)
            if self.volume.count() > 2:
                self.volume.addItem("Несколько томов", "multi")
        self.count()

    def invalidate(self, *_):
        self.meta = None
        self.banner.reset()
        self.form.hide()
        self.startbox.show()
        self.findbtn.setObjectName("primary")

    def paste(self):
        if self.loader:
            return
        self.url.setText(QApplication.clipboard().text().strip())
        self.find()

    def task(self, fn, ok):
        if self.loader:
            return
        self.findbtn.setEnabled(False)
        self.findbtn.setText("  Загрузка…")
        self.url.setEnabled(False)
        self.form.setEnabled(False)
        self.loader = w = Worker(self, fn)

        def end():
            self.loader = None
            self.findbtn.setEnabled(True)
            self.url.setEnabled(True)
            self.form.setEnabled(True)
            self.findbtn.setText("  Найти книгу")
            if w.error:
                warn(self, w.error)
            else:
                ok(w.result)
            w.deleteLater()

        w.finished.connect(end)
        w.finished.connect(self.activity.emit)
        self.activity.emit()
        w.start()

    def cover(self, url):
        if not url:
            return b""
        k = fingerprint(url.encode())
        try:
            raw = self.db.image(k)
            if raw:
                return raw
            raw = Client().request(url, image=True)
            convert(raw, 0)
            return self.db.image(k, raw)
        except Exception:
            return b""

    def find(self):
        if self.loader:
            return
        link = self.url.text()
        parse(link)
        api = Client(self.token)

        def load():
            m, g, b = api.catalog(link)
            return m, g, b, self.cover(m["cover"])

        def loaded(result):
            if self.url.text() != link:
                return
            m, g, b, pic = result
            self.meta = None
            self.groups = g
            self.banner.book(m, pic)
            self.branch.clear()
            for k, x in sorted(g.items(), key=lambda z: -len(z[1]["rows"])):
                self.branch.addItem(
                    x["title"] + "   ·   " + say(len(x["rows"])) + "   ·   #" + k, k
                )
            self.branch.setPlaceholderText("Выберите перевод")
            self.branch.setCurrentIndex(
                self.branch.findData(b) if b else (0 if len(g) == 1 else -1)
            )
            self.mode.setCurrentIndex(0)
            self.volumes.clear()
            self.excl.clear()
            self.custom.clear()
            self.file.clear()
            self.reload.setChecked(False)
            self.more.setChecked(False)
            self.expand()
            self.meta = m
            self.changed()
            self.startbox.hide()
            self.form.show()
            self.url.setCursorPosition(0)
            if b and b not in g:
                warn(self, "Указанная ветка отсутствует. Выберите перевод вручную.")

        self.task(load, loaded)

    def sample(self):
        r = self.selection()[0]
        m = self.meta
        api = Client(self.token)
        force = self.force()

        def fetch():
            k = key(m, r)
            d = None if force else self.db.doc(k)
            if not d:
                d = api.chapter(m, r)
                render(d, False)
                self.db.save(k, d, "preview")
            return d

        self.task(
            fetch,
            lambda d: defer(self, lambda: preview(self, r, d)) or preview(self, r, d),
        )

    def enqueue(self):
        rows = self.selection()
        b = self.branch.currentData()
        meta = self.meta | dict(team=self.groups[b]["title"], bid=b)
        filename = self.file.text().strip() if self.more.isChecked() else ""
        if not filename and len(rows) != len(self.groups[b]["rows"]):
            filename = (
                meta["title"]
                + " — "
                + (
                    "Том " + self.volume.currentData() + " · "
                    if self.volume.currentData()
                    and self.volume.currentData() != "multi"
                    else ""
                )
                + rows[0]["n"]
                + "–"
                + rows[-1]["n"]
            )
        self.queue(self.db.new(meta, rows, self.opts, filename, self.force()))

    def library(self):
        p = QWidget()
        self.pages.addWidget(p)
        v = layout(False, p, 12)
        self.search = field("Поиск по названию")
        self.search.textChanged.connect(self.refresh)
        v.addLayout(
            row(self.search, btn("Новая книга", self.focusurl, "plus", "primary"))
        )
        self.grid = table(["Книга", "Главы", "Статус", "Дата"], 0, [0, 108, 124, 145])
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.icons = {}
        self.grid.setIconSize(QSize(33, 46))
        self.grid.cellDoubleClicked.connect(lambda *_: self.action("open"))
        self.grid.itemSelectionChanged.connect(self.details)
        v.addWidget(self.grid, 1)
        self.detail = small("")
        v.addWidget(self.detail)
        self.openbtn = btn(
            "Открыть", lambda: self.action("open"), "book-open", "primary"
        )
        self.resume = btn("Продолжить", lambda: self.action("continue"), "play")
        self.updatebtn = btn(
            "Обновить", lambda: self.action("update"), "arrows-clockwise"
        )
        self.menu = btn("Ещё", lambda: None, "dots-three")
        menu = QMenu(self.menu)
        for s, k in [
            ("Сведения и ошибки", "info"),
            ("Показать папку", "folder"),
            ("Заново выбрать главы", "find"),
            ("Пересобрать с текущими настройками", "rebuild"),
            ("Собрать только доступное из кэша", "partial"),
            ("Галерея и экспорт иллюстраций", "gallery"),
            ("Поднять в очереди", "up"),
            ("Убрать из очереди", "cancel"),
        ]:
            menu.addAction(s, lambda _, k=k: self.action(k))
        self.transfer_actions = []
        self.menu.setMenu(menu)
        menu.aboutToShow.connect(self.configure_menu)
        v.addLayout(row(self.openbtn, self.resume, self.updatebtn, None, self.menu))

    def configure_menu(self):
        j = self.selected()
        if not j:
            return
        actions = self.menu.menu().actions()[:8]
        for act in self.transfer_actions:
            act.setVisible(str(j.get("path") or "").lower().endswith(".epub"))
        actions[-1].setVisible(j["id"] in self.pending)
        actions[-2].setVisible(j["id"] in self.pending)
        actions[4].setVisible(
            not j["path"] and j["id"] not in self.pending + [self.uid]
        )
        actions[3].setVisible(bool(j["path"]))

    @fade_page("page")
    def go(self, i):
        self.page = i
        self.pages.setCurrentIndex(int(i > 0))
        for j, w in enumerate(self.nav):
            w.setChecked(j == i)
        self.heading.setText(["Новая книга", "Загрузки", "Библиотека", "История"][i])
        if i:
            self.search.clear()
            self.refresh()
            self.grid.itemDelegate().replay()
        else:
            self.count()

    def selected(self):
        r = self.grid.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def refresh(self, *_):
        if not self.page:
            return
        q = self.search.text().lower()
        uid = (self.selected() or {}).get("id") if hasattr(self, "items") else None
        self.items = [
            j
            for j in self.db.jobs()
            if q in j["title"].lower()
            and (
                self.page == 3
                or (self.page == 2 and j["path"])
                or (self.page == 1 and not j["path"])
            )
        ]
        if self.page == 1:
            order = [self.uid] + self.pending
            self.items.sort(
                key=lambda j: order.index(j["id"]) if j["id"] in order else len(order)
            )
        self.grid.blockSignals(True)
        self.grid.setRowCount(len(self.items))
        idx = 0
        for i, j in enumerate(self.items):
            if j["id"] == uid:
                idx = i
            state = j["state"]
            if state == "Готово" and j["note"]:
                state = "Сверить текст"
            self.grid.setRowHeight(i, 60 if self.page == 2 else 44)
            titlecell = cell(self.grid, i, 0, j["title"])
            u = j["cover"]
            if self.page == 2 and u:
                if u not in self.icons:
                    img = QPixmap()
                    img.loadFromData(self.db.image(fingerprint(u.encode())) or b"")
                    if not img.isNull():
                        self.icons[u] = QIcon(rounded(img, 66, 92, 7))
                if u in self.icons:
                    titlecell.setIcon(self.icons[u])
            cell(self.grid, i, 1, f"{j['done']}/{j['total']}", MUTED)
            cell(
                self.grid,
                i,
                2,
                state,
                MINT
                if state == "Готово"
                else GOLD
                if state in ["Проверить", "Ошибка", "Неполная", "Сверить текст"]
                else ACC,
            )
            cell(self.grid, i, 3, j["stamp"], MUTED)
        self.grid.selectRow(idx)
        self.grid.blockSignals(False)
        self.details()

    def details(self):
        j = self.selected()
        self.openbtn.setVisible(bool(j and j["path"]))
        self.resume.setVisible(
            bool(
                j
                and j["id"] not in [self.uid] + self.pending
                and j["state"] not in ["Готово", "Неполная"]
            )
        )
        self.updatebtn.setVisible(bool(j and j["path"]))
        self.menu.setEnabled(bool(j))
        if not j:
            self.detail.setText(
                "Нет результатов"
                if self.search.text()
                else "Здесь появятся ваши книги. Нажмите «Новая книга», чтобы начать."
            )
            return
        job = self.db.get(j["id"])
        rs = job["rows"]
        self.detail.setText(
            f"{job['meta']['team']}   ·   {job['opts']['format']}   ·   {rs[0]['n']}–{rs[-1]['n']}"
            + ("\n" + j["note"].splitlines()[0][:130] if j["note"] else "")
        )

    def action(self, k):
        j = self.selected()
        if not j:
            return
        uid = j["id"]
        job = self.db.get(uid)
        m = job["meta"]
        link = "https://ranobelib.me/ru/book/" + m["slug"] + "?bid=" + m["bid"]
        if k == "open" and j["path"]:
            return showfile(j["path"])
        if k in ("info", "open"):
            return warn(
                self,
                j["title"]
                + "\n"
                + m["team"]
                + "\n"
                + j["state"]
                + "\n"
                + (j["path"] or job["opts"]["folder"])
                + "\n"
                + j["note"],
            )
        if k == "folder":
            return showfile(
                Path(j["path"]).parent if j["path"] else job["opts"]["folder"]
            )
        if k == "find":
            if self.loader:
                return
            self.go(0)
            self.url.setText(link)
            return self.find()
        if k == "up" and uid in self.pending:
            self.pending.remove(uid)
            self.pending.insert(0, uid)
            self.refresh()
        if k == "cancel" and uid in self.pending:
            self.pending.remove(uid)
            self.db.status(uid, "Остановлено", j["done"])
            self.refresh()
        if k == "gallery":
            g = Gallery(self, job)
            if not g.items:
                return warn(self, "Нет сохранённых иллюстраций.")
            return g.exec()
        if k == "continue" and uid not in [self.uid] + self.pending and not j["path"]:
            self.queue(uid)
        if k in ["rebuild", "partial"]:
            self.queue(
                self.db.new(
                    m, job["rows"], self.opts, job["filename"], partial=k == "partial"
                )
            )
        if k == "update":
            api = Client(self.token)

            def loaded(result):
                meta, groups, b = result
                check(b in groups, "Перевод недоступен.")
                rs = groups[b]["rows"]
                cache = self.db.cached(meta, b)
                count = sum(key(meta, r) not in cache for r in rs)
                if not count and len(rs) == len(job["rows"]):
                    return warn(
                        self,
                        "Все главы есть в кэше. Чтобы загрузить правки, выберите «Скачать заново» в опциях.",
                    )
                if (
                    QMessageBox.question(
                        self,
                        "Обновить всю книгу?",
                        f"Собрать весь перевод в новый файл?\nВсего глав — {len(rs)}. Нужно скачать — {count}.\nПредыдущий файл сохранится.",
                    )
                    == QMessageBox.StandardButton.Yes
                ):
                    self.queue(
                        self.db.new(
                            meta | dict(bid=b, team=groups[b]["title"]), rs, job["opts"]
                        )
                    )

            self.task(lambda: api.catalog(link), loaded)

    def queue(self, uid):
        self.pending.append(uid)
        self.db.status(uid, "В очереди", 0)
        self.go(1)
        self.next_task()

    def show_wait(self):
        if not self.current or self.control.stop.is_set():
            return
        wait = self.control.resume_at - time.monotonic()
        if self.control.pause.is_set():
            self.info.setText("Загрузка приостановлена")
        elif wait > 0:
            self.info.setText(
                f"Лимит сайта   ·   Продолжу автоматически через {int(wait) + 1} с"
            )
        else:
            self.info.setText(self.info.toolTip())

    def next_task(self):
        if self.current or not self.pending:
            return
        uid = self.uid = self.pending.pop(0)
        job = self.db.get(uid)
        self.control = Control()
        api = Client(self.token, self.control, job["opts"]["slow"])
        self.pausebtn.setText("  Пауза")
        self.pausebtn.setIcon(icon("pause"))
        self.stopbtn.setEnabled(True)
        self.pausebtn.setEnabled(True)
        self.note.setText(job["meta"]["title"])
        self.note.setToolTip(job["meta"]["title"])
        self.info.setText("Подготовка…")
        self.info.setToolTip("Подготовка…")
        self.bar.setRange(0, len(job["rows"]))
        self.bar.setValue(0)
        self.wait_timer.start()
        self.footer.show()
        self.db.status(uid, "Загрузка", 0)
        self.current = w = Worker(
            self, lambda: run(self.db, uid, api, lambda *a: w.tick.emit(a))
        )

        def update(args):
            done, total, stage, rate, errs, mb = args
            self.bar.setValue(done)
            info = f"{stage}   ·   {done} из {total}"
            if rate and done < total:
                seconds = round(
                    60
                    * (total - done)
                    / (min(rate, GATE.limit) if not api.fast else rate)
                )
                info += f"   ·   {rate:.0f} гл/мин   ·   {mb:.2f} МБ/с   ·   ≈ {seconds // 60}:{seconds % 60:02}"
            if errs:
                info += f"   ·   Ошибок {errs}"
            self.info.setText(info)
            self.info.setToolTip(info)
            if self.page:
                for i, j in enumerate(self.items):
                    if j["id"] == uid:
                        self.grid.item(i, 1).setText(f"{done}/{total}")

        def end():
            self.current = None
            self.uid = ""
            if w.error:
                self.db.status(uid, "Ошибка", 0, w.error)
            self.wait_timer.stop()
            self.footer.hide()
            self.recent()
            if self.meta:
                self.cache = self.db.cached(self.meta, self.branch.currentData())
                self.count()
            done = next(j for j in self.db.jobs() if j["id"] == uid)
            from workspace_fx import notify
            if done["state"] in ("Проверить","Ошибка"):
                notify(self,"Загрузчик · "+done["state"],"error" if done["state"]=="Ошибка" else "warn")
            self.downloaded=done["path"]
            if not self.pending and done["state"]=="Готово" and done["path"]:
                self.completed.emit()
            if not self.pending and self.page == 1 and done["path"]:
                self.go(2)
                self.grid.selectRow(0)
            else:
                self.refresh()
            w.deleteLater()
            self.next_task()

        w.tick.connect(update)
        w.finished.connect(end)
        self.refresh()
        self.count()
        w.finished.connect(self.activity.emit)
        self.activity.emit()
        w.start()

    def pause(self):
        c = self.control.pause
        if c.is_set():
            c.clear()
            self.pausebtn.setText("  Пауза")
            self.pausebtn.setIcon(icon("pause"))
        else:
            c.set()
            self.pausebtn.setText("  Продолжить")
            self.pausebtn.setIcon(icon("play"))

    def stop(self):
        self.control.stop.set()
        self.info.setText("Завершаю текущие запросы…")
        self.stopbtn.setEnabled(False)
        self.pausebtn.setEnabled(False)

    def settings(self):
        d = Options(self, self.opts)
        if d.exec():
            self.opts = self.db.options(d.result_opts)
            self.token = d.session_token
            self.count()
            self.recent()

    def openfolder(self):
        p = Path(self.opts["folder"])
        p.mkdir(exist_ok=True, parents=True)
        showfile(p)

    def clearcache(self):
        if self.current or self.loader:
            return warn(self, "Дождитесь завершения загрузки.")
        if (
            QMessageBox.question(
                self,
                "Очистить кэш?",
                "Будут удалены локальные копии глав и артов, включая прогресс прерванных загрузок. Готовые книги останутся.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.db.clear()
            self.icons.clear()
            self.cache = {}
            self.count()

    def closeEvent(self, e):
        if self.loader:
            e.ignore()
            return warn(self, "Дождитесь ответа сайта.")
        if self.current:
            e.ignore()
            if (
                QMessageBox.question(
                    self,
                    "Прервать загрузку?",
                    "Сохранить прогресс и выйти? Продолжить можно будет в разделе «Загрузки».",
                )
                == QMessageBox.StandardButton.Yes
            ):
                if not self.current:
                    e.accept()
                    return
                self.pending.clear()
                self.current.finished.connect(lambda: QTimer.singleShot(0, self.close))
                self.stop()
            return
        e.accept()
