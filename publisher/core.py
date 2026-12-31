"""Independent, persistent publication projects. No credentials in project data."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal

import requests
from editor.book import check
from editor.service import BASE, REF, retry_seconds

from .chapters import Chapter, clean, document, number

PATTERNS = {
    "тайтла": r"(?:/(?:book|manga)/|[?&]manga_id=|(?:^|/)(?=[0-9]+--))([0-9]+)",
    "команды": r"(?:/team/|[?&]team_id=)([0-9]+)",
    "ветки": r"(?:/branch/|[?&](?:bid|branch_id)=)([0-9]+)",
}


def identifier(s, kind):
    s = s.strip()
    m = re.fullmatch(r"([0-9]+)", s) or re.search(PATTERNS[kind], s, re.IGNORECASE)
    check(m and int(m[1]) > 0, "Проверьте ссылку или ID " + kind + ".")
    return int(m[1])


@dataclass
class Project:
    label: str = "Мой проект"
    book: str = ""
    team: str = ""
    branch: str = ""
    volume: str = "1"
    delay: int = 0
    interval: int = 60
    # Projects created before 1.8.1 have no unit keys. Their values are minutes.
    delay_unit: str = "min"
    interval_unit: str = "min"

    def wait_time(self, between):
        value, unit = (
            (self.interval, self.interval_unit)
            if between
            else (self.delay, self.delay_unit)
        )
        check(
            unit in ("min", "sec") and isinstance(value, int) and 0 <= value <= 100000,
            "Проверьте время в расписании.",
        )
        return value * (60 if unit == "min" else 1), f"{value} " + (
            "мин" if unit == "min" else "с"
        )

    def schedule_text(self, separator="\n", single=False):
        first, a = self.wait_time(False)
        pause, b = self.wait_time(True)
        start = "Старт через " + a if first else "Старт сразу"
        return (
            start
            if single
            else start + separator + ("Интервал " + b if pause else "Без интервала")
        )

    def destination(self):
        manga = identifier(self.book, "тайтла")
        team = identifier(self.team, "команды")
        check(
            re.fullmatch(r"[0-9]{1,9}", self.volume),
            "Том должен быть целым числом от 0.",
        )
        d = {"manga_id": manga, "teams": [team], "volume": str(int(self.volume))}
        if self.branch or re.search(
            r"/branch/|[?&](?:bid|branch_id)=", self.book, re.IGNORECASE
        ):
            d["branch_id"] = identifier(self.branch or self.book, "ветки")
        return d

    def summary(self):
        d = self.destination()
        return (
            f"Тайтл {d['manga_id']}   ·   Команда {d['teams'][0]}   ·   "
            + (f"Ветка {d['branch_id']}" if "branch_id" in d else "Основная ветка")
            + f"   ·   Том {d['volume']}"
        )


def legacy(folder):
    def load(name):
        return json.loads((folder / name).read_text(encoding="utf-8-sig"))

    config = load("settings.json") if (folder / "settings.json").exists() else {}
    p = Project(
        "Из Uploader 2.3",
        *[str(config.get(k) or "").strip() for k in ("Book", "Team", "Branch")],
        str(config.get("Volume") or "1"),
        int(config.get("Delay", 0)),
        int(config.get("Interval", 60)),
    )
    items = []
    for row in load("queue.json"):
        status = row.get("Status")
        if status not in ("pending", "done", "failed"):
            status = "unknown"
        if status == "pending" and (row.get("UploadedAt") or row.get("RemoteId")):
            status = "unknown"
        ch = Chapter(
            number(row["Number"]),
            row.get("Name") or "",
            row.get("Text") or "",
            row.get("Source") or "",
            status,
            row.get("Error") or "",
            row.get("UploadedAt") or "",
            str(row.get("RemoteId") or ""),
            row.get("Upload") is not False and status == "pending",
        )
        if ".epub" in ch.source.lower() and status != "done":
            clean(ch)
        items.append(ch)
    check(items, "В старой очереди нет глав.")
    return p, items


class Store:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, config TEXT NOT NULL, legacy INTEGER UNIQUE);
            CREATE TABLE IF NOT EXISTS chapters(id TEXT PRIMARY KEY, project INTEGER NOT NULL REFERENCES projects(id), data TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS chapter_project ON chapters(project);
            """)
            if not db.execute("SELECT 1 FROM projects").fetchone():
                self.create(Project(), db=db)
            db.execute(
                """UPDATE chapters SET data=json_set(data,'$.status','unknown','$.selected',json('false'),'$.error','Студия закрылась во время отправки. Сверьте главу с сайтом.') WHERE json_extract(data,'$.status')='sending'"""
            )

    def connect(self):
        db = sqlite3.connect(self.path, timeout=6)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def projects(self):
        with closing(self.connect()) as db:
            return {
                i: (Project(**json.loads(cfg)), bool(old))
                for i, cfg, old in db.execute(
                    "SELECT id,config,legacy FROM projects ORDER BY id"
                )
            }

    def load(self, pid):
        with closing(self.connect()) as db:
            return sorted(
                [
                    Chapter(**json.loads(r[0]))
                    for r in db.execute(
                        "SELECT data FROM chapters WHERE project=?", (pid,)
                    )
                ],
                key=lambda c: Decimal(c.num),
            )

    def create(self, p, items=(), old=False, db=None):
        if db is None:
            with closing(self.connect()) as conn, conn:
                return self.create(p, items, old, conn)
        pid = db.execute(
            "INSERT INTO projects(config,legacy) VALUES(?,?)",
            (dump(p), 1 if old else None),
        ).lastrowid
        self.save(pid, items, db)
        return pid

    def configure(self, pid, p):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE projects SET config=? WHERE id=?", (dump(p), pid))

    def save(self, pid, items, db=None):
        if db is None:
            with closing(self.connect()) as conn, conn:
                return self.save(pid, items, conn)
        db.executemany(
            "INSERT INTO chapters VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            ((c.uid, pid, dump(c)) for c in items),
        )

    def delete(self, pid, items):
        with closing(self.connect()) as db, db:
            db.executemany(
                "DELETE FROM chapters WHERE project=? AND id=? AND json_extract(data,'$.status')='pending'",
                ((pid, c.uid) for c in items),
            )

    def delete_project(self, pid):
        # Keep a usable empty workspace even when the last project is removed.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            check(
                db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone(),
                "Проект не найден.",
            )
            check(
                not db.execute(
                    "SELECT 1 FROM chapters WHERE project=? AND json_extract(data,'$.status')='sending'",
                    (pid,),
                ).fetchone(),
                "Сначала остановите отправку.",
            )
            other = db.execute(
                "SELECT id FROM projects WHERE id<>? ORDER BY id LIMIT 1", (pid,)
            ).fetchone()
            target = other[0] if other else self.create(Project(), db=db)
            db.execute("DELETE FROM chapters WHERE project=?", (pid,))
            db.execute("DELETE FROM projects WHERE id=?", (pid,))
            return target

    def mark(self, pid, items):
        with closing(self.connect()) as db, db:
            db.executemany(
                "UPDATE chapters SET data=json_set(data,'$.selected',json(?)) WHERE project=? AND id=?",
                ((json.dumps(c.selected), pid, c.uid) for c in items),
            )

    def duplicates(self, pid, dest, batch):
        wanted = {c.num for c in batch}
        check(
            len(wanted) == len(batch),
            "Один номер встречается в выборе дважды. Проверьте очередь.",
        )
        with closing(self.connect()) as db:
            for i, (p, _) in self.projects().items():
                if i != pid:
                    try:
                        other = p.destination()
                    except ValueError:
                        continue
                    if any(
                        dest.get(k) != other.get(k)
                        for k in ("manga_id", "volume", "branch_id")
                    ):
                        continue
                for (n,) in db.execute(
                    """SELECT json_extract(data,'$.num') FROM chapters WHERE project=? AND json_extract(data,'$.status') IN ('done','unknown','sending')""",
                    (i,),
                ):
                    check(
                        n not in wanted,
                        f"Глава {n} уже отправлялась в проекте «{p.label}». Сверьте результат на сайте.",
                    )


