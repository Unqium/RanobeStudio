from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QWidget,
)

from novel_translator.engine import Options
from novel_translator.terms import GlossaryIndex, parse_glossary
from novel_translator.theme import (
    INK,
    MUTED,
    box,
    btn,
    combo,
    field,
    label,
    layout,
    row,
)

TEXT = "Текст (*.txt *.md);;Все файлы (*)"
GLOSS = "Глоссарий (*.json *.txt *.tsv *.md);;Все файлы (*)"
EPUB = "Книги EPUB (*.epub)"


from interaction import defer


def error(parent, e):
    if defer(parent, lambda: error(parent, e)):
        return
    msg = QMessageBox(parent)
    msg.setWindowTitle("Сборщик   ·   Ranobe Studio")
    msg.setTextFormat(Qt.TextFormat.PlainText)
    msg.setText(str(e)[:800])
    msg.exec()


def number(value):
    w = field("", str(value))
    w.setValidator(QIntValidator(0, 9999999, w))
    w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.setMinimumWidth(55)
    w.setClearButtonEnabled(False)
    return w


def flag(text, checked=True):
    w = QCheckBox(text)
    w.setChecked(checked)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    return w


class TextDialog(QDialog):
    def __init__(self, parent, k, old):
        super().__init__(parent)
        self.setWindowTitle("Промпт" if k == 1 else "Глоссарий")
        self.resize(690, min(570, self.screen().availableGeometry().height() - 65))
        v = layout(False, self, 14, 20)
        v.addWidget(label(self.windowTitle(), 21, INK, True))
        v.addWidget(
            label(
                "Текст попадёт в начало каждой главы."
                if k == 1
                else "Вставьте JSON или пары вида 李青 → Ли Цин, по одной на строку.",
                14,
                MUTED,
            )
        )
        self.text = QPlainTextEdit()
        self.text.setPlainText(old)
        self.text.setPlaceholderText("Вставьте текст сюда (Ctrl+V)")
        v.addWidget(self.text, 1)
        self.count = label("", 13, MUTED)

        def update():
            self.count.setText(
                f"{self.text.document().characterCount() - 1:,} знаков".replace(
                    ",", " "
                )
            )

        self.text.textChanged.connect(update)
        update()

        def save():
            self.result_text = self.text.toPlainText().strip()
            try:
                if not self.result_text:
                    raise ValueError("Поле пустое.")
                if k == 2:
                    GlossaryIndex(parse_glossary(self.result_text))
                self.accept()
            except ValueError as ex:
                error(self, ex)

        v.addLayout(
            row(
                self.count,
                None,
                btn("Отмена", self.reject),
                btn("Применить", save, "check", "primary"),
            )
        )
        self.text.setFocus()


def file_field(hint, filters="", text="", callback=None):
    f = field(hint, text)

    def browse():
        p = (
            QFileDialog.getExistingDirectory(f, hint)
            if not filters
            else QFileDialog.getOpenFileName(f, hint, "", filters)[0]
        )
        if p:
            f.setText(str(Path(p)))
            if callback:
                callback(Path(p))

    b = btn("", browse, "folder-open")
    b.setToolTip(hint)
    return f, row(f, b)


class Settings(QDialog):
    def __init__(self, parent, o):
        super().__init__(parent)
        self.setWindowTitle("Настройки сборки")
        self.resize(630, 550)
        v = layout(False, self, 10, 20)
        v.addWidget(label("Настройки сборки", 21, INK, True))
        v.addWidget(label("Для текущего проекта", 13, MUTED))
        fmt = combo(["EPUB", "Один TXT"], "Один TXT" if o.txt else "EPUB")
        clean = flag("Только китайский оригинал", o.clean)
        v.addLayout(row(fmt, 12, clean, None))
        ads = flag("Убирать известные рекламные вставки", o.ads)
        v.addWidget(ads)
        v.addWidget(box("rule"))
        extra = QWidget()
        v.addWidget(extra)
        u = layout(False, extra, 8)
        u.addWidget(label("Мини-глоссарий", 16, INK, True))
        notes = flag("Включать примечания к терминам", o.notes)
        compact = flag("Убирать вложенные совпадения", o.compact)
        skip = flag("Пропускать ключи из одного иероглифа", o.skip)
        for w in [notes, compact, skip]:
            u.addWidget(w)
        u.addSpacing(6)
        u.addWidget(label("Контекст сюжета", 16, INK, True))
        story, sl = file_field("Состояние сюжета (TXT, необязательно)", TEXT, o.story)
        prev, pl = file_field("Папка переводов chapter_0001_ru.txt", text=o.previous)
        words = number(o.words)
        words.setFixedWidth(78)
        u.addLayout(sl)
        u.addLayout(pl)
        u.addLayout(row(label("Слов из конца предыдущего перевода"), words, None))
        clean.toggled.connect(extra.setDisabled)
        extra.setDisabled(o.clean)
        v.addStretch()

        def save():
            if not clean.isChecked():
                if not 100 <= int(words.text() or 0) <= 3000:
                    return error(self, "Укажите от 100 до 3 000 слов.")
                if story.text() and not Path(story.text()).is_file():
                    return error(self, "Файл состояния сюжета не найден.")
                if prev.text() and not Path(prev.text()).is_dir():
                    return error(self, "Папка с переводами не найдена.")
            self.options = Options(
                notes.isChecked(),
                compact.isChecked(),
                skip.isChecked(),
                ads.isChecked(),
                story.text(),
                prev.text(),
                int(words.text() or 800),
                clean.isChecked(),
                bool(fmt.currentIndex()),
            )
            self.accept()

        v.addLayout(
            row(
                btn("Отмена", self.reject),
                None,
                btn("Применить", save, "check", "primary"),
            )
        )
