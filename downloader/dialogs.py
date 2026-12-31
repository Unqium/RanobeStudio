from PyQt6.QtWidgets import (
    QDialog,
    QInputDialog,
    QLineEdit,
    QFormLayout,
    QCheckBox,
    QFileDialog,
    QSizePolicy,
    QLabel,
    QTextBrowser,
    QWidget,
    QMessageBox,
    QTabWidget,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from downloader.style import label, btn, combo, row, layout, field, INK, MUTED
from downloader.content import render, convert
from pathlib import Path


from interaction import defer


def warn(parent, msg):
    if defer(parent, lambda: warn(parent, msg)):
        return
    box = QMessageBox(parent)
    box.setWindowTitle("RanobeLib Downloader")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(str(msg)[:1800])
    box.exec()


def checkmark(s, on):
    w = QCheckBox(s)
    w.setChecked(on)
    return w


def small(s):
    w = label(s, 13, MUTED)
    w.setWordWrap(True)
    return w


def fit(w, x, y):
    screen = w.screen().availableGeometry()
    w.resize(min(x, screen.width() - 28), min(y, screen.height() - 52))


def clipped(txt="", size=14, color=INK, bold=False):
    w = label(txt, size, color, bold)
    w.setToolTip(txt)
    w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return w


class Options(QDialog):
    def __init__(self, parent, current):
        super().__init__(parent)
        fit(self, 625, 550)
        self.setWindowTitle("Параметры загрузки")
        v = layout(False, self, 14, 22)
        v.addWidget(label("Настройки", 23, INK, True))
        tabs = QTabWidget()
        v.addWidget(tabs, 1)

        def tab(name):
            p = QWidget()
            tabs.addTab(p, name)
            return layout(False, p, 12, 16)

        book = tab("Книга")
        self.folder = field("Папка для книг", current["folder"])
        book.addWidget(label("Сохранять в", 13, MUTED))
        book.addLayout(row(self.folder, btn("Выбрать", self.pick, "folder")))
        f = QFormLayout()
        f.setVerticalSpacing(12)
        self.fmt = combo(["EPUB", "FB2", "HTML", "TXT"], current["format"])
        self.look = combo(["Оригинал", "Для чтения", "Для RanobeLib Editor"])
        self.look.setCurrentIndex(current["style"])
        f.addRow("Формат", self.fmt)
        f.addRow("Оформление", self.look)
        book.addLayout(f)
        self.checks = {}

        def switch(t, k, s):
            w = checkmark(s, current[k])
            t.addWidget(w)
            self.checks[k] = w

        switch(book, "group", "Группировать главы по томам в оглавлении EPUB")
        switch(book, "translator", "Указывать переводчика в конце каждой главы")
        self.tip = small("")
        book.addWidget(self.tip)
        book.addStretch()
        art = tab("Иллюстрации")
        switch(art, "cover", "Добавлять обложку")
        switch(art, "images", "Включать иллюстрации и подписи")
        art.addWidget(label("Качество изображений", 13, MUTED))
        self.quality = combo(
            [
                "Оригинал   ·   без сжатия JPEG и PNG",
                "Высокое   ·   до 2000 × 3000",
                "Компактное   ·   до 900 × 1300",
            ]
        )
        self.quality.setCurrentIndex(current["quality"])
        art.addWidget(self.quality)
        art.addWidget(
            small(
                "Для максимальной скорости без артов отключите иллюстрации. TXT содержит только текст."
            )
        )
        art.addStretch()
        net = tab("Загрузка")
        switch(net, "slow", "Бережный режим для нестабильного соединения")
        net.addWidget(
            small(
                "В обычном режиме программа загружает несколько глав параллельно и учитывает лимит сайта. В бережном режиме запросы идут по очереди."
            )
        )
        switch(net, "keep", "Хранить главы для обновлений и повторной сборки")
        net.addWidget(
            small(
                "Во время загрузки главы сохраняются на компьютере для восстановления. Копии изображений хранятся до очистки кэша. Готовые книги при очистке сохранятся."
            )
        )
        net.addLayout(row(btn("Очистить кэш", parent.clearcache, "trash"), None))
        net.addStretch()
        access = tab("Доступ")
        access.addWidget(label("Доступ к RanobeLib", 17, INK, True))
        access.addWidget(
            small(
                "Открытые главы можно скачать без входа. Для глав, доступных вашему аккаунту, укажите API-токен."
            )
        )
        self.session_token = parent.token
        self.token_button = btn("API-токен", self.edit_token, "key")
        self.access_state = label("", 13, MUTED)
        access.addLayout(row(self.token_button, self.access_state, None))
        self.token_status()
        access.addWidget(
            small(
                "Токен хранится только до закрытия приложения. Изменения вступят в силу после сохранения настроек. Текущую загрузку нужно остановить и продолжить."
            )
        )
        access.addStretch()
        from transitions import dialog_tabs
        dialog_tabs(self,tabs)
        v.addLayout(
            row(
                None,
                btn("Отмена", self.reject),
                btn("Сохранить", self.accept, "check", "primary"),
            )
        )
        self.fmt.currentTextChanged.connect(self.update_hint)
        self.look.currentIndexChanged.connect(self.update_hint)
        self.update_hint()

    def token_status(self):
        self.access_state.setText(
            "Введён для текущего сеанса" if self.session_token else "Без авторизации"
        )

    def edit_token(self):
        value, ok = QInputDialog.getText(
            self,
            "API-токен",
            "Вставьте токен. Для выхода оставьте поле пустым.",
            QLineEdit.EchoMode.Password,
        )
        if ok:
            self.session_token = value.strip()
            self.token_status()

    def update_hint(self):
        fmt = self.fmt.currentText()
        self.checks["translator"].setEnabled(self.look.currentIndex() != 2)
        self.tip.setText(
            "Для Editor выберите EPUB и главы с целыми неповторяющимися номерами."
            if self.look.currentIndex() == 2
            else {
                "TXT": "Простой текст без изображений и оформления.",
                "FB2": "Упрощённое оформление с иллюстрациями.",
                "HTML": "Единая страница со встроенными изображениями.",
                "EPUB": "Один файл с оглавлением. Отдельных HTML-файлов в папке не будет.",
            }[fmt]
        )

    def pick(self):
        p = QFileDialog.getExistingDirectory(self, "Папка для книг", self.folder.text())
        if p:
            self.folder.setText(p)

    def accept(self):
        if not Path(self.folder.text()).is_absolute():
            return warn(self, "Укажите полный путь к папке.")
        if self.look.currentIndex() == 2 and self.fmt.currentText() != "EPUB":
            return warn(self, "Для Editor нужен формат EPUB.")
        self.result_opts = dict(
            folder=self.folder.text(),
            format=self.fmt.currentText(),
            style=self.look.currentIndex(),
            quality=self.quality.currentIndex(),
            **{k: w.isChecked() for k, w in self.checks.items()},
        )
        super().accept()


def preview(parent, r, d):
    dlg = QDialog(parent)
    fit(dlg, 730, 730)
    dlg.setWindowTitle("Предпросмотр текста")
    v = layout(False, dlg, 12, 20)
    h = label("Глава " + r["n"] + "   ·   " + d["name"], 20, INK, True)
    h.setWordWrap(True)
    v.addWidget(h)
    t = QTextBrowser()
    body, _ = render(d)
    import re

    body = re.sub("<img [^>]+>", "<i>〔Иллюстрация〕</i>", body)
    t.setHtml("<style>p{font-size:16px;line-height:145%}</style>" + body)
    v.addWidget(t)
    v.addLayout(row(None, btn("Закрыть", dlg.accept)))
    dlg.exec()


class Gallery(QDialog):
    def __init__(self, parent, job):
        super().__init__(parent)
        self.setWindowTitle("Иллюстрации")
        fit(self, 820, 725)
        self.items = list(parent.db.gallery(job))
        self.i = 0
        v = layout(False, self, 12, 16)
        self.note = label("", 17, INK, True)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        v.addWidget(self.note)
        v.addWidget(self.pic, 1)
        v.addLayout(
            row(
                btn("Назад", lambda: self.go(-1), "arrow-left"),
                btn("Далее", lambda: self.go(1), "arrow-right"),
                None,
                btn("Сохранить все…", self.export, "download-simple", "primary"),
            )
        )

    def go(self, step=0):
        if not self.items:
            return
        self.i = (self.i + step) % len(self.items)
        n, data = self.items[self.i]
        self.note.setText(f"Глава {n}   ·   {self.i + 1} из {len(self.items)}")
        x = QPixmap()
        x.loadFromData(data)
        self.pic.setPixmap(
            x.scaled(
                self.pic.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.go()

    def export(self):
        path = QFileDialog.getExistingDirectory(self, "Папка для артов")
        if not path:
            return
        from downloader.exporter import safe
        import uuid

        root = Path(path) / ("Арты " + uuid.uuid4().hex[:6])
        root.mkdir()
        for i, (n, raw) in enumerate(self.items, 1):
            data, ext = convert(raw, 0)
            (root / f"{i:04d} — Глава {safe(n)}.{ext}").write_bytes(data)
        warn(self, "Сохранено в " + str(root))
