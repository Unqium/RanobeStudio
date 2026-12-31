"""Qt workspace for new chapters. All communication runs outside the event loop."""

import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from threading import Event

from editor.style import Banner
from interaction import defer
from novel_translator.theme import (
    INK,
    MINT,
    MUTED,
    box,
    btn,
    clip,
    icon,
    label,
    layout,
    row,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QComboBox, QFileDialog, QSizePolicy, QWidget
from studio import message
from transitions import fade_page

from .grid import Grid
from .chapters import FORMATS, Chapter, read
from .core import Store, legacy, publish, validate
from .dialogs import Confirm, Edit, Preview, Range, Setup, TokenDialog

PAGES = ("Очередь глав", "Отправлено", "Ошибки")


class Task(QThread):
    progress = pyqtSignal(str)
    change = pyqtSignal(object)

    def __init__(self, parent, work):
        super().__init__(parent)
        self.work = work
        self.stop = Event()
        self.error = ""
        self.value = None

    def run(self):
        try:
            self.value = self.work(self)
        except Exception as e:
            self.error = str(e) or type(e).__name__
        finally:
            self.work = None


class Window(QWidget):
    activity = pyqtSignal()
    completed = pyqtSignal()
    sent_fraction = pyqtSignal(float)

    def __init__(self, root, preferences):
        super().__init__()
        self.setStyleSheet("Window{background:#0c0909}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.store = Store(root / "publication.sqlite3")
        self.pref = preferences
        self.old = (
            Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RanobeLibUploader"
        )
        self.job = None
        self.page = -1
        self.token = ""
        self.items = []
        self.visible_rows = []
        self.setAcceptDrops(True)
        shell = layout(True, self, 0)
        rail = box("rail")
        rail.setFixedWidth(198)
        shell.addWidget(rail)
        nav = layout(False, rail, 5, (13, 22, 13, 18))
        self.links = []
        for i, sym in enumerate(("list-bullets", "check-circle", "warning-circle")):
            b = btn(PAGES[i], lambda i=i: self.navigate(i), sym, "nav")
            b.setCheckable(True)
            b.setStyleSheet("padding-left:9px;padding-right:4px")
            self.links.append(b)
            nav.addWidget(b)
        nav.addSpacing(12)
        nav.addWidget(box("rule"))
        nav.addSpacing(10)
        self.files = btn("Из файлов", self.pick, "folder-open", "nav")
        self.paste = btn("Из буфера", self.clipboard, "clipboard-text", "nav")
        nav.addWidget(self.files)
        nav.addWidget(self.paste)
        nav.addStretch()
        self.migrate = btn("Из Uploader 2.3", self.import_old, "archive", "nav")
        self.migrate.setToolTip(
            "Скопировать прежнюю очередь и настройки в отдельный проект"
        )
        self.new = btn("Новый проект", lambda: self.setup(True), "plus", "nav")
        self.settings = btn(
            "Расписание", lambda: self.setup(schedule=True), "clock", "nav"
        )
        self.token_btn = btn("API-токен", self.edit_token, "key", "nav")
        self.token_btn.setAccessibleName("API-токен")
        for b in (self.migrate, self.new, self.token_btn, self.settings):
            nav.addWidget(b)
        nav.addSpacing(7)
        nav.addWidget(box("rule"))
        nav.addSpacing(9)
        self.schedule = label("", 13, MUTED)
        nav.addWidget(self.schedule)
        v = layout(False, gap=12, m=(22, 18, 22, 15))
        shell.addLayout(v, 1)
        self.heading = label("", 24, INK, True)
        self.projects = QComboBox()
        self.projects.setMinimumWidth(175)
        self.projects.setMaximumWidth(330)
        self.projects.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.projects.activated.connect(
            lambda i: self.select(self.projects.itemData(i))
        )
        self.edit_project = btn("Проект", self.setup, "pencil-simple")
        self.erase = btn("Удалить проект…", self.delete_project, "trash", "ghost")
        self.erase.setToolTip("Удалить текущий проект и его локальную историю")
        v.addLayout(
            row(self.heading, None, self.projects, self.edit_project, self.erase)
        )
        self.banner = Banner()
        self.banner.setFixedHeight(110)
        self.banner.image.setFixedSize(54, 78)
        self.banner.setbook(None)
        self.banner.image.setPixmap(icon("upload-simple", "#ff4930").pixmap(48, 48))
        self.banner.meta.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        v.addWidget(self.banner)
        self.bar = QWidget()
        controls = layout(True, self.bar, 5)
        self.span = Range(self.mark)
        controls.addWidget(self.span)
        controls.addStretch()
        self.retry = btn(
            "Вернуть в очередь", self.retry_selected, "arrow-counter-clockwise"
        )
        self.resolve = btn("Уже на сайте", self.resolve_unknown, "check")
        self.edit = btn("Изменить", self.edit_selected, "pencil-simple")
        self.remove = btn("", self.delete, "trash")
        self.remove.setMinimumWidth(114)
        self.remove.setAccessibleName("Убрать главы из очереди")
        for b in (self.retry, self.resolve, self.edit, self.remove):
            controls.addWidget(b)
        v.addWidget(self.bar)
        self.grid = Grid(
            ["", "Глава", "Название", "Знаков", "Состояние"],
            2,
            [48, 89, 0, 96, 152],
            self.checked,
        )
        self.grid.selectionModel().selectionChanged.connect(self.selection_changed)
        self.grid.doubleClicked.connect(lambda index: self.open_edit(index.row()))
        self.marked_count = 0
        v.addWidget(self.grid, 1)
        self.blank = QWidget()
        empty = layout(False, self.blank, 11)
        empty.addStretch()
        self.empty_title = label("", 19, INK, True)
        self.empty_text = label("", 14, MUTED)
        for w in (self.empty_title, self.empty_text):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.addWidget(w)
        empty.addSpacing(4)
        self.add = btn("Выбрать файлы", self.pick, "folder-open", "primary")
        self.from_clip = btn("Из буфера", self.clipboard, "clipboard-text")
        empty.addLayout(row(None, self.add, self.from_clip, None))
        empty.addStretch()
        v.addWidget(self.blank, 1)
        v.addWidget(box("rule"))
        self.info = clip("", 13)
        self.info.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.check = btn("Проверить", lambda: self.start("check"), "check-circle")
        self.check.setToolTip("Проверить отмеченные главы без отправки")
        self.once = btn("Первую…", lambda: self.start("once"))
        self.once.setToolTip("Отправить первую отмеченную главу")
        self.go = btn(
            "Отправить…", lambda: self.start("all"), "paper-plane-tilt", "primary"
        )
        self.stop = btn("Остановить", self.cancel, "stop")
        footer = row(self.info, self.check, self.once, self.go, self.stop)
        footer.setStretch(0, 1)
        v.addLayout(footer)
        self.switch_project(self.pref.value("publisher/id", 1, type=int))
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.pick)

    @property
    def busy(self):
        return self.job is not None

    def set_token(self, value):
        self.token = value
        self.token_btn.setIcon(icon("key", MINT if value else MUTED))
        self.token_btn.setToolTip(
            "Токен введён. Заменить или удалить"
            if value
            else "Ввести API-токен RanobeLib"
        )

    def edit_token(self):
        if self.busy:
            return
        d = TokenDialog(self, bool(self.token))
        try:
            if d.exec():
                self.set_token(d.value)
        finally:
            d.token.clear()
            d.value = ""

    def switch_project(self, pid):
        projects = self.store.projects()
        self.projects.clear()
        for key, (p, old) in projects.items():
            self.projects.addItem(p.label, key)
        self.migrate.setVisible(
            (self.old / "queue.json").exists()
            and not any(old for _, old in projects.values())
        )
        self.select(pid if pid in projects else next(iter(projects)))

    def select(self, pid):
        if self.busy:
            return
        if getattr(self, "pid", None) != pid:
            self.set_token("")
        self.pid = pid
        self.project = self.store.projects()[pid][0]
        self.projects.setCurrentIndex(self.projects.findData(pid))
        self.pref.setValue("publisher/id", pid)
        self.items = self.store.load(pid)
        self.span.lo.clear()
        self.span.hi.clear()
        self.navigate(
            0
            if not self.items or any(c.status == "pending" for c in self.items)
            else (2 if any(c.status != "done" for c in self.items) else 1)
        )

    def setup(self, new=False, schedule=False):
        if self.busy:
            return
        locked = any(c.status in ("done", "unknown") for c in self.items)
        try:
            self.project.destination()
        except ValueError:
            locked = False
        d = Setup(self, None if new else self.project, locked and not new)
        if schedule:
            d.delay.setFocus()
            d.delay.amount.selectAll()
        if not d.exec():
            return
        p = d.result_project
        if new:
            self.switch_project(self.store.create(p))
        else:
            self.store.configure(self.pid, p)
            self.project = p
            self.projects.setItemText(self.projects.findData(self.pid), p.label)
            self.update_project_info()
        return True

    @fade_page("page")
    def navigate(self, i):
        self.page = i
        for j, b in enumerate(self.links):
            b.setChecked(i == j)
        self.heading.setText(PAGES[i])
        self.refresh()

    def update_project_info(self):
        p = self.project
        self.banner.title.setText(p.label)
        self.banner.title.setToolTip(p.label)
        try:
            meta = p.summary()
        except ValueError:
            meta = "Укажите тайтл и команду в настройках проекта"
        self.banner.meta.setText(meta)
        self.banner.meta.setToolTip(meta)
        self.schedule.setText(p.schedule_text())

    def refresh(self):
        self.update_project_info()
        self.items.sort(key=lambda c: Decimal(c.num))
        self.groups = [[], [], []]
        for c in self.items:
            self.groups[
                0
                if c.status in ("pending", "sending")
                else 1
                if c.status == "done"
                else 2
            ].append(c)
        for i, g in enumerate(self.groups):
            self.links[i].setText(
                "  "
                + ("Очередь" if i == 0 else PAGES[i])
                + (f"  {len(g)}" if g else "")
            )
        self.visible_rows = self.groups[self.page]
        self.files.setVisible(self.page != 0 or bool(self.visible_rows))
        self.paste.setVisible(self.page != 0 or bool(self.visible_rows))
        rows = self.visible_rows
        self.indices = {c.uid: i for i, c in enumerate(rows)}
        self.grid.setVisible(bool(rows))
        self.bar.setVisible(bool(rows))
        self.blank.setVisible(not rows)
        self.empty_title.setText(
            ("Добавьте главы", "Отправленных глав пока нет", "Ошибок нет")[self.page]
        )
        self.empty_text.setText(
            (
                "Перетащите готовый EPUB, TXT, MD или DOCX в окно",
                "Здесь появится история отправки по проекту",
                "В этом проекте нет глав для повторной проверки",
            )[self.page]
        )
        for b in (self.add, self.from_clip, self.span, self.remove):
            b.setVisible(self.page == 0)
        self.retry.setVisible(self.page == 2)
        self.resolve.setVisible(
            self.page == 2 and any(c.status == "unknown" for c in rows)
        )
        self.edit.setText("  Изменить" if self.page == 0 else "  Открыть")
        self.grid.rows.reset_rows(rows, self.page)
        self.grid.setColumnHidden(0, self.page != 0)
        self.grid.setColumnWidth(4, 171 if self.page == 1 else 140)
        if self.page == 0 and rows:
            checked = [c for c in rows if c.selected] or rows
            self.span.lo.setText(checked[0].num)
            self.span.hi.setText(checked[-1].num)
        self.controls()
        if not self.busy:
            self.summary()

    def status(self, text):
        self.info.setText(text)
        self.info.setToolTip(text)

    def summary(self):
        if self.page == 0:
            n = self.marked_count = sum(c.selected for c in self.visible_rows)
            self.selection_changed()
            self.status(
                f"Отмечено {n} из {len(self.visible_rows)}"
                if self.visible_rows
                else "Очередь пуста"
            )
            for b in (self.go, self.check, self.once):
                b.setEnabled(n > 0)
        else:
            self.status(f"Всего глав — {len(self.visible_rows)}")

    def selection(self):
        return [
            self.visible_rows[r.row()]
            for r in self.grid.selectionModel().selectedRows()
            if r.row() < len(self.visible_rows)
        ]

    def controls(self):
        active = not self.busy
        for w in (
            self.files,
            self.paste,
            self.add,
            self.from_clip,
            self.projects,
            self.settings,
            self.token_btn,
            self.new,
            self.edit_project,
            self.erase,
            self.migrate,
            self.bar,
            self.grid,
        ):
            w.setEnabled(active)
        for w in (self.go, self.once, self.check):
            w.setVisible(active and self.page == 0 and bool(self.visible_rows))
        self.stop.setVisible(not active)
        self.selection_changed()

    def selection_changed(self):
        regions = self.grid.selectionModel().selection()
        n = sum(r.height() for r in regions)
        self.edit.setEnabled(n == 1)
        self.retry.setEnabled(n > 0)
        if self.page == 2:
            self.resolve.setEnabled(
                n > 0 and all(c.status == "unknown" for c in self.selection())
            )
        if self.page == 0:
            total = n or self.marked_count
            self.remove.setEnabled(total > 0)
            self.remove.setText(f"  Убрать {total}" if total else "  Убрать")
            self.remove.setToolTip(
                "Убрать выделенные строки" if n else "Убрать главы с галочками"
            )

    def checked(self, i, state):
        if self.busy or self.page != 0:
            return False
        c = self.visible_rows[i]
        try:
            self.store.mark(self.pid, [replace(c, selected=state)])
        except Exception as ex:
            message(self, "Не удалось изменить отметку", str(ex))
            return False
        c.selected = state
        self.grid.clearSelection()
        self.summary()
        return True

    def mark(self, test):
        if self.busy or self.page != 0:
            return
        changed = [
            replace(c, selected=not c.selected)
            for c in self.visible_rows
            if c.selected != test(c.num)
        ]
        if changed:
            try:
                self.store.mark(self.pid, changed)
            except Exception as ex:
                return message(self, "Не удалось изменить отметки", str(ex))
            for c in changed:
                self.visible_rows[self.indices[c.uid]].selected = c.selected
            self.grid.rows.marks()
        # Explicit bulk commands supersede any old highlighted row.
        self.grid.clearSelection()
        self.summary()

    def edit_selected(self):
        if len(self.selection()) == 1:
            self.open_edit(self.grid.selectionModel().selectedRows()[0].row())

    def open_edit(self, i):
        if self.busy:
            return
        c = self.visible_rows[i]
        d = Edit(self, c, c.status in ("done", "unknown"))
        if d.exec():
            if any(x.num == d.chapter.num and x.uid != c.uid for x in self.items):
                return message(self, "Этот номер уже занят.")
            self.store.save(self.pid, [d.chapter])
            self.items[self.items.index(c)] = d.chapter
            self.refresh()
            self.grid.selectRow(self.indices[c.uid])

    def delete(self):
        if self.busy or self.page != 0:
            return
        sel = self.selection()
        highlighted = bool(sel)
        if not sel:
            sel = [c for c in self.visible_rows if c.selected]
        if not sel or any(c.status != "pending" for c in sel):
            return
        sel.sort(key=lambda c: self.indices[c.uid])
        what = "Выделено строк" if highlighted else "Отмечено галочками"
        numbers = ", ".join(c.num for c in sel[:6])
        if len(sel) > 6:
            numbers += " … " + sel[-1].num
        if not message(
            self,
            f"Убрать из очереди глав — {len(sel)}?",
            f"«{self.project.label}» · {what} — {len(sel)}\nНомера глав — {numbers}\n\nПроект, история и исходные файлы сохранятся.",
            ["Убрать"],
        ):
            return
        try:
            self.store.delete(self.pid, sel)
        except Exception as ex:
            return message(self, "Не удалось убрать главы", str(ex))
        scroll = self.grid.verticalScrollBar()
        pos = scroll.value()
        ids = {c.uid for c in sel}
        self.items = [c for c in self.items if c.uid not in ids]
        self.refresh()
        self.grid.doItemsLayout()
        scroll.setValue(pos)

    def delete_project(self):
        if self.busy:
            return
        p = self.project
        try:
            detail = p.summary() + "\n"
        except ValueError:
            detail = ""
        if not message(
            self,
            f"Удалить проект «{p.label}»?",
            detail
            + f"В очереди — {len(self.groups[0])} · Отправлено — {len(self.groups[1])} · Ошибки — {len(self.groups[2])}\n\n"
            + "Настройки, очередь и история проекта будут удалены из Студии без возможности отмены. "
            "Главы на RanobeLib и исходные файлы останутся на месте.",
            ["Удалить проект"],
        ):
            return
        try:
            target = self.store.delete_project(self.pid)
        except Exception as ex:
            return message(self, "Не удалось удалить проект", str(ex))
        self.set_token("")
        self.switch_project(target)
        from workspace_fx import notify

        notify(self, "Проект удалён из Студии", "ok")

    def retry_selected(self):
        sel = self.selection()
        if any(c.status == "unknown" for c in sel) and not message(
            self,
            "Проверили главы на RanobeLib?",
            "Если глава уже появилась на сайте, отметьте её как отправленную.",
            ["На сайте нет"],
        ):
            return
        self.store.save(
            self.pid,
            [replace(c, status="pending", error="", selected=True) for c in sel],
        )
        self.select(self.pid)

    def resolve_unknown(self):
        sel = self.selection()
        if sel and message(
            self,
            "Главы уже есть на сайте?",
            "Они будут перенесены в историю без отправки.",
            ["Подтвердить"],
        ):
            self.store.save(
                self.pid,
                [replace(c, status="done", error="", selected=False) for c in sel],
            )
            self.select(self.pid)

    def pick(self):
        if self.busy:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Добавить главы", "", "Книги и главы (*.epub *.txt *.md *.docx)"
        )
        if files:
            self.import_files([Path(f) for f in files])

    def next_num(self):
        return max((int(Decimal(c.num)) for c in self.items), default=0) + 1

    def clipboard(self):
        if self.busy:
            return
        d = Edit(
            self,
            Chapter(
                str(self.next_num()),
                "",
                QApplication.clipboard().text(),
                "Буфер обмена",
            ),
        )
        if d.exec():
            self.append([d.chapter])

    def dragEnterEvent(self, e):
        if (
            not self.busy
            and e.mimeData().hasUrls()
            and all(
                Path(u.toLocalFile()).suffix.lower() in FORMATS
                for u in e.mimeData().urls()
            )
        ):
            from workspace_fx import accept_drop

            accept_drop(self, e)

    def dropEvent(self, e):
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls()]
        e.acceptProposedAction()
        self.import_files(paths)

    def import_files(self, paths):
        fallback = self.next_num()

        def work(job):
            batch = []
            for path in paths:
                if job.stop.is_set():
                    return []
                job.progress.emit("Читаю " + path.name)
                try:
                    batch.extend(read(path, fallback + len(batch)))
                except Exception as ex:
                    raise ValueError(f"{path.name} · {ex}") from ex
            return batch

        self.run("Читаю главы…", work, self.preview)

    def preview(self, batch):
        d = Preview(self, batch)
        if d.exec():
            self.append(d.picked)

    def append(self, batch):
        existing = {c.num for c in self.items}
        fresh = [c for c in batch if c.num not in existing]
        if not fresh:
            return message(
                self,
                "Все номера уже есть в этом проекте.",
                "Для другого тома создайте новый проект.",
            )
        if len(fresh) != len(batch) and not message(
            self,
            "Есть повторяющиеся номера",
            f"Пропустить {len(batch) - len(fresh)} и добавить {len(fresh)} новых глав?",
            ["Добавить новые"],
        ):
            return
        self.store.save(self.pid, fresh)
        self.items.extend(fresh)
        self.navigate(0)
        self.grid.scrollTo(self.grid.model().index(self.indices[fresh[0].uid], 1))

    def import_old(self):
        if not message(
            self,
            "Скопировать очередь Uploader 2.3?",
            "Закройте старый загрузчик перед переносом. Копия сохранится отдельным проектом без синхронизации. Отправленные главы останутся в истории.",
            ["Скопировать"],
        ):
            return

        def finish(data):
            p, items = data
            self.switch_project(self.store.create(p, items, True))
            self.status(f"Перенесено глав — {len(items)}")

        self.run("Читаю старую очередь…", lambda j: legacy(self.old), finish)

    def start(self, mode):
        if self.busy:
            return
        try:
            self.project.destination()
        except ValueError:
            if not self.setup():
                return
            try:
                self.project.destination()
            except ValueError as ex:
                return message(self, str(ex))
        batch = [replace(c) for c in self.items if c.selected and c.status == "pending"]
        if mode == "once":
            batch = batch[:1]
        p = self.project
        pid = self.pid

        def checked(ok):
            if not ok:
                return
            if mode == "check":
                self.status(f"Проверено {len(batch)} · без отправки")
                return
            dialog = Confirm(self, p, batch, self.token)
            try:
                if not dialog.exec():
                    return
                self.set_token(dialog.value)
            finally:
                dialog.token.clear()
                dialog.value = ""

            self.run(
                "Подготовка отправки…",
                lambda j: publish(
                    self.store,
                    pid,
                    p,
                    batch,
                    j.stop,
                    j.progress.emit,
                    j.change.emit,
                    self.token,
                ),
                lambda n: self.status(f"Отправлено {n} из {len(batch)}"),
                sending=len(batch),
            )

        self.run(
            "Проверяю главы…",
            lambda j: validate(self.store, pid, p, batch, j.stop, j.progress.emit),
            checked,
        )

    def change(self, ch):
        c = self.by_id[ch.uid]
        c.status, c.error, c.remote, c.date, c.selected = (
            ch.status,
            ch.error,
            ch.remote,
            ch.date,
            ch.selected,
        )
        if ch.uid in self.indices:
            self.grid.rows.changed(self.indices[ch.uid])

    def run(self, title, work, done, sending=0):
        if self.busy:
            return
        self.status(title)
        self.by_id = {c.uid: c for c in self.items}
        task = self.job = Task(self, work)
        self.controls()
        self.activity.emit()
        task.progress.connect(self.status)
        count = 0

        def changed(ch):
            nonlocal count
            self.change(ch)
            if sending and ch.status == "done":
                count += 1
                self.sent_fraction.emit(count / sending)

        task.change.connect(changed)

        def finish():
            self.job = None
            self.by_id.clear()
            task.deleteLater()
            self.refresh()
            self.activity.emit()
            if getattr(self.window(), "closing", False):
                return
            if task.error:
                from workspace_fx import notify

                notify(self, "Публикация · Обработка остановлена", "error")
                if any(c.status in ("failed", "unknown") for c in self.items):
                    self.navigate(2)
                self.status("Обработка остановлена")

                def alert():
                    message(self, "Не удалось завершить операцию", task.error)

                if not defer(self, alert):
                    alert()
            elif task.stop.is_set():
                self.status("Остановлено")
            else:
                if sending and task.value == sending:
                    self.completed.emit()

                def callback():
                    done(task.value)

                if not defer(self, callback):
                    callback()

        task.finished.connect(finish)
        task.start()

    def cancel(self):
        if self.job:
            self.job.stop.set()
            self.status("Завершаю текущую операцию…")
