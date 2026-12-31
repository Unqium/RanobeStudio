"""Stable GitHub releases. No background polling or executable replacement."""

import sys
import hashlib
from updater import prepare
import re
import tempfile
from pathlib import Path
import requests
from PyQt6.QtCore import (
    QObject,
    QRunnable,
    QThreadPool,
    pyqtSignal,
    QUrl,
    QStandardPaths,
)
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QDialog, QFileDialog, QTextBrowser, QProgressBar
from novel_translator.theme import btn, label, layout, row, box, MINT, INK
from html import escape

REPO = "Unqium/RanobeStudio"
BASE = "https://github.com/" + REPO + "/releases"
ROOT = Path(__file__).parent / "changes"


def version(tag):
    return (
        tuple(map(int, tag[1:].split(".")))
        if re.fullmatch(r"v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", tag)
        else ()
    )


def releases():
    response = requests.get(
        "https://api.github.com/repos/" + REPO + "/releases?per_page=50",
        timeout=(5, 12),
    )
    response.raise_for_status()
    found = {}
    for rel in response.json():
        tag = rel["tag_name"]
        if rel["draft"] or rel["prerelease"] or not version(tag):
            continue
        url = f"{BASE}/download/{tag}/RanobeStudio.exe"
        for a in rel["assets"]:
            sha = a.get("digest") or ""
            if a["browser_download_url"] == url and re.fullmatch(
                "sha256:[a-f0-9]{64}", sha
            ):
                found[tag] = ((rel["body"] or "").strip(), url, sha[7:], a["size"])
    if not found:
        raise ValueError()
    return found


def download(asset, path, progress):
    _, url, sha, size = asset
    digest = hashlib.sha256()
    temp = None
    try:
        with requests.get(url, stream=True, timeout=(8, 30)) as response:
            response.raise_for_status()
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
                temp = Path(out.name)
                for data in response.iter_content(262144):
                    out.write(data)
                    digest.update(data)
                    if out.tell() > size:
                        raise ValueError()
                    progress(int(out.tell() * 100 / size))
        if digest.hexdigest() != sha or temp.stat().st_size != size:
            raise ValueError()
        temp.rename(path)
        return path
    finally:
        if temp:
            temp.unlink(missing_ok=True)


class Signals(QObject):
    ready = pyqtSignal(object)
    percent = pyqtSignal(int)


class Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = Signals()

    def run(self):
        try:
            result = self.fn(self.signals.percent.emit)
        except Exception:
            result = None
        self.signals.ready.emit(result)


