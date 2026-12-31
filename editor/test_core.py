from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from editor.book import Chapter
from editor.engine import Engine, equal
from editor.service import (
    Client,
    Denied,
    Project,
    TransportError,
    match,
    resolve,
    snapshot,
)
from editor.storage import (
    BLOCK,
    DONE,
    DRY,
    ERROR,
    HOLD,
    PENDING,
    PLAN,
    REVIEW,
    SAME,
    UNDO,
    UNKNOWN,
    WRITE,
    Store,
)
from editor.sync import Options, compare_text, lines, names, paragraph, prepare


def pic(color):
    data = BytesIO()
    Image.new("RGB", (140, 200), color).save(data, "JPEG")
    return data.getvalue()


FILES = {"a.jpg": pic("red"), "b.jpg": pic("blue"), "c.jpg": pic("green")}
PS = [
    f"Абзац {i} о поездке в {chr(1072 + i) * 6} и встрече с героем " + str(i * 100)
    for i in range(20)
]
ART = [
    dict(pos=2, src="a.jpg", caption="Бай Линмяо"),
    dict(pos=14, src="b.jpg", caption="Пёс"),
]


def image(k):
    return dict(type="image", attrs={"images": [{"image": k}]})


P = Project("100--test", 32, 5, "1")
ROW = dict(number=10, id=42, branch_id=32, manga_id=100, volume="1", site="Тест")


class LocalBook(dict):
    digest = "hash"
    path = "test.epub"

    def bytes(self, k):
        return FILES[k]

    def verify(self):
        pass


class Fake:
    token = "unit-test-token"

    def __init__(self):
        self.items = dict(a=FILES["a.jpg"], b=FILES["b.jpg"], c=FILES["c.jpg"])
        self.uploaded = []
        self.writes = []
        self.replacements = []
        self.rows = {10: ROW}
        self.refusal = None
        self.fail = False
        self.timeout = False
        content = list(map(paragraph, PS))
        content.insert(14, image("b"))
        self.data = dict(
            name="Старое",
            content=dict(type="doc", content=content),
            attachments=[dict(name="b", extension="jpg")],
            teams=[5],
            volume="1",
            number="10",
            branch_id=32,
            manga_id=100,
            pages=[],
            expired_type=0,
            bundle_id=None,
            publish_at=None,
        )

    def chapters(self, p):
        return self.rows

    def branches(self, p):
        return [dict(id=32, teams=[dict(id=5)])]

    def read(self, p, row):
        return deepcopy(self.data), deepcopy(self.data["attachments"])

    def image(self, a):
        return self.items[a["name"]]

    def upload(self, filename, raw):
        self.uploaded.append(raw)
        name = "new" + str(len(self.uploaded))
        self.items[name] = raw
        return dict(name=name, extension="jpg")

    def write(self, row, d):
        self.writes.append(deepcopy(d))
        if self.refusal is not None:
            raise Denied({"meta": {"replacement_available": self.refusal}}, {})
        self.data = deepcopy(d)
        if self.timeout:
            raise TransportError("Нет ответа")

    def submit(self, row, d):
        self.replacements.append(d)
        if self.fail:
            raise TransportError("Таймаут")


