"""Headless GUI integration. Uses an isolated folder and a fake HTTP service."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

temp = tempfile.TemporaryDirectory()
os.environ["RLE_TEST_HOME"] = temp.name
from PyQt6.QtTest import QTest

from editor.main import (
    DONE,
    PLAN,
    PENDING,
    Settings,
    UIHOME,
    UNDO,
    WRITE,
    Compare,
    QApplication,
    QIcon,
    Qt,
    Window,
    store_json,
    style,
    traceback,
)
from editor.test_core import Fake, image, paragraph
from editor.storage import QUEUED
from editor.service import RateLimit


def verify(epub):
    app = QApplication([])
    app.setStyle("Fusion")
    style(app, UIHOME)
    app.setWindowIcon(QIcon("editor.ico"))
    errors = []

    def onerror(t, e, tb):
        errors.append(str(e))
        traceback.print_exception(t, e, tb)

    sys.excepthook = onerror
    save = Path("testdata")
    save.mkdir(exist_ok=True)
    opt = dict(
        url="https://ranobelib.me/ru/book/100--test?bid=32",
        branch_id=32,
        volume="1",
        team="5",
        epub=str(epub),
        reports_dir=str(UIHOME / "reports"),
    )
    opt.update({"from": "10", "to": "10"})
    store_json(UIHOME / "settings5.json", opt)
    w = Window()
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.resize(1200, 820)
    w.show()

    def wait():
        for i in range(600):
            QTest.qWait(30)
            if not w.busy:
                return
        raise RuntimeError("UI timeout")

    wait()
    assert w.book and w.book[10]
    w.book.identifier = ""
    n = 10
    s = Fake()
    s.data["content"]["content"] = [paragraph(t) for t in w.book[n].lines]
    s.data["content"]["content"].insert(50, image("b"))
    s.items["b"] = w.book.bytes(w.book[n].art[-1]["src"])
    w.history_job = lambda k: None
    w.token = "fake"
    with (
        patch("editor.main.Client", lambda *args: s),
        patch("editor.main.ask", lambda *args: True),
        patch("editor.main.warn", lambda _, msg: errors.append(str(msg))),
    ):
        s.rows = {10: dict(s.rows[10], site=None)}
        s.data["name"] = w.book[10].name
        w.mapbtn.click()
        wait()
        assert w.records[10]["state"] == "Название верно", (errors, w.records[10])
        s.data["name"] = "Другое <название>"
        w.mapbtn.click()
        wait()
        assert w.records[10]["renamed"]
        assert w.records[10]["site"] in w.table.item(w.indexes[10], 4).toolTip()
        w.filterbox.setCurrentIndex(3)
        assert not w.table.isRowHidden(w.indexes[10])
        w.store.mark(w.project(), 10, 42, PENDING, "test")
        w.mapbtn.click()
        wait()
        assert w.records[10]["state"] == PENDING
        w.store.mark(w.project(), 10, 42, None, "test")
        assert not s.writes and not s.replacements
        s.moderate = False
        w.preview.click()
        wait()
        assert w.records[10]["state"] == PLAN, (w.records, errors)
        assert not s.writes
        key = w.key
        view = Compare(w, 10, w.store.load(key, 10), True)
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        assert s.data["name"] in view.views[0].toPlainText()
        assert w.book[10].name in view.views[1].toPlainText()
        view.show()
        QTest.qWait(100)
        view.grab().save(str(save / "compare.png"))
        view.reject()
        w.begin(WRITE, key, [10])
        wait()
        assert w.records[10]["state"] == DONE, (w.records, errors)
        w.navigate(3)
        w.navigate(4)
        assert w.jt.rowCount() == 2
        w.navigate(0)
        w.begin(UNDO, w.key, [10])
        wait()
        assert w.records[10]["state"] == DONE, (w.records, errors)
        assert len(s.writes) == 2
        for i in [3, 4, 0, 1, 2, 0]:
            w.navigate(i)
            QTest.qWait(50)

        def edit(dialog):
            dialog.change(0)
            dialog.moderate.setChecked(True)
            dialog.delay.setValue(2.5)
            return True

        w.profile_set(2)
        with patch.object(Settings, "exec", edit):
            w.settings()
        expected = w.options
        assert expected.moderate and not expected.fast
        s.refusal = True
        with patch.object(
            s, "submit", side_effect=RateLimit("POST", {"Retry-After": "91"})
        ):
            w.begin(WRITE)
            for _ in range(500):
                QTest.qWait(20)
                if "Очередь заявок" in w.note.text():
                    break
            assert w.busy and w.flow.isVisible() and w.flow_counts[QUEUED] == 1, (
                errors,
                w.note.text(),
                w.flow.text(),
            )
            assert "Пауза заявок" in w.flow.text()
            w.filterbox.setCurrentIndex(6)
            assert not w.table.isRowHidden(w.indexes[10])
            w.grab().save(str(save / "queue510.png"))
            w.pausebtn.click()
            assert w.paused.is_set()
            w.stopbtn.click()
            wait()
            assert w.store.rows(w.key)[10]["state"] == QUEUED
            assert w.store.job(w.key)["state"] == "Остановлено"
            assert not w.flow.isVisible()
            w.navigate(3)
            assert w.ht.rowCount() == 1 and w.ht.item(0, 2).text() == QUEUED
            w.navigate(0)
            with w.store.db() as c:
                c.execute("UPDATE pacing SET ready=0")
        before = len(s.writes)
        w.begin(WRITE, resume=w.key)
        wait()
        assert len(s.writes) == before and len(s.replacements) == 1, (errors, w.records)
        assert w.records[10]["state"] == PENDING
        w.close()
        assert "fake" not in w.cfgfile.read_text("utf8")
        w = Window()
        wait()
        assert w.options == expected and not w.token
        assert w.profile.currentText() == "Стандартный"
        assert Settings(w).options() == expected
        w.options.moderate = False
        w.profile_set(2)
        w.close()
        w = Window()
        wait()
        assert w.options.fast and not w.options.moderate
        w.close()
    assert not errors, errors
    print(
        "GUI: compare, reviewed write, rollback, navigation, branch titles, preferences after restart OK"
    )


if __name__ == "__main__":
    verify(sys.argv[1])
