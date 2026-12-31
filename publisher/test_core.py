"""Publisher tests use temporary storage and local fake HTTP responses only."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
from zipfile import ZipFile

import requests

from .chapters import Chapter, document, number, read
from .core import (
    Project,
    Rejected,
    Store,
    Uncertain,
    legacy,
    normalize_token,
    payload,
    publish,
    send,
    validate,
)


def noop(*args):
    pass


class Tests(unittest.TestCase):
    def test_pasted_token(self):
        self.assertEqual(normalize_token("  Bearer demo-123  "), "demo-123")
        self.assertEqual(normalize_token("demo-123"), "demo-123")
        for bad in ("", "Bearer ", "a b", "a\nb", "кириллица"):
            with self.assertRaises(ValueError):
                normalize_token(bad)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "q.db")
        self.p = Project(
            "Тест",
            "https://ranobelib.me/ru/book/15--title",
            "https://ranobelib.me/ru/team/27--name",
            interval=0,
        )
        self.ch = Chapter("12.5", "Ветер", "***\n\nПора.")
        self.batch = [self.ch, Chapter("13", "Небо", "Путь")]
        self.pid = self.store.create(self.p, self.batch)
        self.stop = Event()

    def run_queue(self, fn):
        return publish(
            self.store,
            self.pid,
            self.p,
            self.batch,
            self.stop,
            noop,
            noop,
            "test-only",
            fn,
        )

    def test_project(self):
        self.assertEqual(
            self.p.destination(), {"teams": [27], "manga_id": 15, "volume": "1"}
        )
        self.p.book += "?bid=842"
        self.assertEqual(self.p.destination()["branch_id"], 842)
        self.p.branch = "https://ranobelib.me/branch/35"
        self.assertEqual(self.p.destination()["branch_id"], 35)
        self.p.branch = "ошибка"
        with self.assertRaises(ValueError):
            self.p.destination()

    def test_volume_zero_and_direct_ids(self):
        d = Project("P", "123", "456", "789", "0").destination()
        self.assertEqual((d["branch_id"], d["volume"]), (789, "0"))

    def test_number(self):
        self.assertEqual(number("0012,500"), "12.5")
        for value in ("12a", "-5", "1.2.3", ""):
            with self.assertRaises(ValueError):
                number(value)

    def test_api_format(self):
        d = payload(self.p.destination(), self.ch)
        self.assertNotIn("branch_id", d)
        self.assertEqual(
            d["content"]["content"][0],
            {"type": "paragraph", "content": [{"type": "text", "text": "***"}]},
        )
        self.assertIsNone(d["publish_at"])
        self.assertEqual(d["attachments"], [])
        self.assertEqual(d["number"], "12.5")

    def test_doc(self):
        d = document(
            "# Тест\n\n###### Отступ\n\n---\n\n> Реплика\n\n- пункт\n- ещё\n\n1. шаг\n2. шаг\n\n**текст** *ещё* ~~нет~~"
        )["content"]
        self.assertEqual(
            [x["type"] for x in d],
            [
                "heading",
                "heading",
                "horizontalRule",
                "blockquote",
                "bulletList",
                "orderedList",
                "paragraph",
            ],
        )
        self.assertEqual([x["attrs"]["level"] for x in d[:2]], [2, 4])
        self.assertEqual(
            [x["marks"][0]["type"] for x in d[-1]["content"] if "marks" in x],
            ["bold", "italic", "strike"],
        )

    def test_epub(self):
        for v in (2, 3):
            path = self.root / "книга.epub"
            nav = (
                '<item id="nav" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                if v == 2
                else '<item id="nav" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            )
            with ZipFile(path, "w") as z:
                z.writestr(
                    "META-INF/container.xml",
                    '<container><rootfile full-path="Book/p.opf"/></container>',
                )
                z.writestr(
                    "Book/p.opf",
                    f'<package><manifest>{nav}<item id="ch" href="text/1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="ch"/></spine></package>',
                )
                z.writestr(
                    "Book/toc.ncx",
                    '<ncx><navPoint><navLabel><text>Глава 12.5. Ветер</text></navLabel><content src="text/1.xhtml"/></navPoint></ncx>',
                )
                z.writestr(
                    "Book/toc.xhtml",
                    '<html><body><nav><a href="text/1.xhtml">Глава 12.5. Ветер</a></nav></body></html>',
                )
                z.writestr(
                    "Book/text/1.xhtml",
                    '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Ветер</h1><p>***</p><p><b>День</b></p><hr/><p><img src="pic.jpg"/></p></body></html>',
                )
            c = read(path, 1)[0]
            self.assertEqual(
                (c.num, c.title, c.body, c.images),
                ("12.5", "Ветер", "***\n\n**День**\n\n---", 1),
            )

    def test_docx(self):
        path = self.root / "Глава 42. День.docx"
        with ZipFile(path, "w") as z:
            z.writestr(
                "word/document.xml",
                '<doc xmlns:w="urn:test"><w:p><w:r><w:t>При</w:t><w:t>вет</w:t></w:r></w:p><w:p><w:t>Мир</w:t></w:p></doc>',
            )
        c = read(path, 1)[0]
        self.assertEqual((c.num, c.title, c.body), ("42", "День", "Привет\n\nМир"))

    def test_text(self):
        for enc in ("utf-16", "utf-8-sig", "cp1251"):
            path = self.root / "29 - Путь.md"
            path.write_bytes("Путь".encode(enc))
            c = read(path, 1)[0]
            self.assertEqual((c.num, c.title, c.body), ("29", "Путь", "Путь"))

    def test_no_prompt(self):
        with self.assertRaises(ValueError):
            document("ПРОМПТ ПЕРЕВОДЧИКА\nКИТАЙСКИЙ ОРИГИНАЛ")

    def test_legacy(self):
        src = self.root / "queue.json"
        src.write_text(
            json.dumps(
                [
                    {"Number": str(i), "Name": "Ветер", "Text": "Глава", "Status": s}
                    for i, s in enumerate(("done", "pending", "uploading", "failed"))
                ]
            ),
            "utf-8-sig",
        )
        before = src.read_bytes()
        p, items = legacy(self.root)
        pid = self.store.create(p, items, True)
        rows = self.store.load(pid)
        self.assertEqual(
            [r.status for r in rows], ["done", "pending", "unknown", "failed"]
        )
        self.assertEqual([r.selected for r in rows], [False, True, False, False])
        self.assertEqual(before, src.read_bytes())
        self.assertTrue(self.store.projects()[pid][1])

    def test_dry(self):
        with patch("requests.post", side_effect=AssertionError):
            self.assertTrue(
                validate(self.store, self.pid, self.p, self.batch, self.stop, noop)
            )
        self.assertEqual(self.store.load(self.pid), self.batch)

    def test_saved_checks(self):
        self.ch.selected = False
        self.store.mark(self.pid, [self.ch])
        self.assertEqual(self.store.load(self.pid), self.batch)

    def test_success(self):
        self.assertEqual(self.run_queue(lambda d, t: "15"), 2)
        self.assertEqual(
            [(r.status, r.remote, r.selected) for r in self.store.load(self.pid)],
            [("done", "15", False)] * 2,
        )
        self.assertNotIn(b"test-only", self.store.path.read_bytes())
        with self.assertRaises(ValueError):
            self.run_queue(lambda d, t: "17")

    def test_duplicate_another_project(self):
        self.store.create(self.p, [replace(self.ch, uid="p2", status="done")])
        with self.assertRaises(ValueError):
            self.run_queue(lambda d, t: "17")

    def test_rollback_on_ambiguous(self):
        def fake(d, t):
            raise Uncertain("нет ответа")

        with self.assertRaises(ValueError):
            self.run_queue(fake)
        self.assertEqual(
            [c.status for c in self.store.load(self.pid)], ["unknown", "pending"]
        )

    def test_crash_recovery(self):
        self.store.save(self.pid, [replace(self.ch, status="sending")])
        c = Store(self.store.path).load(self.pid)[0]
        self.assertEqual((c.status, c.selected), ("unknown", False))

    def test_reject(self):
        def fake(d, t):
            raise Rejected("HTTP 422")

        with self.assertRaises(ValueError):
            self.run_queue(fake)
        self.assertEqual(
            [c.status for c in self.store.load(self.pid)], ["failed", "pending"]
        )

    def test_stop(self):
        def fake(d, t):
            self.stop.set()
            return "4"

        self.assertEqual(self.run_queue(fake), 1)
        self.assertEqual(
            [c.status for c in self.store.load(self.pid)], ["done", "pending"]
        )

    def test_stop_delay(self):
        self.p.delay = 500
        self.stop.set()
        self.assertEqual(self.run_queue(lambda d, t: "17"), 0)
        self.assertEqual(self.store.load(self.pid), self.batch)

    def test_mixed_units(self):
        self.p = replace(self.p, delay=12, delay_unit="sec", interval=2)
        self.store.configure(self.pid, self.p)
        self.p = self.store.projects()[self.pid][0]
        self.assertEqual(self.p.schedule_text(), "Старт через 12 с\nИнтервал 2 мин")
        with patch.object(self.stop, "wait", return_value=False) as wait:
            self.run_queue(lambda d, t: "5")
            self.assertEqual([x.args[0] for x in wait.call_args_list], [12, 120])

    def test_immediate_and_seconds(self):
        self.p = replace(self.p, interval=59, interval_unit="sec")
        with patch.object(self.stop, "wait", return_value=False) as wait:
            self.run_queue(lambda d, t: "5")
            wait.assert_called_once_with(59)

    def test_no_wait(self):
        self.assertEqual(self.p.schedule_text(), "Старт сразу\nБез интервала")
        with patch.object(self.stop, "wait", return_value=False) as wait:
            self.run_queue(lambda d, t: "5")
            wait.assert_not_called()

    def test_pre_181_minutes(self):
        db = self.store.connect()
        with db:
            db.execute(
                "UPDATE projects SET config=? WHERE id=?",
                (json.dumps({"delay": 2, "interval": 60}), self.pid),
            )
        db.close()
        project = self.store.projects()[self.pid][0]
        self.assertEqual([project.wait_time(i)[0] for i in (False, True)], [120, 3600])

    def test_delete_only_this_queue(self):
        other = Chapter("17", "Другая", "Текст")
        pid = self.store.create(Project(), [other])
        history = [
            replace(self.batch[1], status="done"),
            Chapter("14", "Третья", "Текст", status="unknown"),
        ]
        self.store.save(self.pid, history)
        self.store.delete(self.pid, [self.ch, *history, other])
        self.assertEqual(self.store.load(self.pid), history)
        self.assertEqual(self.store.load(pid), [other])
        self.store.delete_project(self.pid)
        self.assertNotIn(self.pid, self.store.projects())
        self.assertFalse(self.store.load(self.pid))
        self.assertEqual(self.store.load(pid), [other])

    def test_delete_last_project(self):
        for pid in self.store.projects():
            if pid != self.pid:
                self.store.delete_project(pid)
        new = self.store.delete_project(self.pid)
        self.assertNotEqual(new, self.pid)
        self.assertEqual(self.store.projects(), {new: (Project(), False)})
        self.assertFalse(self.store.load(new))
        with self.assertRaises(ValueError):
            self.store.delete_project(self.pid)

    def test_cannot_delete_sending(self):
        self.store.save(self.pid, [replace(self.ch, status="sending")])
        with self.assertRaises(ValueError):
            self.store.delete_project(self.pid)
        self.assertEqual(len(self.store.load(self.pid)), 2)

    def test_interval(self):
        self.p.interval = 30
        self.p.delay = 2
        with patch.object(self.stop, "wait", return_value=False) as wait:
            self.run_queue(lambda d, t: "5")
            self.assertEqual(
                [call.args[0] for call in wait.call_args_list], [120, 1800]
            )

    @patch("requests.post")
    def test_http(self, post):
        post.return_value = Mock(status_code=201, json=lambda: {"data": {"id": 55}})
        self.assertEqual(send({}, "Bearer TEST-ONLY"), "55")
        self.assertEqual(post.call_args.args[0], "https://api.cdnlibs.org/api/chapters")
        self.assertEqual(
            post.call_args.kwargs["headers"]["Authorization"], "Bearer TEST-ONLY"
        )
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("requests.post")
    def test_http_error(self, post):
        for code in (401, 403, 422, 429, 500, 302, 200):
            post.return_value = Mock(
                status_code=code,
                headers={"Retry-After": "60"},
                json=lambda: {"errors": {"reason": ["TEST-ONLY"]}},
            )
            with self.assertRaises(Rejected if 400 <= code < 500 else Uncertain) as err:
                send({}, "TEST-ONLY")
            self.assertNotIn("TEST-ONLY", str(err.exception))
        post.side_effect = requests.Timeout()
        with self.assertRaises(Uncertain):
            send({}, "TEST-ONLY")