class Case(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = Store(self.path)
        self.api = Fake()
        self.book = LocalBook({10: Chapter("Тест", PS, deepcopy(ART))})
        self.opts = Options()
        self.engine = Engine(self.store, self.api, lambda s: None, lambda *a: None)

    def queue(self, kind=WRITE, base="", run=True):
        self.key = self.store.create(
            P, self.opts, self.book.path, self.book.digest, [10], self.path, kind, base
        )
        if run:
            self.engine.run(self.key, self.book)
        return self.key

    def state(self):
        return self.store.rows(self.key)[10]["state"]

    def prepare(self):
        hashes = {
            a["name"]: self.store.media.put(self.api.image(a))
            for a in self.api.data["attachments"]
        }
        return prepare(
            self.book, 10, self.api.data, self.store.media, hashes, self.opts
        )["new"]

    def test_catalogue_title_belongs_to_its_chapter(self):
        branch = dict(id=42, branch_id=32, team_ids=[5])
        item = dict(
            volume="1",
            number="10",
            id=17,
            name="Перемены",
            branches=[dict(id=17, branch_id=8), branch],
        )
        self.assertIsNone(match(P, [item])[10]["site"])
        self.assertEqual(match(P, [dict(item, id=42)])[10]["site"], "Перемены")
        branch["name"] = "Подъём"
        self.assertEqual(match(P, [item])[10]["site"], "Подъём")
        branch["name"] = ""
        self.assertEqual(match(P, [item])[10]["site"], "")

    def title_only(self):
        self.opts.mode = "Без изменений"
        self.api.data = self.prepare()
        self.api.data["name"] = "Перемены"
        self.api.rows = {10: dict(ROW, site=None)}

    def test_title_only(self):
        self.title_only()
        original = deepcopy(self.api.data)
        base = self.queue(DRY)
        self.assertEqual(self.state(), PLAN)
        plan = self.store.load(base, 10)
        self.assertEqual(plan["changes"], ["Название"])
        self.assertEqual(plan["row"]["site"], "Перемены")
        self.queue(WRITE, base)
        self.assertEqual(self.state(), DONE)
        self.assertEqual(self.api.writes, [dict(original, name="Тест")])
        self.queue()
        self.assertEqual(self.state(), SAME)
        self.assertEqual(len(self.api.writes), 1)

    def test_title_moderation(self):
        self.title_only()
        self.api.refusal = True
        self.opts.moderate = True
        self.queue()
        self.assertEqual(self.state(), PENDING)
        self.assertEqual(self.api.replacements, [dict(self.api.data, name="Тест")])
        self.queue()
        self.assertEqual(self.state(), HOLD)
        self.assertEqual(len(self.api.replacements), 1)

    def test_title_not_saved_by_server(self):
        self.title_only()
        with patch.object(self.api, "write", return_value=None):
            self.queue()
        self.assertEqual(self.state(), UNKNOWN)

    def test_titles_disabled(self):
        self.title_only()
        self.opts.titles = False
        self.queue()
        self.assertEqual(self.state(), SAME)
        self.assertFalse(self.api.writes)

    def test_missing_first(self):
        self.queue()
        self.assertEqual(self.state(), DONE)
        self.assertEqual(self.api.uploaded, [FILES["a.jpg"]])
        self.assertEqual(names(self.api.data["content"]), ["new1", "b"])
        self.queue()
        self.assertEqual(self.state(), SAME)
        self.assertEqual(len(self.api.writes), 1)

    def test_swap(self):
        self.api.data["content"]["content"] = list(map(paragraph, PS))
        for pos, k in [(14, "a"), (2, "b")]:
            self.api.data["content"]["content"].insert(pos, image(k))
        self.api.data["attachments"].append(dict(name="a", extension="jpg"))
        self.assertEqual(names(self.prepare()["content"]), ["a", "b"])

    def test_no_epub_arts(self):
        self.book[10].art = []
        self.queue()
        self.assertEqual(self.api.data["attachments"], [])
        self.assertEqual(names(self.api.data["content"]), [])

    def test_no_art_mode(self):
        self.opts.mode = "Без изменений"
        d = self.prepare()
        self.assertEqual(names(d["content"]), ["b"])
        self.assertEqual(lines(d["content"]), PS)

    def test_supplement(self):
        self.opts.mode = "Дополнение"
        self.book[10].art = []
        self.assertEqual(names(self.prepare()["content"]), ["b"])

    def test_description(self):
        self.opts.captions = "Описание"
        d = self.prepare()
        self.assertEqual(lines(d["content"]), PS)
        self.assertEqual(
            d["content"]["content"][2]["attrs"]["description"], "Бай Линмяо"
        )

    def test_preview(self):
        key = self.queue(DRY)
        self.assertEqual(self.state(), PLAN)
        self.assertFalse(self.api.uploaded)
        self.queue(WRITE, key)
        self.assertEqual(self.state(), DONE)

    def test_changed(self):
        key = self.queue(DRY)
        self.api.data["name"] = "Changed"
        self.queue(WRITE, key)
        self.assertEqual(self.state(), ERROR)
        self.assertFalse(self.api.writes)

    def test_plan_integrity(self):
        key = self.queue(DRY)
        self.store.file(key, 10).write_text("{}")
        self.queue(WRITE, key)
        self.assertEqual(self.state(), ERROR)
        self.assertFalse(self.api.writes)

    def test_changed_hash(self):
        key = self.queue(DRY)
        self.book.digest = "different"
        self.queue(WRITE, key)
        self.assertEqual(self.state(), ERROR)
        self.assertFalse(self.api.writes)

    def test_recover(self):
        self.api.timeout = True
        with self.assertRaises(TransportError):
            self.queue()
        self.assertEqual(self.state(), UNKNOWN)
        self.engine.run(self.key, self.book)
        self.assertEqual(self.state(), DONE)
        self.assertEqual(len(self.api.writes), 1)

    def test_rollback(self):
        old = deepcopy(self.api.data)
        first = self.queue()
        self.queue(UNDO, first)
        self.assertEqual(self.state(), DONE)
        self.assertTrue(equal(self.api.data, old))

    def test_rollback_art(self):
        self.book[10].art = []
        key = self.queue()
        self.queue(UNDO, key)
        self.assertEqual(self.state(), DONE)
        self.assertEqual(self.api.uploaded, [FILES["b.jpg"]])
        self.assertEqual(names(self.api.data["content"]), ["new1"])

    def test_rollback_later_edit(self):
        key = self.queue()
        self.api.data["name"] = "Посторонняя правка"
        self.queue(UNDO, key)
        self.assertEqual(self.state(), ERROR)
        self.assertEqual(len(self.api.writes), 1)

    def test_moderation(self):
        self.opts.moderate = True
        self.api.refusal = True
        self.queue()
        self.assertEqual(self.state(), PENDING)
        self.assertEqual(len(self.api.uploaded), 1)
        self.assertEqual(self.api.replacements, self.api.writes)
        self.queue()
        self.assertEqual(self.state(), HOLD)
        self.assertEqual(len(self.api.replacements), 1)

    def test_post_failure(self):
        self.opts.moderate = True
        self.api.refusal = True
        self.api.fail = True
        with self.assertRaises(TransportError):
            self.queue()
        self.queue()
        self.assertEqual(self.state(), HOLD)
        self.assertEqual(len(self.api.replacements), 1)

    def test_denial(self):
        self.opts.moderate = True
        self.api.refusal = "true"
        self.queue()
        self.assertEqual(self.state(), BLOCK)
        self.assertFalse(self.api.replacements)

    def test_preview_no_moderation(self):
        self.opts.moderate = True
        self.api.refusal = True
        self.queue(DRY)
        self.assertFalse(self.api.writes)
        self.assertFalse(self.api.replacements)

    def test_no_duplicate(self):
        self.api.rows = {}
        self.assertRaises(ValueError, self.queue)

    def test_mapping(self):
        item = dict(
            volume="1", number="10", branches=[dict(id=42, branch_id=32, team_ids=[5])]
        )
        self.assertEqual(match(P, [item])[10]["id"], 42)
        self.assertFalse(match(P, [item, item]))
        self.assertFalse(match(P, [dict(item, volume="2")]))

    def test_identity(self):
        d = dict(self.api.data, id=42)
        self.assertRaises(ValueError, snapshot, P, ROW, dict(d, branch_id=4))
        self.assertRaises(ValueError, snapshot, P, ROW, dict(d, bundle_id=2))

    def test_project(self):
        self.assertEqual(
            Project.parse(
                "https://ranobelib.me/ru/book/100--test?bid=32&section=x",
                "https://ranobelib.me/ru/team/5--name",
                "1",
            ),
            P,
        )
        self.assertRaises(ValueError, resolve, P, [dict(id=77)])

    def test_formatting(self):
        node = self.api.data["content"]["content"][0]
        node["content"][0]["marks"] = [{"type": "italic"}]
        self.assertEqual(self.prepare()["content"]["content"][0], node)

    def test_shift(self):
        self.book[11] = Chapter("Соседняя", PS, [])
        self.book[10] = Chapter(
            "Тест", ["Везде другое содержание и название"] * 100, []
        )
        self.queue()
        self.assertEqual(self.state(), REVIEW)
        self.assertFalse(self.api.writes)

    def test_sequence(self):
        score, flags = compare_text(PS, PS[::-1])
        self.assertLess(score, 95)
        self.assertTrue(flags)

    def test_no_credentials(self):
        self.queue()
        for f in self.path.rglob("*"):
            if f.is_file():
                self.assertNotIn(self.api.token.encode(), f.read_bytes())

    def test_post_contract(self):
        with patch.object(
            Client, "request", return_value={"toast": {"type": "success"}}
        ) as req:
            Client("dummy").submit(ROW, self.api.data)
            self.assertEqual(req.call_args.args, ("POST", "/chapters/42/replacement"))
            self.assertEqual(
                set(req.call_args.kwargs["json"]), {"name", "content", "attachments"}
            )

    def test_protected(self):
        self.store.mark(P, 10, 42, PENDING)
        self.queue()
        self.assertEqual(self.state(), HOLD)
        self.assertFalse(self.api.uploaded)

    def test_interrupted_upload(self):
        from editor.service import Stopped

        self.api.data["content"]["content"].pop(14)
        self.api.data["attachments"] = []

        def progress(n, stage, msg):
            if stage == "Загрузка арта" and self.api.uploaded:
                raise Stopped()

        self.engine.emit = progress
        key = self.queue()
        self.assertEqual(len(self.api.uploaded), 1)
        self.assertFalse(self.api.writes)
        self.engine.emit = lambda *a: None
        self.engine.run(key, self.book)
        self.assertEqual(self.state(), DONE)
        self.assertCountEqual(self.api.uploaded, [FILES["a.jpg"], FILES["b.jpg"]])
        placed = [self.api.items[k] for k in names(self.api.data["content"])]
        self.assertEqual(placed, [FILES["a.jpg"], FILES["b.jpg"]])

    def test_break_and_bold(self):
        self.book[10].breaks = [3]
        self.book[10].rich = {
            0: [{"type": "text", "text": PS[0], "marks": [{"type": "bold"}]}]
        }
        self.queue()
        self.assertEqual(
            self.api.data["content"]["content"][0]["content"][0]["marks"][0]["type"],
            "bold",
        )
        self.assertEqual(
            sum(
                n["type"] == "horizontalRule"
                for n in self.api.data["content"]["content"]
            ),
            1,
        )
        self.queue()
        self.assertEqual(self.state(), SAME)

    def test_same_pixels_wrong_name(self):
        self.api.items["b"] = FILES["a.jpg"]
        self.queue()
        self.assertEqual(self.api.uploaded, [FILES["b.jpg"]])
        self.assertEqual(names(self.api.data["content"]), ["b", "new1"])

    def test_missing_registry_on_other_chapter(self):
        self.store.mark(P, 10, 555, PENDING)
        self.queue()
        self.assertEqual(self.state(), DONE)

    def test_retry_after(self):
        d = Denied({"meta": {"replacement_available": True}}, {"Retry-After": "120"})
        self.assertTrue(d.limited)

    def test_uncertain_put_no_blind_retry(self):
        prior = deepcopy(self.api.data)
        self.api.timeout = True
        with self.assertRaises(TransportError):
            self.queue()
        self.api.data = prior
        self.engine.run(self.key, self.book)
        self.assertEqual(self.state(), UNKNOWN)
        self.assertEqual(len(self.api.writes), 1)

    def test_legacy_import(self):
        import sqlite3
        from contextlib import closing

        path = self.path / (P.key + ".sqlite3")
        with closing(sqlite3.connect(path)) as c, c:
            c.execute("CREATE TABLE manual(n,cid,state,changed)")
            c.execute("INSERT INTO manual VALUES(10,42,1,'date')")
        self.assertEqual(self.store.holds(P)[0]["state"], PENDING)
        self.store.mark(P, 10, 42, None)
        self.assertFalse(self.store.holds(P))
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute("SELECT state FROM manual").fetchone()[0], 1)
