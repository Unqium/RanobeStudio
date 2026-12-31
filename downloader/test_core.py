from unittest import TestCase
from unittest.mock import patch, MagicMock
from tempfile import TemporaryDirectory
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile, io, time
from PIL import Image
from downloader.network import Client, Control, group, parse, select, Gate, Fatal
from downloader.content import render
from downloader.engine import Store, DEFAULT, run


def row(n, v="1", b="8"):
    return dict(n=str(n), v=v, b=b, id=int(float(n) * 100) + int(v) * 100000)


M = dict(
    id=183707,
    slug="183707--test",
    team="Тест",
    author="Автор",
    title="Тест & книга",
    cover="test",
)


class Fake:
    def __init__(self):
        self.control = Control()
        self.calls = []
        self.fail = ""
        self.imagefail = False

    def chapter(self, m, r):
        self.calls.append(r["n"])
        if self.fail == r["n"]:
            raise ValueError("Недоступна")
        if r["n"] == "1":
            time.sleep(0.012)
        return dict(
            name="Из перевода " + r["n"],
            content={
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": "И & Я <3",
                                "marks": [{"type": "bold"}],
                            }
                        ],
                    },
                    {
                        "type": "image",
                        "attrs": {"description": "Бай", "images": [{"image": "1"}]},
                    },
                    {"type": "horizontalRule"},
                    {
                        "type": "image",
                        "attrs": {"description": "Пёс", "images": [{"image": "2"}]},
                    },
                ],
            },
            attachments=[dict(name="2", url="img2"), dict(name="1", url="img1")],
        )

    def request(self, url, image=False):
        if self.imagefail and url == "img2":
            raise ValueError("Пропуск")
        buf = io.BytesIO()
        Image.new("RGB", (16, 16), "blue" if url == "img1" else "red").save(
            buf, format="PNG"
        )
        return buf.getvalue()


