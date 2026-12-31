"""Offline guide. The two author's files are resources, never executable instructions."""

from functools import lru_cache
from pathlib import Path

from guide_art import Scene
from novel_translator.theme import box, btn, icon, label, layout, row
from PyQt6.QtCore import QIODevice, QSaveFile, Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QWidget,
)
from studio import dark_frame, message
from transitions import fade_page

ROOT = Path(__file__).parent / "prompts"
FILES = ("01_Переводчик.txt", "02_Координатор.txt")
EXAMPLE = """[
  {
    "original": "李青",
    "rus": "Ли Цин",
    "note": "Лекарь, м. р., впервые появляется в главе 3."
  }
]"""

GLOSS_TASK = (
    """Составь по приложенному китайскому EPUB глоссарий для литературного перевода на русский. Запусти шесть субагентов уровня не ниже Sol 6.2 Medium. Раздели книгу между ними без пересечений. Выборочно изучи главы из разных частей каждого диапазона. Отбери повторяющиеся имена, прозвища, места, организации, титулы, ступени развития и ключевые понятия. Если такой режим недоступен, сообщи об этом до начала работы.

Объедини результаты в один валидный JSON-файл в UTF-8. Для каждой записи укажи китайский оригинал в original и русский перевод в rus. В note кратко объясни суть термина и контекст. Для персонажей укажи род, если он достоверно известен. Не раскрывай будущие события. Не угадывай пол и не выдумывай факты.

Не дублируй ключи. Для неоднозначных случаев вынеси варианты с номерами глав в отдельный список вопросов. Отметь ключевые термины для моего утверждения. Верни JSON отдельно от отчёта. Не начинай перевод.

Пример структуры (пример не добавляй в результат)
"""
    + EXAMPLE
)
TRANSLATE_TASK = """Работай по приложенному протоколу координатора. Используй шесть субагентов уровня Sol 6.2 Medium. Если такой режим недоступен, сообщи об этом до начала работы. Промпт переводчика и мини-глоссарий уже есть в заданиях EPUB. Не дублируй их.

Если образец ещё не утверждён, переведи первые 10–20 глав в пределах моего заказа и дождись моего решения. Затем продолжай с первой незавершённой главы. Веди журнал готовых диапазонов и спорных мест, сохраняй промежуточные результаты. Итоговый литературный перевод передай отдельным EPUB без служебного текста."""
AUDIT_TASK = """Проведи подробную сверку русского перевода с китайским EPUB и утверждённым JSON-глоссарием. Учти приложенные замечания первичной проверки. Распредели главы между шестью субагентами уровня Sol 6.2 Medium без пересечений и проверь стыки диапазонов. Если такой режим недоступен, сообщи об этом.

Проверь пропуски, дубли, смысл, числа, имена, род, обращения и оформление. Исправь подтверждённые ошибки в отдельной копии. Не меняй утверждённые термины без согласования. Передай исправленный EPUB, перечень изменений по главам и список спорных мест с цитатами для моего решения."""
LIMITS = """Как экономить лимиты

1. Раздели работу между чатами
В методике автора Dots в ChatGPT используется для длительной работы с шестью субагентами. В обычном чате утверждай ключевые термины и проверяй результат. Указанные названия моделей и оценки времени относятся к опыту автора. Доступность режимов и лимиты зависят от аккаунта.

2. Согласуй основу до массового перевода
Дай агентам разные участки книги для составления JSON. Разреши спорные варианты в одном глоссарии. В начале нового проекта проверь 10–20 глав и утверди стиль до продолжения работы.

3. Не дублируй материалы
Сборщик уже включил промпт переводчика и нужные термины в каждую главу. Координатору передай собранный EPUB и его протокол. Для уточнения конкретного места приложи только нужный фрагмент контекста.

4. Сохраняй точку продолжения
Попроси координатора отмечать готовые и принятые главы, спорные места и первый незакрытый диапазон. После паузы приложи журнал и последнюю версию файлов. Продолжи с незакрытого диапазона.

5. Проверь в два прохода
Сначала запроси короткий список проблем с номерами глав в обычном ChatGPT. Затем передай список вместе с исходником, переводом и глоссарием в Dots для полного аудита. После правок ещё раз проверь результат в обычном чате."""
BRIEFS = {
    6: ("Как экономить лимиты", "Экономия лимитов.txt", LIMITS),
    2: ("Задание для глоссария", "Глоссарий.txt", GLOSS_TASK),
    3: ("Поручение координатору", "Поручение.txt", TRANSLATE_TASK),
    4: ("Задание для аудита", "Аудит.txt", AUDIT_TASK),
    5: ("Пример глоссария", "Пример.json", EXAMPLE),
}


