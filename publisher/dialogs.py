from dataclasses import replace
from decimal import Decimal

from novel_translator.theme import (
    GOLD,
    INK,
    MINT,
    MUTED,
    box,
    btn,
    clip,
    field,
    label,
    layout,
    row,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import (
    QDialog,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QComboBox,
    QWidget,
)
from studio import dark_frame, message

from .grid import Grid
from .chapters import guard, number
from .core import Project, normalize_token


class Dialog(QDialog):
    def __init__(self, parent, title, width=570):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, 100)
        self.v = layout(False, self, 12, 22)
        self.v.addWidget(label(title, 22, INK, True))
        dark_frame(self)

    def exec(self):
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        try:
            return super().exec()
        finally:
            self.deleteLater()

    def footer(self, text, action=None):
        self.ok = btn(text, action or self.accept, kind="primary")
        self.v.addLayout(row(None, btn("Отмена", self.reject, kind="ghost"), self.ok))


def labeled(name, widget):
    col = layout(False, gap=5)
    col.addWidget(label(name, 13, MUTED))
    col.addWidget(widget)
    return col


class Duration(QWidget):
    def __init__(self, value, unit, off):
        super().__init__()
        self.amount = field("1–100000", str(value) if value else "")
        self.amount.setClearButtonEnabled(False)
        self.amount.setValidator(QIntValidator(1, 100000, self.amount))
        self.amount.setMinimumWidth(84)
        self.unit = QComboBox()
        self.unit.addItem(off, None)
        self.unit.addItem("Секунды", "sec")
        self.unit.addItem("Минуты", "min")
        self.unit.setMinimumWidth(154)
        self.unit.setCurrentIndex(self.unit.findData(unit) if value else 0)
        line = layout(True, self, 6)
        line.addWidget(self.amount, 1)
        line.addWidget(self.unit)
        self.unit.currentIndexChanged.connect(self.sync)
        self.sync()

    def sync(self):
        active = self.unit.currentIndex() > 0
        self.amount.setVisible(active)
        self.setFocusProxy(self.amount if active else self.unit)
        if active and self.isVisible():
            self.amount.setFocus()
            self.amount.selectAll()

    def read(self):
        if not self.unit.currentData():
            return 0, "min"
        raw = self.amount.text().strip()
        if not raw.isdecimal() or not 1 <= int(raw) <= 100000:
            self.amount.setFocus()
            self.amount.selectAll()
            raise ValueError(
                "Укажите целое число от 1 до 100 000 или выберите режим без ожидания."
            )
        return int(raw), self.unit.currentData()


class Setup(Dialog):
    def __init__(self, parent, project, locked=False):
        super().__init__(parent, "Настройки проекта" if project else "Новый проект")
        p = project or Project(label="")
        self.name = field("Название книги", p.label)
        self.book = field("Ссылка или ID тайтла", p.book)
        self.team = field("Ссылка или ID команды", p.team)
        self.branch = field("Из ссылки или основная", p.branch)
        self.volume = field("1", p.volume)
        self.volume.setFixedWidth(92)
        self.v.addLayout(labeled("Название проекта", self.name))
        self.v.addLayout(labeled("Тайтл на RanobeLib", self.book))
        self.v.addLayout(labeled("Команда", self.team))
        self.v.addLayout(
            row(
                labeled("Ветка  ·  необязательно", self.branch),
                labeled("Том", self.volume),
            )
        )
        if locked:
            for w in (self.book, self.team, self.branch, self.volume):
                w.setReadOnly(True)
            self.v.addWidget(
                label(
                    "Для другого тайтла, ветки или тома создайте новый проект.",
                    13,
                    GOLD,
                )
            )
        self.v.addWidget(box("rule"))
        self.delay = Duration(p.delay, p.delay_unit, "Сразу")
        self.interval = Duration(p.interval, p.interval_unit, "Без интервала")
        self.v.addLayout(
            row(
                labeled("Задержка старта", self.delay),
                labeled("Интервал между главами", self.interval),
            )
        )
        self.footer("Сохранить", self.save)

    def save(self):
        try:
            delay, du = self.delay.read()
            interval, iu = self.interval.read()
        except ValueError as ex:
            return message(self, str(ex))
        p = Project(
            *[
                x.text().strip()
                for x in (self.name, self.book, self.team, self.branch, self.volume)
            ],
            delay,
            interval,
            du,
            iu,
        )
        if not p.label:
            return message(self, "Введите название проекта.")
        if p.book or p.team or p.branch:
            try:
                p.destination()
            except ValueError as ex:
                return message(self, str(ex))
        self.result_project = p
        self.accept()


