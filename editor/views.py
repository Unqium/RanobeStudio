import difflib
import html
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTextBrowser,
    QWidget,
)

from editor.service import Client, Project, resolve
from editor.storage import DEFAULT
from editor.style import (
    ACC,
    INK,
    MINT,
    MUTED,
    RED,
    btn,
    combo,
    field,
    label,
    layout,
    row,
)
from editor.sync import Options, lines, names

PROFILES = ["Стандартный", "Осторожный", "Ускоренный", "Свой профиль"]


def profile_changed(o):
    if o.profile != PROFILES[-1]:
        o.guard = o.profile == PROFILES[1]
        o.fast = o.profile == PROFILES[2]
        o.threshold = 82 if o.guard else 70
    return o


from interaction import defer


def warn(parent, msg):
    if defer(parent, lambda: warn(parent, msg)):
        return
    QMessageBox.warning(parent, "RanobeLib Editor", str(msg)[:550])


def ask(parent, title, msg):
    dlg = QMessageBox(parent)
    dlg.setWindowTitle("RanobeLib Editor")
    dlg.setTextFormat(Qt.TextFormat.PlainText)
    dlg.setText(title)
    dlg.setInformativeText(msg)
    yes = dlg.addButton("Продолжить", QMessageBox.ButtonRole.AcceptRole)
    no = dlg.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
    dlg.setDefaultButton(no)
    dlg.exec()
    return dlg.clickedButton() == yes


def checkbox(name, v):
    c = QCheckBox(name)
    c.setChecked(v)
    return c


def tip(s):
    l = label(s, 13, MUTED)
    l.setWordWrap(True)
    return l


class ProjectDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Проект")
        self.resize(710, 540)
        cfg = parent.config
        root = layout(False, self, 13, 22)
        root.addWidget(label("Подключение проекта", 22, INK, True))
        self.url = field("https://ranobelib.me/ru/book/…", cfg.get("url", ""))
        self.team = field("ID или ссылка на команду", cfg.get("team", ""))
        self.volume = field("Все", cfg.get("volume", ""))
        self.epub = field("Выберите файл .epub", cfg.get("epub", ""))
        self.reports = field("", cfg.get("reports_dir", str(DEFAULT)))
        self.token = field("Нужен для записи", parent.token)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.branch = field("Из ссылки", str(cfg.get("branch_id") or ""))
        self.url.textEdited.connect(lambda *_: self.branch.clear())
        for edit in (self.url, self.team, self.epub):
            edit.setCursorPosition(0)
        self.choices = combo(["Из ссылки или по команде"])
        self.choices.hide()
        self.choices.activated.connect(
            lambda idx: self.branch.setText(str(self.choices.itemData(idx) or ""))
        )
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(18)
        form.addRow("Ссылка на тайтл", self.url)
        form.addRow("API-токен", row(self.token, btn("", self.show_key, "eye")))
        form.addRow("Команда", self.team)
        form.addRow(
            "Номер ветки",
            row(
                self.branch,
                label("Том"),
                self.volume,
                btn("Найти ветки", self.detect, "magnifying-glass"),
            ),
        )
        form.addRow("", self.choices)
        form.addRow("Источник", row(self.epub, btn("", self.open_file, "folder-open")))
        form.addRow("Отчёты", row(self.reports, btn("", self.open_reports, "folder")))
        root.addLayout(form)
        self.note = tip(
            "Токен хранится только до закрытия приложения. Читать публичные главы можно без него. Для просмотра EPUB достаточно выбрать книгу."
        )
        root.addWidget(self.note)
        root.addStretch()
        root.addLayout(
            row(
                None,
                btn("Отмена", self.reject),
                btn("Сохранить", self.save, "check", "primary"),
            )
        )

    def show_key(self):
        self.token.setEchoMode(
            QLineEdit.EchoMode.Password
            if self.token.echoMode() == QLineEdit.EchoMode.Normal
            else QLineEdit.EchoMode.Normal
        )

    def open_file(self):
        p = QFileDialog.getOpenFileName(
            self, "Книга EPUB", self.epub.text(), "EPUB (*.epub)"
        )[0]
        if p:
            self.epub.setText(p)

    def open_reports(self):
        p = QFileDialog.getExistingDirectory(self, "Папка отчётов", self.reports.text())
        if p:
            self.reports.setText(p)

    def detect(self):
        try:
            p = Project.parse(
                self.url.text(),
                self.team.text(),
                self.volume.text(),
                self.branch.text(),
            )
            self.note.setText("Запрашиваю список веток…")
            self.setEnabled(False)

            def loaded(data):
                self.setEnabled(True)
                self.choices.clear()
                self.choices.addItem(
                    "Выберите ветку" if data else "Основная ветка", None
                )
                for b in data:
                    self.choices.addItem(
                        f"{b['id']}  ·  {b.get('name', '')}  ·  "
                        + ", ".join(t["name"] for t in b.get("teams", [])),
                        b["id"],
                    )
                self.choices.show()
                try:
                    choice = resolve(p, data)
                    self.branch.setText(str(choice.bid or ""))
                    self.choices.setCurrentIndex(
                        max(0, self.choices.findData(choice.bid))
                    )
                    self.note.setText("Проверьте выбранную ветку и команду.")
                except ValueError as ex:
                    self.note.setText(str(ex))

            def failed(s):
                self.setEnabled(True)
                self.note.setText(s)

            api = Client(self.token.text())
            self.parent().task(lambda: api.branches(p), loaded, failed)
        except Exception as ex:
            warn(self, ex)

    def save(self):
        if not Path(self.epub.text()).is_file():
            return warn(self, "Выберите книгу EPUB.")
        cfg = dict(
            url=self.url.text().strip(),
            epub=self.epub.text(),
            team=self.team.text().strip(),
            volume=self.volume.text().strip(),
            reports_dir=self.reports.text().strip() or str(DEFAULT),
            branch_id=self.branch.text().strip(),
        )
        try:
            if cfg["url"]:
                p = Project.parse(
                    cfg["url"], cfg["team"], cfg["volume"], cfg["branch_id"]
                )
                cfg["branch_id"] = p.bid
                cfg["url"] = (
                    "https://ranobelib.me/ru/book/"
                    + p.slug
                    + (f"?bid={p.bid}" if p.bid else "")
                )
            self.result_config = cfg
            self.accept()
        except ValueError as ex:
            warn(self, ex)