@lru_cache(maxsize=7)
def resource(key):
    if key in BRIEFS:
        heading, filename, text = BRIEFS[key]
        return heading, filename, text.encode("utf-8")
    return (
        "Промпт переводчика" if key == 0 else "Протокол координатора",
        FILES[key],
        (ROOT / FILES[key]).read_bytes(),
    )


def content(key):
    return resource(key)[2].decode("utf-8-sig")


def save_resource(key, path):
    data = resource(key)[2]
    output = QSaveFile(str(path))
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(output.errorString())
    if output.write(data) != len(data) or not output.commit():
        raise OSError(output.errorString())


STEPS = [
    (
        "Материалы",
        "Подготовь материалы",
        [
            "Найди китайский EPUB. Открой начало, середину и конец книги. Проверь порядок глав и читаемость иероглифов.",
            "Открой промпт переводчика и нажми «Сохранить файл». Это инструкция для субагентов.",
            "Сложи оригинал и промпт в папку новеллы. Дальше добавишь туда JSON-глоссарий.",
        ],
        "Сохрани исходный EPUB отдельно. Он понадобится для сверки готового перевода.",
    ),
    (
        "Глоссарий",
        "Утверди ключевые термины",
        [
            "Открой Dots в ChatGPT. Приложи оригинал и задание ниже. Для выборки терминов нужны 6 субагентов, минимум Sol 6.2 Medium. Отведи на это несколько часов.",
            "Запроси один JSON. В original укажи термин, в rus — перевод, в note — суть и контекст. Для персонажа добавь род, если он известен.",
            "Передай JSON в обычный ChatGPT с Sol 6.2 High. Лично утверди имена и термины, важные для всей книги. Сохрани исправленный JSON.",
        ],
        "Сначала реши спорные варианты вручную. Так не придётся исправлять одно имя в сотнях глав.",
    ),
    (
        "Сборка EPUB",
        "Собери EPUB для перевода",
        [
            "Нажми «Вставить промпт в Сборщик». В открывшемся разделе нажми «Выбрать EPUB» и укажи китайский оригинал.",
            "В строке «Глоссарий» нажми «Из файла» и выбери утверждённый JSON. Оставь включёнными примечания, чтобы сохранить род и контекст.",
            "Включи «Собрать автоматически» до загрузки последнего файла или нажми «Создать EPUB». Проверь одну главу в «Предпросмотре».",
        ],
        "К каждой главе Сборщик добавит промпт и найденные в ней термины. Не дублируй весь словарь.",
    ),
    (
        "Перевод",
        "Запусти перевод в Dots",
        [
            "Прикрепи собранный EPUB. Передай «02_Координатор.txt» и отдельно поручение о переводе с 6 субагентами Sol 6.2 Medium.",
            "Для новой книги сначала утверди перевод первых 10–20 глав. Затем продолжай с первой незавершённой главы. Запроси чистовой русский EPUB и журнал работы.",
            "По опыту автора, перевод занимает от 30 минут до 6–7 часов активной работы. Из-за лимитов процесс может растянуться на пару дней.",
        ],
        "При паузе сохрани готовые главы и журнал. При возобновлении укажи первый незавершённый диапазон.",
    ),
    (
        "Аудит",
        "Проверь перевод в два этапа",
        [
            "В обычном ChatGPT приложи перевод, китайский оригинал и утверждённый JSON. Попроси найти главные ошибки и привести номера глав с цитатами.",
            "В Dots передай все три файла и список замечаний. Поручи глубокую сверку 6 субагентам Sol 6.2 Medium. Раздели главы между ними и проверь стыки.",
            "Запроси исправленный EPUB и список изменений. Спорные места реши лично по оригиналу.",
        ],
        "Сначала запроси список проблем с примерами. Полную сверку проведи в Dots.",
    ),
    (
        "Результат",
        "Проверь итоговую книгу",
        [
            "Передай исправленный EPUB в обычный ChatGPT вместе с оригиналом, JSON и замечаниями. Попроси повторно проверить исправления и найти оставшиеся проблемы.",
            "Открой чистовой EPUB. Проверь оглавление, границы глав и несколько исправленных фрагментов. Убедись, что в тексте нет промптов и рабочих заметок.",
            "Новые главы добавь через «Публикацию». Для правки уже загруженных глав открой «Редактор». В обоих случаях проверь тайтл и ветку, затем запусти проверку без записи.",
        ],
        "Файл «Для перевода» содержит задания для ИИ. Для публикации нужен чистовой EPUB.",
    ),
]