class Edit(Dialog):
    def __init__(self, parent, ch, readonly=False):
        super().__init__(parent, "Просмотр главы" if readonly else "Текст главы", 800)
        self.resize(800, 565)
        self.chapter = ch
        self.num = field("Номер", ch.num)
        self.num.setFixedWidth(105)
        self.title = field("Без названия", ch.title)
        self.v.addLayout(
            row(labeled("Глава", self.num), labeled("Название", self.title))
        )
        self.text = QPlainTextEdit()
        self.text.setPlainText(ch.body)
        self.text.setPlaceholderText("Вставьте текст главы")
        self.v.addWidget(self.text, 1)
        self.v.addWidget(clip(ch.source))
        if ch.error:
            reason = label(ch.error, 13, GOLD)
            reason.setWordWrap(True)
            reason.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.v.addWidget(reason)
        if readonly:
            for w in (self.num, self.title, self.text):
                w.setReadOnly(True)
            self.v.addLayout(row(None, btn("Закрыть", self.reject)))
        else:
            self.footer("Сохранить", self.save)

    def save(self):
        try:
            n = number(self.num.text())
            text = self.text.toPlainText().strip()
            guard(text)
        except ValueError as ex:
            return message(self, str(ex))
        self.chapter = replace(
            self.chapter, num=n, title=self.title.text().strip(), body=text
        )
        self.accept()


class Range(QWidget):
    def __init__(self, apply, positions=False):
        super().__init__()
        self.apply = apply
        self.positions = positions
        self.lo = field("От")
        self.hi = field("До")
        l = layout(True, self, 6)
        l.addWidget(label("Позиции" if positions else "Главы", 13, MUTED))
        for w in (self.lo, self.hi):
            w.setFixedWidth(72)
            w.setClearButtonEnabled(False)
            w.returnPressed.connect(self.choose)
        l.addWidget(self.lo)
        l.addWidget(label("–", 14, MUTED))
        l.addWidget(self.hi)
        l.addWidget(btn("Отметить", self.choose))
        l.addWidget(btn("Все", lambda: apply(lambda n: True), kind="ghost"))
        l.addWidget(btn("Снять", lambda: apply(lambda n: False), kind="ghost"))

    def choose(self):
        try:
            a, b = sorted(Decimal(number(w.text())) for w in (self.lo, self.hi))
        except ValueError:
            return message(self, "Укажите начало и конец диапазона.")
        self.apply(lambda n: a <= Decimal(n) <= b)


