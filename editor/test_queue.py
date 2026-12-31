"""Only simulated HTTP responses and an isolated SQLite store."""

from copy import deepcopy
from email.utils import formatdate
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from editor.book import Chapter
from editor.engine import Engine
from editor.service import RateLimit, Client, Denied, Stopped, TransportError
from editor.storage import (
    BLOCK,
    DONE,
    HOLD,
    PENDING,
    QUEUED,
    SAME,
    UNKNOWN,
    WRITE,
    Store,
)
from editor.sync import Options, paragraph
from editor.test_core import Fake, LocalBook, PS, P, ROW


class Scenario(Fake):
    def __init__(self, nums):
        super().__init__()
        self.rows = {n: dict(ROW, number=n, id=1000 + n) for n in nums}
        self.docs = {
            n: dict(
                deepcopy(self.data),
                number=str(n),
                content=dict(type="doc", content=[paragraph(t) for t in PS]),
                attachments=[],
            )
            for n in nums
        }
        self.direct = set()
        self.requests = []
        self.refusals = []
        self.put_errors = []

    def read(self, p, row):
        return deepcopy(self.docs[row["number"]]), []

    def write(self, row, d):
        n = row["number"]
        self.requests.append(("PUT", n))
        if self.put_errors:
            raise self.put_errors.pop(0)
        if n in self.direct:
            self.docs[n] = deepcopy(d)
        else:
            raise Denied({"meta": {"replacement_available": True}}, {})

    def submit(self, row, d):
        self.requests.append(("POST", row["number"]))
        if self.refusals:
            raise self.refusals.pop(0)
        self.replacements.append(d)


class QueueTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Store(self.root)
        self.now = 1790000000
        self.ticks = []
        self.clock = Mock(side_effect=lambda: self.now)
        for t in ("time.time", "time.monotonic"):
            m = patch(t, self.clock)
            m.start()
            self.addCleanup(m.stop)
        self.setup_job([10])

    def setup_job(self, nums):
        self.api = Scenario(nums)
        self.book = LocalBook({n: Chapter("Название " + str(n), PS, []) for n in nums})
        self.key = self.db.create(
            P,
            Options(moderate=True),
            self.book.path,
            self.book.digest,
            nums,
            self.root,
            WRITE,
        )

    def wait(self, s):
        self.now += s

    def progress(self, n, state, text):
        self.ticks.append((self.now, n, state, text))

    def execute(self, emit=None):
        return Engine(self.db, self.api, self.wait, emit or self.progress).run(
            self.key, self.book
        )

    def state(self, n=10):
        return self.db.rows(self.key)[n]["state"]

    def test_limit_isolated_from_direct_writes(self):
        self.setup_job([10, 11, 12])
        self.api.direct = {11}
        self.api.refusals = [
            RateLimit("POST", {"Retry-After": "92", "X-RateLimit-Limit": "10"})
        ]
        start = self.now
        self.execute()
        self.assertEqual(
            self.api.requests,
            [
                ("PUT", 10),
                ("POST", 10),
                ("PUT", 11),
                ("PUT", 12),
                ("POST", 10),
                ("POST", 12),
            ],
        )
        self.assertEqual(
            [self.state(n) for n in [10, 11, 12]], [PENDING, DONE, PENDING]
        )
        self.assertLess(next(t for t, n, s, _ in self.ticks if s == DONE) - start, 10)
        submitted = [t for t, n, s, _ in self.ticks if s == "Модерация"]
        self.assertGreaterEqual(submitted[1] - submitted[0], 92)
        self.assertGreaterEqual(submitted[2] - submitted[1], 8)
        self.assertTrue(any("Retry-After 92" in d for t, n, s, d in self.ticks))
        self.assertTrue(self.db.rows(self.key)[10]["score"])

    def pause_after_429(self):
        def stop(n, state, text):
            if state == "Ожидание":
                raise Stopped()

        self.api.refusals = [RateLimit("POST", {})]
        self.assertEqual(self.execute(stop), "Остановлено")
        self.assertEqual(self.state(), QUEUED)
        self.db = Store(self.root)

    def test_restart_no_repeat_put_or_premature_post(self):
        self.pause_after_429()
        t = self.now
        self.execute()
        self.assertGreaterEqual(self.now - t, 60)
        self.assertEqual(self.state(), PENDING)
        self.assertEqual(self.api.requests, [("PUT", 10), ("POST", 10), ("POST", 10)])
        self.execute()
        self.assertEqual(len(self.api.replacements), 1)

    def test_restart_after_manual_submission(self):
        self.pause_after_429()
        self.db.mark(P, 10, 1010, PENDING, "Вручную")
        self.execute()
        self.assertEqual(self.state(), HOLD)
        self.assertFalse(self.api.replacements)
        self.assertEqual(self.db.held(P, 10, 1010)["state"], PENDING)

    def test_modified_source_blocks_retry(self):
        self.pause_after_429()
        self.api.docs[10]["name"] = "Новая правка"
        self.execute()
        self.assertEqual(self.state(), BLOCK)
        self.assertEqual(len(self.api.requests), 2)

    def test_already_applied(self):
        self.pause_after_429()
        self.api.docs[10] = self.db.load(self.key, 10)["sent"]
        self.execute()
        self.assertEqual(self.state(), SAME)
        self.assertFalse(self.db.holds(P))
        self.assertFalse(self.api.replacements)

    def test_ambiguous_submission_stays_protected(self):
        self.api.refusals = [TransportError("Нет ответа")]
        with self.assertRaises(TransportError):
            self.execute()
        self.assertEqual(self.state(), UNKNOWN)
        self.execute()
        self.assertEqual(len(self.api.requests), 2)
        self.assertEqual(self.db.held(P, 10, 1010)["state"], UNKNOWN)

    def test_no_infinite_retry_and_no_repeat_put(self):
        self.api.refusals = [RateLimit("POST", {}) for i in range(3)]
        self.assertEqual(self.execute(), "Ожидает отправки")
        self.assertEqual(self.api.requests.count(("POST", 10)), 3)
        self.assertEqual(self.state(), QUEUED)
        self.execute()
        self.assertEqual(self.api.requests.count(("PUT", 10)), 1)
        self.assertEqual(self.state(), PENDING)

    def test_429_put_rereads(self):
        self.api.direct = {10}
        self.api.put_errors = [RateLimit("PUT", {"Retry-After": "70"})]
        t = self.now
        self.execute()
        self.assertEqual(self.state(), DONE)
        self.assertGreaterEqual(self.now - t, 70)

    def test_retry_after_date(self):
        api = Client("not-a-real-token")
        with patch.object(
            api.session,
            "request",
            return_value=Mock(
                status_code=429,
                headers={"Retry-After": formatdate(self.now + 150, usegmt=True)},
            ),
        ) as req:
            with self.assertRaises(RateLimit) as error:
                api.submit(ROW, self.api.data)
            self.assertEqual(error.exception.after, 150)
            self.assertEqual(req.call_count, 1)
            self.assertNotIn(api.token, str(error.exception))

    def test_change_in_plan_blocks_post(self):
        self.pause_after_429()
        self.db.file(self.key, 10).write_text("{}", "utf8")
        self.execute()
        self.assertEqual(self.state(), BLOCK)
        self.assertFalse(self.api.replacements)