class Material(QDialog):
    def __init__(self, parent, key):
        super().__init__(parent)
        self.key = key
        heading, self.filename, _ = resource(key)
        self.setWindowTitle(heading)
        self.resize(
            min(830, parent.window().width() - 60),
            min(700, parent.window().height() - 65),
        )
        v = layout(False, self, 14, 20)
        v.addWidget(label(self.filename, 19, "#fff8f1", True))
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setPlainText(content(key))
        v.addWidget(self.view, 1)
        self.copy = btn("Скопировать", self.copy_text, "copy", "primary")
        self.save_btn = btn("Сохранить файл", self.save_file, "download-simple")
        v.addLayout(
            row(
                btn("Закрыть", self.reject, "", "ghost"), None, self.save_btn, self.copy
            )
        )
        dark_frame(self)

    def copy_text(self):
        QApplication.clipboard().setText(content(self.key))
        self.copy.setText("  Скопировано")
        self.copy.setIcon(icon("check", "#ffffff"))

    def save_file(self):
        ext = Path(self.filename).suffix
        target, _ = QFileDialog.getSaveFileName(
            self, "Сохранить файл", self.filename, f"{ext[1:].upper()} (*{ext})"
        )
        if target:
            try:
                save_resource(self.key, target)
                self.save_btn.setText("  Сохранено")
            except OSError as err:
                message(self, "Не удалось сохранить файл", str(err))


def wrap(s, size=15, color="#ecdfd8", bold=False):
    w = label(s, size, color, bold)
    w.setWordWrap(True)
    w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return w