class Preview(Dialog):
    def __init__(self, parent, items):
        super().__init__(parent, "Импорт глав", 860)
        self.resize(860, 575)
        self.items = items
        self.span = Range(self.mark, True)
        self.span.lo.setText("1")
        self.span.hi.setText(str(len(items)))
        self.count = label("", 14, INK, True)
        self.v.addLayout(row(self.span, None, self.count))
        self.grid = Grid(
            ["", "№", "Глава", "Название", "Знаков", "Источник"],
            3,
            [46, 65, 84, 0, 85, 191],
            self.changed,
            preview=True,
        )
        self.grid.doubleClicked.connect(lambda index: self.edit(index.row()))
        self.v.addWidget(self.grid, 1)
        self.grid.rows.reset_rows(items, 0)
        if any(c.images for c in items):
            self.v.addWidget(
                label(
                    "В книге есть иллюстрации. Публикация отправит только текст.",
                    13,
                    GOLD,
                )
            )
        self.v.addLayout(
            row(
                btn(
                    "Изменить главу",
                    lambda: self.edit(self.grid.currentRow()),
                    "pencil-simple",
                ),
                label("Двойной щелчок открывает текст", 13, MUTED),
                None,
            )
        )
        self.footer("Добавить в очередь", self.commit)
        self.update_count()

    def edit(self, i):
        if i < 0:
            return message(self, "Выберите главу.")
        d = Edit(self, self.items[i])
        if d.exec():
            self.items[i] = d.chapter
            self.grid.rows.changed(i)

    def changed(self, i, state):
        self.items[i].selected = state
        self.update_count()
        return True

    def mark(self, test):
        for i, c in enumerate(self.items, 1):
            c.selected = test(i)
        self.grid.rows.marks()
        self.update_count()

    def update_count(self):
        n = sum(c.selected for c in self.items)
        self.count.setText(f"Выбрано {n} из {len(self.items)}")
        self.ok.setEnabled(n > 0)

    def commit(self):
        self.picked = [c for c in self.items if c.selected]
        seen = set()
        for c in self.picked:
            if c.num in seen:
                return message(
                    self,
                    f"Повтор номера {c.num}",
                    "Снимите отметку с лишней главы или измените её номер.",
                )
            seen.add(c.num)
        self.accept()


class TokenDialog(Dialog):
    """Edit only the active publication session, never project storage."""

    def __init__(self, parent, has_token):
        super().__init__(parent, "API-токен RanobeLib", 510)
        self.value = ""
        self.token = field("Новый токен" if has_token else "Вставьте API-токен")
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setAccessibleName("API-токен RanobeLib")
        self.paste = btn("Вставить", self.replace_from_clipboard, "clipboard-text")
        self.v.addLayout(row(self.token, self.paste))
        self.v.addWidget(
            label("Только до смены проекта или закрытия Студии.", 13, MUTED)
        )
        self.remove = btn("Удалить токен", self.accept, kind="ghost")
        self.remove.setVisible(has_token)
        self.apply = btn(
            "Заменить" if has_token else "Применить", self.commit, kind="primary"
        )
        self.apply.setEnabled(False)
        self.token.textChanged.connect(
            lambda text: self.apply.setEnabled(bool(text.strip()))
        )
        self.token.returnPressed.connect(self.commit)
        self.v.addLayout(
            row(self.remove, None, btn("Отмена", self.reject, kind="ghost"), self.apply)
        )
        self.token.setFocus()

    def replace_from_clipboard(self):
        self.token.selectAll()
        self.token.paste()
        self.token.setFocus()

    def commit(self):
        try:
            self.value = normalize_token(self.token.text())
        except ValueError as ex:
            self.token.setFocus()
            self.token.selectAll()
            return message(self, str(ex))
        self.accept()


class Confirm(Dialog):
    def __init__(self, parent, p, batch, token):
        super().__init__(parent, "Отправить на RanobeLib?", 600)
        self.v.addWidget(label(p.summary(), 14, INK, True))
        summary = label(f"К отправке — {len(batch)}", 16, MINT, True)
        self.v.addWidget(summary)
        numbers = ", ".join(c.num for c in batch)
        line = clip(numbers, 14)
        line.setToolTip(numbers[:300])
        self.v.addWidget(line)
        self.v.addWidget(
            label(
                p.schedule_text("   ·   ", single=len(batch) == 1),
                14,
            )
        )
        if p.delay or len(batch) > 1 and p.interval:
            self.v.addWidget(
                label("До завершения очереди оставьте Студию открытой.", 13, GOLD)
            )
        self.token = field("API-токен", token)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.v.addLayout(
            labeled("API-токен · до смены проекта или закрытия Студии", self.token)
        )
        self.footer("Отправить", self.confirm)
        self.ok.setAutoDefault(False)
        self.ok.setDefault(False)

    def confirm(self):
        if not self.token.text().strip():
            return message(self, "Введите API-токен.")
        try:
            self.value = normalize_token(self.token.text())
        except ValueError as ex:
            self.token.selectAll()
            return message(self, str(ex))
        self.accept()