def dump(obj):
    return json.dumps(asdict(obj), ensure_ascii=False)


def payload(dest, c):
    return dict(
        **dest,
        content=document(c.body),
        expired_type=0,
        name=c.title,
        number=number(c.num),
        publish_at=None,
        pages=[],
        attachments=[],
    )


class Rejected(Exception):
    pass


class Uncertain(Exception):
    pass


def normalize_token(token):
    secret = re.sub(r"^Bearer\s+", "", token.strip(), flags=re.IGNORECASE)
    check(
        secret
        and secret.lower() != "bearer"
        and secret.isascii()
        and secret.isprintable()
        and not re.search(r"\s", secret),
        "Проверьте формат токена.",
    )
    return secret


def send(data, token):
    secret = normalize_token(token)
    try:
        r = requests.post(
            BASE + "/chapters",
            json=data,
            headers={
                "Authorization": "Bearer " + secret,
                "Accept": "application/json",
                "Referer": REF,
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RanobeLibUploader/2.3",
            },
            timeout=(12, 45),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise Uncertain(
            "Связь прервалась. Проверьте на сайте, появилась ли глава."
        ) from None
    code = r.status_code
    try:
        result = r.json()
    except ValueError:
        result = None
    if 400 <= code < 500 and code != 408:
        msg = {
            401: "Токен недействителен или устарел.",
            403: "Нет прав на добавление главы.",
            409: "Проверьте, нет ли такой главы на сайте.",
            429: "Лимит запросов. Повторите позже.",
        }.get(code, "Запрос отклонён.")
        if code == 429 and (sec := retry_seconds(r.headers)):
            msg += f" Подождите {sec} с."
        if code == 422 and isinstance(result, dict):
            reason = result.get("errors") or result.get("message")
            if reason:
                msg = json.dumps(reason, ensure_ascii=False).replace(
                    secret, "[скрыто]"
                )[:800]
        raise Rejected(f"HTTP {code} · {msg}")
    if (
        not 200 <= code < 300
        or not isinstance(result, dict)
        or result.get("errors")
        or result.get("success") is False
    ):
        raise Uncertain(
            f"HTTP {code} · Отправка не подтверждена. Сверьте главу с сайтом."
        )
    obj = result.get("data", result)
    if not isinstance(obj, dict) or not obj.get("id"):
        raise Uncertain("Ответ без ID главы. Сверьте результат на сайте.")
    return str(obj["id"])


def validate(store, pid, project, items, stop, progress):
    dest = project.destination()
    check(items, "Нет отмеченных глав.")
    store.duplicates(pid, dest, items)
    for i, c in enumerate(items):
        if stop.is_set():
            return False
        check(c.selected and c.status == "pending", "Изменился состав очереди.")
        try:
            payload(dest, c)
        except ValueError as ex:
            raise ValueError(f"Глава {c.num} · {ex}") from ex
        if not i % 20:
            progress(f"Проверка   ·   {i + 1} из {len(items)}")
    return True


def publish(store, pid, project, items, stop, progress, update, token, transport=send):
    dest = project.destination()
    store.duplicates(pid, dest, items)
    count = 0
    for i, c in enumerate(items):
        check(c.selected and c.status == "pending", "Изменился состав очереди.")
        seconds, duration = project.wait_time(i > 0)
        if seconds:
            progress(
                f"Глава {c.num}   ·   ожидание {duration}   ·   отправлено {count} из {len(items)}"
            )
            if stop.wait(seconds):
                break
        if stop.is_set():
            break
        data = payload(dest, c)
        sending = replace(c, status="sending", error="")
        store.save(pid, [sending])
        update(sending)
        progress(f"Отправка главы {c.num}   ·   {i + 1} из {len(items)}")
        try:
            remote = transport(data, token)
            finished = replace(
                c,
                status="done",
                selected=False,
                error="",
                date=datetime.now().isoformat(timespec="seconds"),
                remote=remote,
            )
        except (Rejected, ValueError) as ex:
            finished = replace(c, status="failed", selected=False, error=str(ex))
        except Exception as ex:
            finished = replace(
                c,
                status="unknown",
                selected=False,
                error=str(ex)
                if isinstance(ex, Uncertain)
                else "Сверьте результат на сайте.",
            )
        try:
            store.save(pid, [finished])
        except Exception:
            update(
                replace(
                    sending,
                    status="unknown",
                    selected=False,
                    error="Не удалось записать ответ. Сверьте главу с сайтом.",
                )
            )
            raise
        update(finished)
        if finished.status != "done":
            raise ValueError(f"Глава {c.num} · {finished.error}")
        count += 1
    return count