class Test(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.store = Store(self.path)
        self.addCleanup(self.store.local.handle.conn.close)
        self.api = Fake()
        self.opts = DEFAULT | dict(folder=str(self.path / "out"))
        self.rows = [row(1), row(2), row(3)]

    def go(self, uid=None, **kwargs):
        self.uid = uid or self.store.new(M, self.rows, self.opts, **kwargs)
        run(self.store, self.uid, self.api, lambda *a: None)
        return next(j for j in self.store.jobs() if j["id"] == self.uid)

    def test_url(self):
        self.assertEqual(
            parse("https://ranobelib.me/ru/book/183707--test?bid=8"),
            ("183707--test", "8"),
        )
        self.assertRaises(ValueError, parse, "https://other.invalid/1--text")

    def test_select(self):
        rows = self.rows + [row(3.5), row(1, "2")]
        self.assertEqual(
            select(rows, "1", 2, custom="1-3,3.5", exclude="2"),
            [rows[0], rows[2], rows[3]],
        )
        self.assertEqual(select(rows, "1", 1, "2", ""), rows[1:4])
        self.assertEqual(select(rows, mode=3, last=1), [rows[4]])
        self.assertRaises(ValueError, select, rows, "", 1, "10", "2")
        self.assertRaises(ValueError, select, rows + rows)

    def test_branch(self):
        data = [
            dict(
                number="1",
                volume="1",
                name="Другой",
                branches=[
                    dict(id=11, branch_id=1, moderation=dict(id=0)),
                    dict(id=12, branch_id=8),
                ],
            )
        ]
        self.assertEqual(group(data)["8"]["rows"][0]["id"], 12)
        self.assertNotIn("1", group(data))

    def test_mismatch(self):
        api = Client()
        r = row(1)
        with patch.object(
            api,
            "request",
            return_value=dict(
                id=r["id"],
                manga_id=M["id"],
                volume=1,
                number=1,
                branch_id=7,
                content="test",
            ),
        ):
            self.assertRaises(ValueError, api.chapter, M, r)

    def test_markup(self):
        body, media = render(self.api.chapter(M, row(1)))
        self.assertIn("<strong>И &amp; Я &lt;3</strong>", body)
        self.assertEqual(list(media.values()), ["img1", "img2"])
        self.assertIn("<hr/>", body)
        self.assertLess(body.index("Бай"), body.index("Пёс"))

    def test_legacy(self):
        body, _ = render(dict(content="<p>Тест <em>раз</em></p><script>no</script>"))
        self.assertNotIn("script", body)
        self.assertIn("<em>раз</em>", body)

    def test_epub(self):
        j = self.go()
        self.assertEqual(j["state"], "Готово", j)
        with zipfile.ZipFile(j["path"]) as z:
            self.assertEqual(z.infolist()[0].filename, "mimetype")
            self.assertEqual(z.infolist()[0].compress_type, 0)
            self.assertEqual(
                len([s for s in z.namelist() if s.startswith("assets/")]), 3
            )
            self.assertIn("Глава 1 — Из перевода 1", z.read("c1.xhtml").decode())
            self.assertEqual(z.testzip(), None)
            self.assertEqual(
                [
                    x.get("idref")
                    for x in ET.fromstring(z.read("package.opf")).findall(
                        ".//{*}itemref"
                    )
                ],
                ["front", "c1", "c2", "c3"],
            )
        self.assertEqual(len(list(Path(j["path"]).parent.iterdir())), 1)

    def test_cache(self):
        before = self.go()
        self.api.calls.clear()
        after = self.go()
        self.assertNotEqual(before["path"], after["path"])
        self.assertFalse(self.api.calls)
        self.rows.append(row(4))
        self.go()
        self.assertEqual(self.api.calls, ["4"])
        self.go(refresh=True)
        self.assertEqual(len(self.api.calls), 5)

    def test_failure(self):
        self.api.fail = "2"
        j = self.go()
        self.assertEqual(j["state"], "Проверить")
        self.assertFalse(j["path"])
        self.api.calls.clear()
        self.api.fail = ""
        self.assertEqual(self.go(self.uid)["state"], "Готово")
        self.assertEqual(self.api.calls, ["2"])

    def test_image_issue(self):
        self.api.imagefail = True
        self.assertEqual(self.go()["state"], "Проверить")
        j = self.go(partial=True)
        self.assertEqual(j["state"], "Неполная")
        self.assertIn("неполная", j["path"])

    def test_without_art(self):
        self.opts.update(images=False, cover=False)
        with zipfile.ZipFile(self.go()["path"]) as z:
            self.assertFalse(any(f.startswith("assets/") for f in z.namelist()))

    def test_additional(self):
        for fmt in ["TXT", "HTML", "FB2"]:
            self.opts["format"] = fmt
            j = self.go()
            self.assertEqual(j["state"], "Готово", j)
            if fmt == "FB2":
                ET.parse(j["path"])
            if fmt == "HTML":
                self.assertIn(
                    "data:image/png;base64,", Path(j["path"]).read_text("utf8")
                )

    def test_stop(self):
        self.api.control.stop.set()
        self.assertEqual(self.go()["state"], "Остановлено")
        self.api = Fake()
        self.assertEqual(self.go(self.uid)["state"], "Готово")

    def test_rate(self):
        gate = Gate()
        gate.response(MagicMock(status_code=429, headers={"Retry-After": "25"}))
        self.assertGreater(gate.until, time.monotonic() + 24)
        self.assertLess(gate.limit, 96)

    def test_token(self):
        api = Client("secret")
        with patch("downloader.network.session") as s:
            s.return_value.get.return_value.__enter__.return_value.status_code = 403
            self.assertRaises(ValueError, api.request, "/uploads/img", image=True)
            self.assertNotIn(
                "Authorization", s.return_value.get.call_args.kwargs["headers"]
            )
            self.assertRaises(
                ValueError, api.request, "https://other.invalid/uploads/img", image=True
            )

    def test_prefs(self):
        self.opts["quality"] = 2
        self.store.options(self.opts)
        self.assertEqual(self.store.options(), self.opts)

    def test_no_cache(self):
        self.opts["keep"] = False
        self.go()
        self.assertFalse(self.store.cached(M, "8"))

    def test_constraint(self):
        self.rows.append(row(1, "2"))
        self.opts["style"] = 2
        self.assertEqual(self.go()["state"], "Ошибка")

    def test_disconnect(self):
        with patch.object(self.api, "chapter", side_effect=Fatal("Ошибка сети")):
            self.assertEqual(self.go()["state"], "Ошибка")

    def test_gate_model(self):
        class Clock:
            resume_at = 0
            t = 0

            def wait(self, s=0):
                self.t += s

        from types import SimpleNamespace

        for fast, slow in [(False, False), (True, False), (True, True)]:
            c = Clock()
            g = Gate()
            starts = []
            with patch("downloader.network.time.monotonic", lambda c=c: c.t):
                for i in range(3000):
                    g.acquire(c, slow, fast)
                    starts.append(c.t)
                    if i >= 96:
                        self.assertGreaterEqual(c.t - starts[-97], 60.19)
                    if i >= 12:
                        self.assertGreaterEqual(c.t - starts[-13], 1.009)
                    if i > 0 and slow:
                        self.assertGreaterEqual(c.t - starts[-2], 1.249)
                    if i % 94 == 93 and not slow:
                        g.response(
                            SimpleNamespace(
                                status_code=200,
                                headers={
                                    "X-RateLimit-Limit": "100",
                                    "X-RateLimit-Remaining": "6",
                                },
                            )
                        )
            if not fast:
                self.assertLess(c.t, 1990)

    def test_large_cached_update(self):
        self.rows = [row(n) for n in range(1, 111)]
        self.go()
        self.assertFalse(self.api.fast)
        self.rows.append(row(112))
        self.api.calls.clear()
        self.go()
        self.assertTrue(self.api.fast)
        self.assertEqual(self.api.calls, ["112"])

    def test_render_once(self):
        from downloader.content import convert

        with (
            patch("downloader.engine.render", wraps=render) as renderer,
            patch("downloader.engine.convert", wraps=convert) as converter,
        ):
            j = self.go()
            self.assertEqual(j["state"], "Готово")
            self.assertEqual(renderer.call_count, len(self.rows))
            self.assertEqual(converter.call_count, 3)

    def test_spill(self):
        from tempfile import SpooledTemporaryFile

        with patch(
            "downloader.engine.SpooledTemporaryFile",
            side_effect=lambda **kw: SpooledTemporaryFile(max_size=1),
        ):
            j = self.go()
            self.assertEqual(j["state"], "Готово")
            with zipfile.ZipFile(j["path"]) as z:
                self.assertEqual(z.testzip(), None)
                for n in range(1, 4):
                    self.assertIn(
                        "Из перевода " + str(n), z.read(f"c{n}.xhtml").decode()
                    )

    def test_429_cancellation(self):
        gate = Gate()
        control = Control()
        gate.response(MagicMock(status_code=429, headers={"Retry-After": "60"}))
        control.stop.set()
        from downloader.network import Cancel

        self.assertRaises(Cancel, gate.acquire, control, False)

    def test_book_with_extra_catalog_entries(self):
        data = [dict(id=n, volume=1, number=n) for n in range(1, 3001)]
        data.extend([dict(id=n + 3000, volume=1, number=n) for n in (130, 145)])
        rows = group(data)["0"]["rows"]
        self.assertEqual([r["n"] for r in select(rows)], list(map(str, range(1, 3001))))
        self.assertEqual([r["n"] for r in rows if "candidates" in r], ["130", "145"])
        self.assertEqual(select(rows, mode=1, start="1", end="1500"), rows[:1500])
        self.assertEqual(select(rows, mode=2, custom="1-1500,130,145"), rows[:1500])
        self.assertEqual(select(rows, mode=3, last=2), rows[-2:])

    def test_scope_and_order_of_candidates(self):
        from downloader.engine import key

        data = [
            dict(
                volume=1,
                number=130,
                branches=[
                    dict(id=14, branch_id=8),
                    dict(id=14, branch_id=8),
                    dict(id=15, branch_id=8),
                    dict(id=15, branch_id=8),
                    dict(id=16, branch_id=9),
                    dict(id=18, branch_id=8, moderation=dict(id=0)),
                ],
            ),
            dict(volume=2, number=130, branches=[dict(id=17, branch_id=8)]),
        ]
        groups = group(data)
        a, b = select(groups["8"]["rows"])
        self.assertEqual(a["candidates"], [14, 15])
        self.assertEqual(b, dict(v="2", n="130", b="8", id=17))
        self.assertEqual(groups["9"]["rows"], [dict(v="1", n="130", b="9", id=16)])
        data[0]["branches"].reverse()
        reverse = group(data)["8"]["rows"][0]
        self.assertEqual(key(M, a), key(M, reverse))
        self.assertNotEqual(key(M, a), key(M, b))
        self.assertNotEqual(key(M, a), key(M, a | dict(candidates=[14, 20])))
        self.assertRaises(ValueError, select, [a, b | dict(id=15)])

    def test_reader_id_and_address(self):
        api = Client()
        r = group([dict(id=i, volume=1, number=145) for i in [51, 52]])["0"]["rows"][0]
        d = dict(
            id=52, manga_id=M["id"], branch_id=None, volume=1, number=145, content="x"
        )
        with patch.object(api, "request", return_value=d) as req:
            self.assertEqual(api.chapter(M, r)["source_id"], 52)
            req.assert_called_once_with(
                "manga/" + M["slug"] + "/chapter", dict(volume="1", number="145")
            )
            for diff in (
                dict(id=53),
                dict(branch_id=1),
                dict(number=144),
                dict(volume=2),
                dict(manga_id=99),
            ):
                with self.subTest(diff=diff):
                    req.return_value = d | diff
                    self.assertRaises(ValueError, api.chapter, M, r)

    def test_duplicate_slot_download_and_rebuild(self):
        data = [
            dict(id=i, volume=1, number=n)
            for i, n in [(20, 129), (21, 130), (22, 130), (23, 131)]
        ]
        self.rows = select(group(data)["0"]["rows"])
        self.opts["cover"] = False
        self.api = Client()

        def response(path, params):
            n = int(params["number"])
            return dict(
                id={129: 20, 130: 22, 131: 23}[n],
                volume=1,
                number=n,
                manga_id=M["id"],
                name=f"Название {n}",
                content=f"<p>Текст {n}</p>",
            )

        with patch.object(self.api, "request", side_effect=response) as req:
            first = self.go()
            self.assertEqual(first["state"], "Готово", first)
            self.rows = select(group(data[::-1])["0"]["rows"])
            second = self.go()
            self.assertEqual(second["state"], "Готово", second)
            self.assertEqual(req.call_count, 3)
            for j in [first, second]:
                with zipfile.ZipFile(j["path"]) as z:
                    self.assertEqual(
                        [
                            x.get("href")
                            for x in ET.fromstring(z.read("nav.xhtml")).findall(
                                ".//{*}a"
                            )
                        ],
                        ["c1.xhtml", "c2.xhtml", "c3.xhtml"],
                    )
                    for i in range(1, 4):
                        self.assertIn(
                            f"Текст {i + 128}", z.read(f"c{i}.xhtml").decode()
                        )

    def test_reject_ambiguous_saved_job(self):
        self.rows.append(row(2) | dict(id=999))
        self.assertEqual(self.go()["state"], "Ошибка")
        self.assertFalse(self.api.calls)

    def test_text_warnings_preserve_chapters(self):
        def chapter(m, r):
            words = "Общий длинный абзац с текстом. " * 30
            n = r["n"]
            suffix = {"1": "Первая версия", "2": "Вторая версия", "3": "Первая версия"}[
                n
            ]
            return dict(name=n, content=f"<p>{words}</p><p>{suffix}</p>")

        with patch.object(self.api, "chapter", side_effect=chapter):
            j = self.go()
        self.assertEqual(j["state"], "Готово")
        self.assertEqual(j["done"], 3)
        self.assertIn("главы 1 и 2 — тексты почти совпадают", j["note"])
        self.assertIn("главы 1 и 3 — тексты совпадают", j["note"])
        with zipfile.ZipFile(j["path"]) as z:
            self.assertIn("Вторая версия", z.read("c2.xhtml").decode())
            self.assertIn("Первая версия", z.read("c3.xhtml").decode())
        self.assertEqual(self.go()["note"], j["note"])

    def test_shared_short_paragraphs_and_art_are_not_repeats(self):
        from downloader.content import TextCheck

        check = TextCheck()
        for i in range(1, 5):
            check.add(
                row(i), "<p>Продолжение следует</p>" * 2 + "<p>" + str(i) * 750 + "</p>"
            )
        for i in (5, 6):
            check.add(row(i), '<figure><img src="pic"/></figure>')
        self.assertEqual(check.notes, [])