class Settings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Параметры обработки")
        self.resize(640, 610)
        o = parent.options
        root = layout(False, self, 10, 22)
        root.addWidget(label("Параметры обработки", 22, INK, True))
        f = QFormLayout()
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(18)
        self.profile = combo(PROFILES, o.profile)
        self.mode = combo(["Синхронизация", "Дополнение", "Без изменений"], o.mode)
        self.captions = combo(["Абзац", "Описание", "Нет"], o.captions)
        self.titles = checkbox("Обновлять названия по EPUB", o.titles)
        self.moderate = checkbox(
            "Отправлять на модерацию, если сайт разрешил замену", o.moderate
        )
        self.moderate.setToolTip(
            "После отказа 403 с разрешением замены глава встанет в отдельную очередь. При лимите 429 заявки подождут. Продолжить можно из истории."
        )
        self.fast = checkbox("Использовать снимок не старше трёх секунд", o.fast)
        self.follow = checkbox("Продолжать после отдельного отказа 403", o.follow)
        self.auto = checkbox("Адаптировать интервал", o.auto)
        self.guard = checkbox("Откладывать все главы с предупреждениями", o.guard)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(1, 600)
        self.delay.setValue(o.delay)
        self.delay.setSuffix(" с")
        self.threshold = QSpinBox()
        self.threshold.setRange(1, 100)
        self.threshold.setValue(o.threshold)
        self.threshold.setSuffix(" %")
        f.addRow("Профиль", self.profile)
        f.addRow("Иллюстрации", self.mode)
        f.addRow("Подписи", self.captions)
        f.addRow("Порог сходства", self.threshold)
        f.addRow("Интервал", row(self.delay, self.auto))
        root.addLayout(f)
        self.info = tip("")
        root.addWidget(self.info)
        for w in [self.titles, self.guard, self.fast, self.follow, self.moderate]:
            root.addWidget(w)
        root.addWidget(
            tip(
                "Возможное смещение глав и крайне низкое сходство требуют просмотра в любом профиле. Ускорение уменьшает защиту от параллельной правки."
            )
        )
        root.addStretch()
        root.addLayout(
            row(
                None,
                btn("Отмена", self.reject),
                btn("Применить", self.accept, "check", "primary"),
            )
        )
        self.mode.currentIndexChanged.connect(self.hint)
        self.hint()
        self.profile.activated.connect(self.change)
        for signal in [
            self.guard.clicked,
            self.fast.clicked,
            self.threshold.valueChanged,
        ]:
            signal.connect(lambda *_: self.profile.setCurrentIndex(3))

    def hint(self):
        self.info.setText(
            [
                "EPUB задаёт состав и порядок артов. Лишние изображения будут убраны, в том числе если в главе EPUB нет ни одного арта.",
                "Существующие арты сохранятся. Недостающие изображения будут добавлены из EPUB.",
                "Сохраняются иллюстрации сайта. Арты и подписи из EPUB не добавляются.",
            ][self.mode.currentIndex()]
        )
        self.captions.setEnabled(self.mode.currentIndex() != 2)

    def change(self, idx):
        if idx == 3:
            return
        opt = profile_changed(Options(profile=PROFILES[idx]))
        self.guard.setChecked(opt.guard)
        self.fast.setChecked(opt.fast)
        self.threshold.setValue(opt.threshold)
        self.profile.setCurrentIndex(idx)

    def options(self):
        return Options(
            self.profile.currentText(),
            self.mode.currentText(),
            self.captions.currentText(),
            self.titles.isChecked(),
            self.moderate.isChecked(),
            self.fast.isChecked(),
            self.auto.isChecked(),
            self.delay.value(),
            self.threshold.value(),
            self.follow.isChecked(),
            self.guard.isChecked(),
        )


def diff_html(a, b):
    outs = [[], []]
    for op, x, y, u, v in difflib.SequenceMatcher(
        None, a, b, autojunk=False
    ).get_opcodes():
        for side, items in enumerate((a[x:y], b[u:v])):
            for t in items:
                col = "#c8bab5" if op == "equal" else ("#ff442e", "#7ce0cb")[side]
                marker = "" if op == "equal" else ("−  ", "+  ")[side]
                outs[side].append(
                    f'<p style="color:{col};line-height:135%">{marker}{html.escape(t) or "&nbsp;"}</p>'
                )
    return ["".join(o) for o in outs]