class Guide(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.setObjectName("guide")
        self.setStyleSheet("""
            QWidget#guide QScrollArea {border:0;background:transparent}
            QPushButton#step {background:transparent;text-align:left;border:1px solid transparent;
              border-radius:9px;color:#d0c0ba;padding:9px 10px;font-weight:500}
            QPushButton#step:hover {background:#320e09;color:#fff4ea}
            QPushButton#step:checked {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
              stop:0 #710e08,stop:1 #290806);border-color:#922012;color:white;font-weight:600}
            QPushButton#step:focus {border-color:#bc3019}
            QFrame#guideTip {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #260f09,stop:1 #180b08);
              border:1px solid #502015;border-radius:10px}
            QPushButton#filelink {background:transparent;border:0;text-align:left;
              color:#f7d8c6;font-size:13px;padding:7px 4px}
            QPushButton#filelink:hover {background:#40100c;color:white}
        """)
        root = layout(True, self, 0)
        rail = box("rail")
        rail.setFixedWidth(207)
        nav = layout(False, rail, 6, (13, 22, 13, 16))
        nav.addWidget(label("  Перевод с ИИ", 19, "#fff8f4", True))
        nav.addSpacing(13)
        self.links = []
        for i, (name, _, _, _) in enumerate(STEPS):
            link = btn(
                f"{i + 1:02d}    {name}", lambda n=i: self.show_page(n), "", "step"
            )
            link.setCheckable(True)
            nav.addWidget(link)
            self.links.append(link)
        nav.addStretch(1)
        self.limits = btn(
            "Экономия лимитов", lambda: self.read(6), "lightbulb", "filelink"
        )
        nav.addWidget(self.limits)
        nav.addWidget(box("rule"))
        nav.addWidget(label("  Промпты", 13, "#bca49a", True))
        self.files = []
        for i, f in enumerate(FILES):
            b = btn(f[:-4], lambda n=i: self.read(n), "file-text", "filelink")
            nav.addWidget(b)
            self.files.append(b)
        root.addWidget(rail)
        root.addStretch(1)
        content_box = QWidget()
        content_box.setMaximumWidth(1100)
        root.addWidget(content_box, 1000)
        root.addStretch(1)
        self.body = layout(False, content_box, 13, (24, 18, 24, 16))
        self.heading = label("", 25, "#fffaf5", True)
        self.count = label("", 14, "#d1aca0", True)
        self.body.addLayout(row(self.heading, None, self.count))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.addWidget(self.scroll, 1)
        self.inner = QWidget()
        self.scroll.setWidget(self.inner)
        self.flow = layout(False, self.inner, 15, (0, 0, 4, 0))
        self.scene = Scene()
        self.flow.addWidget(self.scene)
        self.lines = []
        for i in range(3):
            mark = label(str(i + 1), 14, "#ffab82", True)
            mark.setFixedSize(26, 26)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setStyleSheet(
                mark.styleSheet()
                + "background:#391009;border:1px solid #782314;border-radius:13px;"
            )
            t = wrap("")
            group = layout(True, gap=13)
            group.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            group.addWidget(t, 1)
            t.setContentsMargins(0, 2, 0, 1)
            self.flow.addLayout(group)
            self.lines.append(t)
        tipbox = box("guideTip")
        info = layout(True, tipbox, 12, (14, 10, 14, 10))
        lamp = label("")
        lamp.setPixmap(icon("lightbulb", "#ffb469").pixmap(21, 21))
        info.addWidget(lamp)
        self.tip = wrap("", 14, "#f7d5b8")
        info.addWidget(self.tip, 1)
        self.flow.addWidget(tipbox)
        self.tools = layout(True, gap=8)
        self.flow.addLayout(self.tools)
        self.flow.addStretch()
        self.body.addWidget(box("rule"))
        self.prev = btn(
            "Назад", lambda: self.show_page(self.page - 1), "arrow-left", "ghost"
        )
        self.next = btn("Далее", self.advance, "arrow-right", "primary")
        self.next.setMinimumWidth(128)
        self.body.addLayout(row(self.prev, None, self.next))
        self.page = 0
        self.show_page(studio.preferences.value("guide/step", 0, type=int))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not hasattr(self, "flow"):
            return
        compact = self.height() < 690
        self.body.setContentsMargins(
            18 if compact else 28,
            13 if compact else 22,
            18 if compact else 28,
            12 if compact else 20,
        )
        self.body.setSpacing(9 if compact else 14)
        self.flow.setSpacing(9 if compact else min(24, round(self.height() / 43)))
        for text in self.lines:
            text.setStyleSheet(
                "color:#ecdfd8;font-size:"
                + str(15 if compact else 16 if self.height() < 880 else 17)
                + "px;"
            )
        self.scene.setFixedHeight(
            max(136, min(225, round(self.height() * 0.245), round(self.width() * 0.16)))
        )

    def advance(self):
        if self.page == 5:
            self.studio.switch(0)
        else:
            self.show_page(self.page + 1)

    def read(self, key):
        dialog = Material(self, key)
        dialog.exec()
        dialog.deleteLater()

    def insert(self):
        studio = self.studio
        if studio.busy(2) or studio.inbox[2]:
            message(self, "Проверь текущую операцию в Сборщике перед сменой промпта.")
            return
        t = studio.spaces.get(2)
        text = content(0)
        if t and t.opts.clean:
            message(
                self,
                "В Сборщике включён режим «Только китайский оригинал».",
                "Отключи его в настройках сборки, чтобы добавить промпт.",
            )
            return
        if t and t.auto_timer.isActive():
            studio.switch(2)
            return
        if (
            t
            and t.prompt
            and t.prompt.strip() != text.strip()
            and not message(
                self,
                "Заменить текущий промпт?",
                "Книга и глоссарий сохранятся.",
                ["Заменить"],
            )
        ):
            return
        t = studio.switch(2)
        if t is None:
            return
        same = t.prompt.strip() == text.strip()
        if same and t.stack.currentIndex() == 0:
            return
        t.navigate(0)
        if not same:
            if t.book and t.gloss:
                t.auto.setChecked(False)
            t.set_text(1, text, FILES[0])

    @fade_page("page")
    def show_page(self, n):
        n = max(0, min(n, len(STEPS) - 1))
        self.page = n
        self.studio.preferences.setValue("guide/step", n)
        for i, link in enumerate(self.links):
            link.setChecked(i == n)
        _, heading, paragraphs, tip = STEPS[n]
        self.heading.setText(heading)
        self.count.setText(f"Шаг {n + 1} из 6")
        self.scene.page = n
        self.scene.setAccessibleName(heading)
        self.scene.update()
        for w, line in zip(self.lines, paragraphs):
            w.setText(line)
        self.tip.setText(tip)
        self.prev.setVisible(n > 0)
        self.next.setText("  На главную" if n == 5 else "  Далее")
        self.next.setIcon(icon("house" if n == 5 else "arrow-right", "#fff8f0"))
        while self.tools.count():
            item = self.tools.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        actions = [
            [("Промпт переводчика", "file-text", 0)],
            [("Задание для Dots", "file-text", 2), ("Пример JSON", "code", 5)],
            [("Вставить промпт в Сборщик", "package", self.insert)],
            [
                ("Промпт координатора", "file-text", 1),
                ("Поручение для Dots", "chat-text", 3),
            ],
            [("Задание для аудита", "file-text", 4)],
            [
                ("Публикация", "upload-simple", lambda: self.studio.switch(5)),
                ("Редактор", "pencil-simple", lambda: self.studio.switch(3)),
            ],
        ][n]
        self.buttons = []
        for title, sym, command in actions:
            callback = (
                (lambda k=command: self.read(k))
                if isinstance(command, int)
                else command
            )
            b = btn(title, callback, sym)
            self.buttons.append(b)
            self.tools.addWidget(b)
        self.tools.addStretch()
        self.scroll.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, self.reset_scroll)

    def reset_scroll(self):
        self.scroll.verticalScrollBar().setValue(0)
