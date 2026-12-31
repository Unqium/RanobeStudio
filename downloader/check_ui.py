from pathlib import Path
import tempfile, os, sys, json, traceback
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["RLD_HOME"] = tmp.name
from downloader import main
from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt
from downloader.network import Client
from downloader.engine import Store
from downloader.dialogs import Options, Gallery

root = Path("testdata")
root.mkdir(exist_ok=True)
from downloader.test_core import Fake, M, row

fake = Fake()
fixtures = (root / "book.json").exists()
if fixtures:
    meta, groups, bid = json.loads((root / "book.json").read_text())
else:
    meta = M
    bid = "8"
    groups = {
        bid: dict(
            title="Тест",
            rows=[row(n) for n in range(1, 16)] + [row(1, "2"), row(1, "3")],
        )
    }


class Offline(Client):
    def catalog(self, link):
        return meta, groups, bid

    def request(self, path, image=True):
        if not fixtures:
            return fake.request(path)
        return (
            root
            / (
                "0.jpg"
                if path == meta["cover"]
                else "1.jpg"
                if "58f86045" in path
                else "2.jpg"
            )
        ).read_bytes()

    def chapter(self, m, r):
        if not fixtures:
            return fake.chapter(m, r)
        return json.loads((root / (r["n"] + ".json")).read_text())


app = main.QApplication([])
app.setStyle("Fusion")
main.style(app, main.HOME)
errors = []


def err(t, e, tb):
    errors.append(e)
    traceback.print_exception(t, e, tb)


sys.excepthook = err


def wait():
    for _ in range(500):
        QTest.qWait(20)
        if errors:
            raise errors[0]
        if not w.loader and not w.current:
            return
    raise TimeoutError


with (
    patch("downloader.main.Client", Offline),
    patch("downloader.main.warn", lambda _, e: errors.append(Exception(e))),
):
    w = main.Window()
    w.opts["folder"] = tmp.name
    w.db.options(w.opts)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.show()
    w.url.setText(
        "https://ranobelib.me/ru/book/183707--dao-of-the-bizarre-immortal?bid=27598"
    )
    w.findbtn.click()
    wait()
    assert w.branch.currentData() == bid
    w.mode.setCurrentIndex(1)
    w.first.setText("7")
    w.last.setText("14")
    assert len(w.selection()) == 8
    w.grab().save(str(root / "selected.png"))
    w.resize(860, 640)
    w.more.click()
    QTest.qWait(90)
    w.grab().save(str(root / "small.png"))
    w.start.click()
    w.pause()
    w.pause()
    wait()
    print(w.page, w.db.jobs())
    assert w.page == 2
    w.grab().save(str(root / "library.png"))
    g = Gallery(w, w.db.get(w.selected()["id"]))
    assert len(g.items) == (3 if fixtures else 2)
    w.go(0)
    w.mode.setCurrentIndex(2)
    w.custom.setText("7,9-12")
    w.excl.setText("10")
    assert len(w.selection()) == 4
    w.start.click()
    wait()
    assert len(list(Path(tmp.name).glob("*.epub"))) == 2
    w.go(0)
    if not fixtures:
        w.mode.setCurrentIndex(0)
        w.volume.setCurrentIndex(w.volume.findData("multi"))
        w.volumes.setText("2–3")
        assert len(w.selection()) == 2
    w.volume.setCurrentIndex(0)
    w.mode.setCurrentIndex(1)
    w.first.setText("7")
    w.last.setText("9")
    w.start.click()
    w.pause()
    w.go(0)
    w.start.click()
    assert len(w.pending) == 1
    w.stop()
    wait()
    assert any(j["state"] == "Остановлено" for j in w.db.jobs())
    w.go(1)
    w.resume.click()
    wait()
    assert all(j["path"] for j in w.db.jobs())
    d = Options(w, w.opts)
    from PyQt6.QtWidgets import QTabWidget

    assert not hasattr(w, "login")
    d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    tabs = d.findChild(QTabWidget)
    tabs.setCurrentIndex(3)
    d.show()
    QTest.qWait(70)
    d.grab().save(str(root / "access210.png"))
    with patch(
        "downloader.dialogs.QInputDialog.getText",
        return_value=("private-test-token", True),
    ):
        d.token_button.click()
    assert d.session_token == "private-test-token" and not w.token
    d.checks["images"].setChecked(False)
    d.accept()
    with (
        patch("downloader.main.Options", return_value=d),
        patch.object(d, "exec", return_value=True),
    ):
        w.settings()
    assert w.token == "private-test-token"
    assert "private-test-token" not in str(w.db.options())
    assert "private-test-token" not in str(w.db.jobs())
    assert "private-test-token" not in str(w.db.get(w.db.jobs()[0]["id"]))
    d.reject()
    w.close()
    assert not Store().options()["images"]
    assert not errors, errors
print("UI OK")
