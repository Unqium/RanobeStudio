import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from novel_translator import engine as e
from novel_translator import terms


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "中文 & тест.epub"
        self.folder = self.root / "итог"
        self.make(
            [
                (
                    "Text/0001_a.xhtml",
                    "<h1>第1章 漢字</h1><p>第1章 漢字</p><p>青<b>天</b>！<br/>風雨</p><p>溫馨提示</p>",
                ),
                ("Text/0002_b.xhtml", "<h1>第2章</h1><div>李青。&amp; 水</div>"),
            ]
        )
        self.p = e.Project(
            e.inspect(self.src),
            "Тест & < >. 李青",
            "汉字 → Знаки\n青天 → Небо\n李青 → Ли Цин",
            1,
            2,
            self.folder,
        )

    def make(self, pairs):
        with ZipFile(self.src, "w") as z:
            for name, text in pairs:
                z.writestr(name, text)

    def test_epub(self):
        before = self.src.read_bytes()
        r = e.build(self.p)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(list(self.folder.iterdir()), [r.path])
        self.assertEqual(r.hits, 3)
        with ZipFile(r.path) as z:
            self.assertEqual(z.infolist()[0].filename, "mimetype")
            self.assertEqual(z.infolist()[0].compress_type, ZIP_STORED)
            self.assertEqual(z.read("mimetype"), b"application/epub+zip")
            self.assertIsNone(z.testzip())
            for f in z.namelist():
                if f.endswith((".xml", ".xhtml", ".opf", ".ncx")):
                    e.xml(z, f)
            nav = e.xml(z, "OEBPS/nav.xhtml")
            self.assertEqual(
                [x.get("href") for x in nav.findall(".//{*}a")],
                ["chapter_0001.xhtml", "chapter_0002.xhtml"],
            )
            self.assertEqual(
                [
                    i.get("idref")
                    for i in e.xml(z, "OEBPS/content.opf").find(".//{*}spine")
                ],
                ["ch1", "ch2"],
            )
        for n in (1, 2):
            self.assertEqual(e.preview(self.p, n).text, e.package_text(r.path, n))

    def test_local(self):
        a, b = [e.preview(self.p, k) for k in (1, 2)]
        self.assertEqual(a.body, "青天！\n\n風雨")
        self.assertEqual(a.title, "第1章 漢字")
        self.assertEqual(b.body, "李青。& 水")
        self.assertEqual([k["rus"] for k in a.matches], ["Знаки", "Небо"])
        self.assertEqual([k["rus"] for k in b.matches], ["Ли Цин"])
        self.assertNotIn("→ Ли Цин", a.text)
        self.assertIn(
            "溫馨提示", e.preview(replace(self.p, opts=e.Options(ads=False)), 1).body
        )

    def test_range_collision(self):
        p = replace(self.p, start=2)
        r = e.build(p)
        r.path.write_bytes(b"old")
        again = e.build(p)
        self.assertNotEqual(r.path, again.path)
        self.assertEqual(r.path.read_bytes(), b"old")
        with ZipFile(again.path) as z:
            self.assertNotIn("OEBPS/chapter_0001.xhtml", z.namelist())
            self.assertIn("OEBPS/chapter_0002.xhtml", z.namelist())

    def test_gap(self):
        with self.assertRaisesRegex(ValueError, "3"):
            e.build(replace(self.p, end=3))
        self.assertFalse(self.folder.exists())

    def test_repeat(self):
        self.make([("0001_a.xhtml", "<p>A</p>"), ("0001_b.xhtml", "<p>B</p>")])
        with self.assertRaisesRegex(ValueError, "Две главы"):
            e.inspect(self.src)

    def test_changed(self):
        self.src.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "изменился"):
            e.build(self.p)

    def test_cancel(self):
        log = []
        with self.assertRaises(e.Cancelled):
            e.build(self.p, lambda *v: log.append(v), lambda: bool(log))
        self.assertEqual(log, [(1, 2, 1)])
        self.assertFalse(list(self.folder.iterdir()))

    def test_empty(self):
        self.make([("0001.xhtml", "<h2>第1章</h2>")])
        with self.assertRaisesRegex(ValueError, "пуста"):
            e.build(replace(self.p, book=e.inspect(self.src), end=1))
        self.assertFalse(list(self.folder.iterdir()))

    def test_story(self):
        story = self.root / "сюжет.txt"
        story.write_text("Продолжение", encoding="utf-8")
        (self.root / "chapter_0001_ru.txt").write_text("А Б В", encoding="utf8")
        p = replace(
            self.p, opts=e.Options(story=str(story), previous=str(self.root), words=2)
        )
        d = e.preview(p, 2)
        self.assertIn("Б В", d.text)
        self.assertNotIn("А Б В", d.text)
        self.assertIn("Продолжение", d.text)

    def test_clean(self):
        r = e.build(
            replace(
                self.p, prompt="", glossary="", opts=e.Options(clean=True, txt=True)
            )
        )
        self.assertEqual(r.path.suffix, ".txt")
        text = r.path.read_text("utf-8-sig")
        self.assertIn("李青", text)
        self.assertNotIn("ГЛОССАРИЙ", text)

    def test_spine(self):
        self.make(
            [
                (
                    "EPUB/a.opf",
                    """<package><metadata><title>名</title></metadata><manifest>
                <item id="a" href="foo.xhtml" media-type="application/xhtml+xml"/>
                <item id="b" href="b%20x.xhtml" media-type="application/xhtml+xml"/>
                <item id="c" href="navigation.xhtml" properties="nav" media-type="application/xhtml+xml"/>
                </manifest><spine><itemref idref="c"/><itemref idref="b"/><itemref idref="a"/></spine></package>""",
                ),
                ("EPUB/foo.xhtml", "<p>X</p>"),
                ("EPUB/b x.xhtml", "<p>Y</p>"),
            ]
        )
        b = e.inspect(self.src)
        self.assertTrue(b.by_order)
        self.assertEqual(b.files, {1: "EPUB/b x.xhtml", 2: "EPUB/foo.xhtml"})

    def test_downloader(self):
        self.make(
            [
                ("front.xhtml", "<h1>Обложка</h1>"),
                ("c1.xhtml", "<h1>Глава 100. Тест</h1><p>青天</p>"),
            ]
        )
        b = e.inspect(self.src)
        self.assertEqual(list(b.files), [100])
        self.assertEqual(e.preview(replace(self.p, book=b), 100).title, "第100章 Тест")

    def test_equivalent_spellings(self):
        same = terms.GlossaryIndex(
            terms.parse_glossary("鍾飛龍 → Чжун Фэйлун\n钟飞龙 → Чжун Фэйлун")
        )
        found, detail = same.select("鍾飞龙，钟飞龙")
        self.assertEqual(len(found), 1)
        self.assertEqual(list(detail["hits"].values()), [2])
        self.assertEqual(detail["ambiguous_forms_skipped"], [])

    def test_different_translations(self):
        conflict = terms.GlossaryIndex(
            terms.parse_glossary("鍾飛龍 → Вариант А\n钟飞龙 → Вариант Б")
        )
        found, detail = conflict.select("鍾飞龙")
        self.assertFalse(found)
        self.assertEqual(len(detail["ambiguous_forms_skipped"]), 2)
        self.assertEqual(conflict.select("鍾飛龍")[0][0]["rus"], "Вариант А")

    def test_validation(self):
        d = terms.extract_package_glossary(e.preview(self.p, 2).text)
        self.assertEqual(terms.validate_translation(d, "Ли Цин.")[0].status, "found")
        self.assertEqual(terms.validate_translation(d, "Он")[0].status, "review")

    def test_glossary_formats(self):
        for s in [
            '{"progress":{"glossary":[{"zh":"青天","ru":"Небо"}]}}',
            '{"青天":"Небо"}',
            "青天\tНебо",
            '[{"original":"青天","rus":"Небо"}]',
        ]:
            self.assertEqual(terms.parse_glossary(s)[0]["rus"], "Небо")
        for s in ["{", "a", "李青 → Ли Цин\n李青 → Другое"]:
            with self.assertRaises(ValueError):
                terms.GlossaryIndex(terms.parse_glossary(s))


if __name__ == "__main__":
    unittest.main()