class Updates(QDialog):
    def __init__(self, parent, current):
        super().__init__(parent)
        from studio import dark_frame

        self.setWindowTitle("Ranobe Studio   ·   Обновления")
        dark_frame(self)
        self.resize(606, 505)
        self.current = "v" + current
        self.notes = {
            p.stem: p.read_text(encoding="utf-8-sig").strip()
            for p in ROOT.glob("v*.md")
        }
        self.studio = parent
        self.cancelled = False
        self.saving = False
        self.latest = None
        self.path = None
        v = layout(False, self, 14, 22)
        v.addLayout(
            row(
                label("Обновления", 24, INK, True),
                None,
                label("Установлена  " + current, 14, MINT, True),
            )
        )
        card = box("panel")
        card.setStyleSheet(
            "QFrame#panel{background:#260e0b;border:1px solid #622019;border-radius:13px}"
        )
        area = layout(False, card, 6, 14)
        self.status = label("", 16, INK, True)
        self.status.setWordWrap(True)
        self.action = btn("Проверить", self.act, "arrow-clockwise", "primary")
        line = layout(True, gap=10)
        line.addWidget(self.status, 1)
        line.addWidget(self.action)
        area.addLayout(line)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.hide()
        area.addWidget(self.bar)
        v.addWidget(card)
        v.addWidget(label("История изменений", 16, INK, True))
        self.history = QTextBrowser()
        self.history.setStyleSheet(
            "QTextBrowser{background:transparent;border:none;color:#eee0db;font-size:14px}"
        )
        v.addWidget(self.history, 1)
        v.addWidget(box("rule"))
        v.addLayout(
            row(
                btn(
                    "Все выпуски",
                    lambda: QDesktopServices.openUrl(QUrl(BASE)),
                    "arrow-square-out",
                    "ghost",
                ),
                None,
                btn("Закрыть", self.reject),
            )
        )
        self.render()

    def render(self):
        self.history.setHtml(
            "".join(
                '<div style="color:#ff7356;font-size:16px;font-weight:600">Ranobe Studio '
                + tag[1:]
                + "</div>"
                + '<p style="line-height:135%;margin-top:5px;margin-bottom:18px">'
                + escape(self.notes[tag]).replace("\n", "<br>")
                + "</p>"
                for tag in sorted(self.notes, key=version, reverse=True)
                if version(tag)
            )
        )

    def start(self, fn):
        self.action.setEnabled(False)
        self.job = Job(fn)
        self.job.signals.ready.connect(self.finish)
        self.job.signals.percent.connect(self.bar.setValue)
        QThreadPool.globalInstance().start(self.job)

    def check(self):
        self.status.setText("Проверяю выпуски…")
        self.action.setText("  Проверить")
        self.start(lambda _: releases())

    def reject(self):
        if self.saving:
            self.cancelled = True
        super().reject()

    def act(self):
        self.cancelled = False
        if self.latest and getattr(sys, "frozen", False):
            if self.studio.closing or any(
                self.studio.busy(i) for i in self.studio.spaces
            ):
                self.status.setText("Дождись завершения текущих задач")
                return
            self.saving = True
            self.bar.setValue(0)
            self.bar.show()
            self.status.setText("Загрузка " + self.latest + " · затем перезапуск")
            asset = self.asset
            self.start(lambda progress: prepare(asset, progress, download))
        elif self.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path.parent)))
        elif self.latest:
            folder = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DownloadLocation
            )
            name, _ = QFileDialog.getSaveFileName(
                self,
                "Сохранить новую версию",
                str(Path(folder) / f"RanobeStudio-{self.latest[1:]}.exe"),
                "Приложение (*.exe)",
            )
            if not name:
                return
            path = Path(name)
            if path.exists():
                self.status.setText("Выбери новое имя файла")
                return
            asset = self.asset
            self.saving = True
            self.bar.setValue(0)
            self.bar.show()
            self.status.setText("Загрузка " + self.latest)
            self.start(lambda progress: download(asset, path, progress))
        else:
            self.check()

    def finish(self, result):
        self.action.setEnabled(True)
        if self.saving:
            self.saving = False
            self.bar.hide()
            if isinstance(result, tuple):
                from shutil import rmtree

                if (
                    self.cancelled
                    or not self.isVisible()
                    or self.studio.closing
                    or any(self.studio.busy(i) for i in self.studio.spaces)
                ):
                    rmtree(result[0].parent, ignore_errors=True)
                    self.status.setText("Обновление отложено")
                    return
                self.studio.pending_update = result
                self.accept()
                self.studio.close()
                return
            self.path = result
            self.status.setText(
                "Файл проверен. Закрой Студию и запусти новый EXE."
                if result
                else "Не удалось скачать или проверить файл"
            )
            self.action.setText("  Открыть папку" if result else "  Повторить")
        elif result:
            self.notes.update({k: v[0] for k, v in result.items()})
            self.render()
            latest = max(result, key=version)
            if version(latest) > version(self.current):
                self.latest = latest
                self.asset = result[latest]
                self.status.setText(
                    "Версия "
                    + latest[1:]
                    + (" · с перезапуском" if getattr(sys, "frozen", False) else "")
                )
                self.action.setText(
                    "  Обновить" if getattr(sys, "frozen", False) else "  Скачать EXE"
                )
            else:
                self.status.setText("Установлена последняя версия")
        else:
            self.status.setText("GitHub недоступен. История сохранена локально.")
