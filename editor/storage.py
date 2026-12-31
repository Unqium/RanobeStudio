"""Versioned jobs and recovery journal. No credentials in SQLite or reports."""

import json
import os
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from editor.book import check
from editor.sync import Media, digest, store_json

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RanobeLibEditor"
DEFAULT = Path.home() / "Documents" / "RanobeLibEditor"
WAIT = "В очереди"
QUEUED = "Ждёт отправки"
PLAN = "К применению"
REVIEW = "На проверку"
SAME = "Совпадает"
DONE = "Обновлено"
PENDING = "На модерации"
UNKNOWN = "Проверить запись"
BLOCK = "Нет доступа"
SKIP = "Пропуск"
HOLD = "В реестре"
ERROR = "Ошибка"
DRY = "Сверка"
WRITE = "Обновление"
UNDO = "Откат"


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def packed(x):
    return json.dumps(x, ensure_ascii=False)


class Store:
    def __init__(self, home=HOME):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "editor5.db"
        self.media = Media(self.home / "art5")
        with self.db() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,started TEXT,kind TEXT,project TEXT,options TEXT,path TEXT,hash TEXT,folder TEXT,base TEXT,state TEXT);
            CREATE TABLE IF NOT EXISTS chapters(job TEXT,n INTEGER,cid INTEGER,state TEXT,detail TEXT,score INTEGER,risk INTEGER,checksum TEXT,PRIMARY KEY(job,n));
            CREATE TABLE IF NOT EXISTS holds(project TEXT,n INTEGER,cid INTEGER,state TEXT,reason TEXT,changed TEXT,PRIMARY KEY(project,n,cid));
            CREATE TABLE IF NOT EXISTS imports(project TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS pacing(channel TEXT PRIMARY KEY,ready REAL,spacing REAL);
            CREATE TABLE IF NOT EXISTS events(job TEXT,n INTEGER,stamp TEXT,stage TEXT);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as c, c:
            c.row_factory = sqlite3.Row
            yield c

    def legacy(self, p):
        key = p.key
        if key == "271105_main_68189":
            key = "271105_68189_v62"
        path = self.home / (key + ".sqlite3")
        if not path.exists():
            return
        with self.db() as c:
            if c.execute("SELECT 1 FROM imports WHERE project=?", (p.key,)).fetchone():
                return
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as old:
                tables = {
                    r[0]
                    for r in old.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                if "manual" in tables:
                    for n, cid, state, stamp in old.execute(
                        "SELECT * FROM manual WHERE state!=3"
                    ):
                        c.execute(
                            "INSERT OR IGNORE INTO holds VALUES(?,?,?,?,?,?)",
                            (
                                p.key,
                                n,
                                cid or 0,
                                [REVIEW, PENDING, "Готово"][state],
                                "Реестр 4.x",
                                stamp,
                            ),
                        )
                if "skips" in tables:
                    for n, cid, reason, state, stamp in old.execute(
                        "SELECT * FROM skips WHERE state>0"
                    ):
                        c.execute(
                            "INSERT OR IGNORE INTO holds VALUES(?,?,?,?,?,?)",
                            (p.key, n, cid or 0, SKIP, reason, stamp),
                        )
            c.execute("INSERT OR IGNORE INTO imports VALUES(?)", (p.key,))

    def create(self, p, opts, path, bookhash, nums, folder, kind, base=""):
        self.legacy(p)
        key = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        target = Path(folder).resolve() / p.key / ("v5_" + key)
        target.mkdir(parents=True)
        with self.db() as c:
            c.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    now(),
                    kind,
                    packed(asdict(p)),
                    packed(asdict(opts)),
                    str(path),
                    bookhash,
                    str(target),
                    base,
                    "В работе",
                ),
            )
            c.executemany(
                "INSERT INTO chapters VALUES(?,?,0,?,?,NULL,0,NULL)",
                [(key, n, WAIT, "") for n in nums],
            )
        return key

    def jobs(self):
        with self.db() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT j.*, count(n) count FROM jobs j JOIN chapters ON j.id=chapters.job GROUP BY j.id ORDER BY j.rowid DESC"
                )
            ]

    def job(self, key):
        with self.db() as c:
            return dict(c.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone())

    def rows(self, key):
        with self.db() as c:
            return {
                r["n"]: dict(r)
                for r in c.execute(
                    "SELECT * FROM chapters WHERE job=? ORDER BY n", (key,)
                )
            }

    def finish(self, key, state):
        with self.db() as c:
            c.execute("UPDATE jobs SET state=? WHERE id=?", (state, key))

    def stage(self, key, n, stage):
        with self.db() as c:
            c.execute("INSERT INTO events VALUES(?,?,?,?)", (key, n, now(), stage))

    def file(self, key, n, suffix="plan"):
        return Path(self.job(key)["folder"]) / str(n) / (suffix + ".json")

    def save(self, key, n, plan):
        store_json(self.file(key, n), plan)
        with self.db() as c:
            c.execute(
                "UPDATE chapters SET checksum=? WHERE job=? AND n=?",
                (digest(plan), key, n),
            )

    def load(self, key, n):
        data = json.loads(self.file(key, n).read_text("utf8"))
        with self.db() as c:
            stored = c.execute(
                "SELECT checksum FROM chapters WHERE job=? AND n=?", (key, n)
            ).fetchone()
        check(
            stored and stored[0] == digest(data),
            "Файл плана был изменён. Нужна повторная сверка.",
        )
        return data

    def status(self, key, n, state, detail, cid=0, score=None, risk=0):
        with self.db() as c:
            c.execute(
                "UPDATE chapters SET state=?,detail=?,cid=?,score=?,risk=? WHERE job=? AND n=?",
                (state, detail, cid, score, risk, key, n),
            )
            c.execute(
                "INSERT INTO events VALUES(?,?,?,?)",
                (key, n, now(), state + " " + detail),
            )

    def holds(self, p):
        self.legacy(p)
        with self.db() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM holds WHERE project=? ORDER BY n", (p.key,)
                )
            ]

    def mark(self, p, n, cid, state, reason=""):
        with self.db() as c:
            if state:
                c.execute(
                    "INSERT OR REPLACE INTO holds VALUES(?,?,?,?,?,?)",
                    (p.key, n, cid, state, reason, now()),
                )
            else:
                c.execute(
                    "DELETE FROM holds WHERE project=? AND n=? AND cid=?",
                    (p.key, n, cid),
                )

    def reserve(self, p, key, n, cid, stage):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            check(
                not c.execute(
                    "SELECT 1 FROM holds WHERE project=? AND n=? AND cid IN (0,?)",
                    (p.key, n, cid),
                ).fetchone(),
                "Запись уже защищена реестром",
            )
            c.execute(
                "INSERT INTO holds VALUES(?,?,?,?,?,?)",
                (p.key, n, cid, UNKNOWN, key + " " + stage, now()),
            )
            c.execute(
                "UPDATE chapters SET state=?,cid=?,detail=? WHERE job=? AND n=?",
                (UNKNOWN, cid, stage, key, n),
            )
            c.execute("INSERT INTO events VALUES(?,?,?,?)", (key, n, now(), stage))

    def export(self, key):
        with self.db() as c:
            events = [
                list(r)
                for r in c.execute(
                    "SELECT stamp,n,stage FROM events WHERE job=? ORDER BY rowid",
                    (key,),
                )
            ]
        store_json(
            Path(self.job(key)["folder"]) / "report.json",
            dict(
                job=self.job(key), chapters=list(self.rows(key).values()), events=events
            ),
        )

    def held(self, p, n, cid):
        with self.db() as c:
            r = c.execute(
                "SELECT * FROM holds WHERE project=? AND n=? AND cid IN (0,?) ORDER BY cid LIMIT 1",
                (p.key, n, cid),
            ).fetchone()
            return dict(r) if r else None

    def pacing(self):
        with self.db() as c:
            r = c.execute(
                "SELECT ready,spacing FROM pacing WHERE channel='replacement'"
            ).fetchone()
            return tuple(r) if r and r[0] > time.time() - 3600 else (0, 8)

    def transfer(
        self,
        p,
        key,
        n,
        cid,
        before,
        state,
        detail,
        pace=None,
        claim=False,
        score=None,
        risk=None,
    ):
        """One transaction for ownership, journal, progress and the shared POST clock."""
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if claim:
                r = c.execute(
                    "SELECT ready FROM pacing WHERE channel='replacement'"
                ).fetchone()
                if r and r[0] > time.time():
                    return False
            owner = {QUEUED: "QUEUE", UNKNOWN: "POST"}.get(state, detail)
            expected = QUEUED if before == "QUEUE" else UNKNOWN
            changed = c.execute(
                "UPDATE holds SET state=?,reason=?,changed=? WHERE project=? AND n=? AND cid=? AND state=? AND reason=?",
                (
                    state,
                    key + " " + owner,
                    now(),
                    p.key,
                    n,
                    cid,
                    expected,
                    key + " " + before,
                ),
            )
            check(changed.rowcount == 1, "Статус заявки уже изменён. Проверьте реестр.")
            if state == SAME:
                c.execute(
                    "DELETE FROM holds WHERE project=? AND n=? AND cid=?",
                    (p.key, n, cid),
                )
            c.execute(
                "UPDATE chapters SET state=?,detail=?,score=coalesce(?,score),risk=coalesce(?,risk) WHERE job=? AND n=?",
                (state, detail, score, risk, key, n),
            )
            c.execute(
                "INSERT INTO events VALUES(?,?,?,?)",
                (key, n, now(), detail if claim else state + " " + detail),
            )
            if pace:
                c.execute(
                    "INSERT OR REPLACE INTO pacing VALUES('replacement',?,?)", pace
                )
            return True

    def owns_queue(self, p, key, n, cid):
        with self.db() as c:
            return (
                c.execute(
                    "SELECT 1 FROM holds WHERE project=? AND n=? AND cid=? AND state=? AND reason=?",
                    (p.key, n, cid, QUEUED, key + " QUEUE"),
                ).fetchone()
                is not None
            )