def image_widget(raw, w=160, h=196):
    p = QPixmap()
    p.loadFromData(raw)
    l = QLabel()
    l.setFixedSize(w, h)
    l.setAlignment(Qt.AlignmentFlag.AlignCenter)
    l.setPixmap(
        p.scaled(
            w,
            h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )
    return l


class Compare(QDialog):
    def __init__(self, parent, n, plan=None, start_art=False, site_name=None):
        super().__init__(parent)
        self.resize(1060, 730)
        self.setWindowTitle("Сравнение главы")
        root = layout(False, self, 13, 20)
        ch = parent.book.get(n) if parent.book and not plan else None
        title = plan["new"]["name"] if plan else ch.name
        root.addWidget(label(f"Глава {n}   ·   {title}", 20, INK, True))
        if plan:
            info = "   ·   ".join(plan["changes"] + plan["issues"]) or "Глава совпадает"
            root.addWidget(tip(info))
            left, right = diff_html(
                lines(plan["old"]["content"], True), lines(plan["new"]["content"], True)
            )
        else:
            left = "Для сравнения с сайтом запустите сверку диапазона."
            right = "".join("<p>" + html.escape(t) + "</p>" for t in ch.lines)
        if plan:
            site_name = plan["old"]["name"]
        if site_name is not None:

            def heading(name):
                return "<h3>" + html.escape(name or "Без названия") + "</h3>"

            left = heading(site_name) + left
            right = heading(title) + right
        tools = layout(True)
        tools.addWidget(
            label("Сайт до обработки" if plan else "Сайт", 15, RED, True), 1
        )
        tools.addWidget(label("После обработки" if plan else "EPUB", 15, MINT, True), 1)
        root.addLayout(tools)
        from PyQt6.QtWidgets import QStackedWidget

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        both = QSplitter()
        self.stack.addWidget(both)
        self.views = []
        for htmltext in (left, right):
            x = QTextBrowser()
            x.setHtml(htmltext)
            both.addWidget(x)
            self.views.append(x)
        sync = checkbox("Прокручивать вместе", True)
        for i in [0, 1]:

            def scroll(v, i=i):
                a = self.views[i].verticalScrollBar()
                b = self.views[1 - i].verticalScrollBar()
                if sync.isChecked() and a.maximum():
                    b.blockSignals(True)
                    b.setValue(round(v * b.maximum() / a.maximum()))
                    b.blockSignals(False)

            self.views[i].verticalScrollBar().valueChanged.connect(scroll)
        split = QSplitter()
        self.stack.addWidget(split)
        media = parent.store.media
        for side in range(2):
            area = QScrollArea()
            area.setWidgetResizable(True)
            split.addWidget(area)
            inner = QWidget()
            area.setWidget(inner)
            v = layout(False, inner, 10, 10)
            count = 0
            if plan:
                doc = plan["new" if side else "old"]["content"]
                pos = 0
                for node in doc["content"]:
                    if node["type"] != "image":
                        pos += len(lines(dict(content=[node])))
                        continue
                    for k in names(node):
                        h = k[5:] if k.startswith("epub:") else plan["media"].get(k)
                        if h:
                            v.addWidget(
                                image_widget(media.get(h), 300, 350),
                                0,
                                Qt.AlignmentFlag.AlignCenter,
                            )
                            cap = node["attrs"].get("description") or next(
                                (
                                    i.get("caption") or i.get("alt")
                                    for i in plan["art"]
                                    if i["key"] == k
                                ),
                                None,
                            )
                            caption = label(
                                (cap or "Иллюстрация") + f"    ·    После абзаца {pos}",
                                13,
                                ACC,
                            )
                            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
                            caption.setWordWrap(True)
                            v.addWidget(caption)
                            count += 1
            elif side:
                for im in ch.art:
                    v.addWidget(image_widget(parent.book.bytes(im["src"]), 300, 350))
                    v.addWidget(label(im["caption"] or im["alt"]))
                    count += 1
            if not count:
                v.addWidget(
                    tip(
                        "Нет иллюстраций"
                        if plan or side
                        else "Для сравнения нужна сверка."
                    )
                )
            v.addStretch()
        for i in [0, 1]:

            def art_scroll(v, i=i):
                a = split.widget(i).verticalScrollBar()
                b = split.widget(1 - i).verticalScrollBar()
                if sync.isChecked() and a.maximum():
                    b.blockSignals(True)
                    b.setValue(round(v * b.maximum() / a.maximum()))
                    b.blockSignals(False)

            split.widget(i).verticalScrollBar().valueChanged.connect(art_scroll)
        self.stack.setCurrentIndex(int(start_art))
        from transitions import dialog_tabs
        dialog_tabs(self,self.stack)
        root.addLayout(
            row(
                btn("Текст", lambda: self.stack.setCurrentIndex(0), "file-text"),
                btn("Арты", lambda: self.stack.setCurrentIndex(1), "image"),
                sync,
                None,
                btn("Закрыть", self.accept),
            )
        )
