import json
import math
from editor.moderation import Moderation
import time
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from editor.book import Book, check
from editor.service import (
    Denied,
    RateLimit,
    Project,
    Stopped,
    TransportError,
    attachments,
    canonical,
    resolve,
)
from editor.storage import (
    BLOCK,
    DONE,
    DRY,
    ERROR,
    HOLD,
    PLAN,
    REVIEW,
    SAME,
    SKIP,
    UNDO,
    UNKNOWN,
    WAIT,
)
from editor.sync import Options, atomic, prepare, store_json


def equal(a, b):
    return canonical(a) == canonical(b)


def apply_names(data, mapping):
    result = deepcopy(data)
    for node in result["content"]["content"]:
        if node["type"] == "image":
            for item in node["attrs"]["images"]:
                if item["image"] in mapping:
                    item["image"] = mapping[item["image"]]["name"]
    result["attachments"] = attachments(
        [mapping.get(a["name"], a) for a in data["attachments"]]
    )
    return result


def restore_plan(base, current, hashes, options):
    check(
        "sent" in base and equal(current, base["sent"]),
        "После записи глава изменилась. Откат пропущен.",
    )
    original = deepcopy(base["old"])
    present = {a["name"] for a in current["attachments"]}
    mapping = {}
    for att in original["attachments"]:
        name = att["name"]
        if name not in present:
            check(name in base["media"], "Нет сохранённого файла для отката")
            mapping[name] = dict(
                name="epub:" + base["media"][name], extension=att["extension"]
            )
    target = apply_names(original, mapping)
    return dict(
        old=current,
        new=target,
        media=hashes,
        score=None,
        risk=0,
        issues=[],
        changes=["Восстановление"],
        art=[],
        epub=base["epub"],
        options=asdict(options),
    )


class Engine:
    def __init__(self, store, api, delay, emit):
        self.db = store
        self.api = api
        self.wait = delay
        self.emit = emit

    def countdown(self, n, seconds, reason):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            minutes, seconds = divmod(math.ceil(left), 60)
            self.emit(n, "Ожидание", f"{reason} · ещё {minutes}:{seconds:02d}")
            self.wait(min(1, left))

    def open(self, key):
        self.key = key
        self.job = self.db.job(key)
        self.p = Project(**json.loads(self.job["project"]))
        self.opt = Options(**json.loads(self.job["options"]))
        self.kind = self.job["kind"]
        self.base = self.job["base"]
        self.media = self.db.media

    def fetch_media(self, atts):
        out = {}
        for a in atts:
            self.wait(0)
            out[a["name"]] = self.media.put(self.api.image(a))
        return out

    def backup(self, n, plan):
        folder = self.db.file(self.key, n).parent
        store_json(folder / "backup.json", plan["old"])
        store_json(folder / "preview.json", plan["new"])
        for h in plan["media"].values():
            path = folder / "art" / h
            if not path.exists():
                atomic(path, self.media.get(h))
        self.db.save(self.key, n, plan)

    def uploads(self, n, plan):
        mapping = plan.get("uploads", {}).copy()
        for a in plan["new"]["attachments"]:
            name = a["name"]
            if not name.startswith("epub:") or name in mapping:
                continue
            self.wait(0)
            h = name[5:]
            self.emit(n, "Загрузка арта", a["extension"])
            self.db.stage(self.key, n, "Загрузка " + h)
            mapping[name] = self.api.upload(
                h[:16] + "." + a["extension"], self.media.get(h)
            )
            plan["uploads"] = mapping
            self.db.save(self.key, n, plan)
        return apply_names(plan["new"], mapping)

    def update(self, n, state, detail):
        self.db.status(self.key, n, state, detail, self.cid, self.score, self.risk)
        self.emit(n, state, detail)

    def complete(self, n, state, detail):
        self.update(n, state, detail)
        self.db.mark(
            self.p,
            n,
            self.cid,
            None if state == DONE else state,
            self.key + " " + detail,
        )

    def confirm(self, n, row, plan):
        for i in range(3):
            if i:
                self.wait(i)
            actual, _ = self.api.read(self.p, row)
            if equal(actual, plan["sent"]):
                self.complete(n, DONE, "Результат сверён с сайтом")
                return
            if not equal(actual, plan["old"]):
                break
        self.update(
            n, UNKNOWN, "На сайте другая версия. Повторная запись заблокирована."
        )

    def write(self, n, row, plan, start):
        self.wait(0)
        if not (self.opt.fast and time.monotonic() - start < 3 and self.kind != UNDO):
            current, _ = self.api.read(self.p, row)
            check(
                equal(current, plan["old"]),
                "Глава изменилась до записи. Сверьте заново.",
            )
        sent = self.uploads(n, plan)
        plan["sent"] = sent
        self.db.save(self.key, n, plan)
        self.wait(0)
        if plan.get("uploads") or time.monotonic() - start > 8:
            check(
                equal(self.api.read(self.p, row)[0], plan["old"]),
                "Глава изменилась перед записью.",
            )
        self.db.reserve(self.p, self.key, n, self.cid, "PUT")
        self.emit(n, "Запись", "Сохранение на сайте")
        try:
            for attempt in range(3):
                try:
                    self.api.write(row, sent)
                    break
                except RateLimit as exc:
                    self.db.stage(self.key, n, str(exc))
                    if attempt == 2 or (exc.after or 0) > 3600:
                        raise
                    self.countdown(
                        n,
                        max(exc.after or 0, 60 * 2**attempt),
                        "HTTP 429 при сохранении",
                    )
                    current, _ = self.api.read(self.p, row)
                    if equal(current, sent):
                        self.complete(n, DONE, "Результат сверён с сайтом")
                        return
                    check(
                        equal(current, plan["old"]), "Глава изменилась во время паузы."
                    )
                    self.wait(0)
        except Denied as ex:
            if ex.offer and not ex.limited and self.opt.moderate:
                self.moderation.enqueue(n, self.cid)
                return
            self.complete(
                n,
                BLOCK,
                "403 • доступна модерация"
                if ex.offer and not ex.limited
                else "403 • изменение отклонено",
            )
            if ex.limited or not self.opt.follow:
                raise Stopped()
            return
        self.confirm(n, row, plan)

    def one(self, n, row, record, book, source):
        if not row:
            self.update(n, SKIP, "Нет единственной главы в выбранной ветке и томе")
            return
        self.cid = row["id"]
        held = self.db.held(self.p, n, self.cid)
        if held and self.kind != DRY:
            if held["state"] == UNKNOWN and held["reason"] == self.key + " PUT":
                plan = self.db.load(self.key, n)
                check(
                    plan["row"] == row or plan["row"]["id"] == self.cid,
                    "Изменился ID главы",
                )
                self.confirm(n, row, plan)
                return
            self.update(n, HOLD, held["state"] + " • откройте реестр")
            return
        self.emit(n, "Чтение", row.get("site") or "")
        start = time.monotonic()
        old, atts = self.api.read(self.p, row)
        row = dict(row, site=old["name"])
        if self.base:
            check(n in source and source[n]["cid"] == self.cid, "Изменился ID главы")
            prev = self.db.load(self.base, n)
            check(prev["row"]["volume"] == row["volume"], "Изменился том")
            if self.kind == UNDO:
                check(
                    source[n]["state"] == DONE,
                    "Можно вернуть только подтверждённую запись.",
                )
                plan = restore_plan(prev, old, self.fetch_media(atts), self.opt)
            else:
                check(
                    source[n]["state"] in (PLAN, REVIEW) and equal(old, prev["old"]),
                    "После сверки данные изменились. Проверьте заново.",
                )
                check(
                    book.digest == prev["epub"] and prev["options"] == asdict(self.opt),
                    "Изменились книга или параметры.",
                )
                plan = prev
                if atts:
                    check(
                        self.fetch_media(atts) == plan["media"],
                        "Вложения изменились после сверки",
                    )
        else:
            hashes = self.fetch_media(atts)
            plan = prepare(book, n, old, self.media, hashes, self.opt)
        if record.get("checksum") and record.get("state") in (WAIT, ERROR):
            previous = self.db.load(self.key, n)
            if (
                previous.get("uploads")
                and previous["row"]["id"] == self.cid
                and equal(old, previous["old"])
                and equal(plan["new"], previous["new"])
            ):
                plan["uploads"] = previous["uploads"]
        plan["row"] = row
        self.score = plan["score"]
        self.risk = plan["risk"]
        self.backup(n, plan)
        if equal(old, plan["new"]):
            self.update(n, SAME, "Без изменений")
            return
        details = " · ".join(plan["changes"] + plan["issues"])
        if self.kind == DRY:
            self.update(n, REVIEW if self.risk else PLAN, details)
            return
        if not self.base and self.risk and (self.risk == 2 or self.opt.guard):
            self.update(n, REVIEW, details)
            return
        if self.risk == 2 and source[n]["state"] != REVIEW:
            self.update(n, REVIEW, details)
            return
        self.write(n, row, plan, start)

    def run(self, key, book=None):
        self.open(key)
        self.active_number = 0
        if hasattr(self.api, "pause"):
            self.api.pause = lambda seconds: (
                self.countdown(self.active_number, seconds, "Ожидание ответа API")
                if seconds >= 5
                else self.wait(seconds)
            )
        state = "Завершено"
        try:
            if self.kind != UNDO:
                if not book:
                    book = Book(self.job["path"])
                book.verify()
                check(
                    book.digest == self.job["hash"], "EPUB изменился с начала операции."
                )
            check(self.kind == DRY or self.api.token, "Для записи нужен API-токен")
            self.wait(0)
            check(
                resolve(self.p, self.api.branches(self.p)) == self.p,
                "Перепроверьте выбранную ветку",
            )
            rows = self.api.chapters(self.p)
            check(rows, "Нет подходящих глав. Проверьте команду и том.")
            db = self.db
            records = db.rows(key)
            source = db.rows(self.base) if self.base else {}
            if self.base:
                base_job = db.job(self.base)
                check(
                    json.loads(base_job["project"]) == asdict(self.p), "Другой проект"
                )
            store_json(
                Path(self.job["folder"]) / "map.json",
                [r for k, r in rows.items() if k in records],
            )
            self.db.legacy(self.p)
            self.book = book
            self.moderation = Moderation(self, rows, records)
            delay = 0
            for n, record in records.items():
                if record["state"] not in (WAIT, ERROR, UNKNOWN):
                    continue
                self.wait(delay)
                self.moderation.step()
                self.active_number = n
                if self.kind != UNDO and hasattr(book, "stamp"):
                    check(
                        book.signature == book.stamp(),
                        "EPUB изменился во время работы. Начните заново.",
                    )
                self.cid = 0
                self.score = None
                self.risk = 0
                t = time.monotonic()
                try:
                    if book and n not in book and self.kind != UNDO:
                        self.update(n, SKIP, "Нет в EPUB")
                        continue
                    self.one(n, rows.get(n), record, book, source)
                except Stopped:
                    raise
                except Exception as exc:
                    protected = any(
                        x["cid"] == self.cid and x["n"] == n and x["state"] == UNKNOWN
                        for x in db.holds(self.p)
                    )
                    self.update(
                        n,
                        UNKNOWN if protected else ERROR,
                        str(exc)[:280] or type(exc).__name__,
                    )
                    if (
                        isinstance(exc, TransportError)
                        or protected
                        or not isinstance(exc, (ValueError, KeyError))
                    ):
                        raise
                delay = self.opt.delay
                if self.opt.auto:
                    delay = max(delay, min(8, (time.monotonic() - t) * 0.35))
            while self.moderation.todo and not self.moderation.suspended:
                self.moderation.step(drain=True)
            if self.moderation.todo:
                state = "Ожидает отправки"
            elif any(
                r["state"] in (ERROR, UNKNOWN, REVIEW, BLOCK)
                for r in db.rows(key).values()
            ):
                state = "Есть вопросы"
        except Stopped:
            state = "Остановлено"
        except Exception:
            state = "Прервано"
            raise
        finally:
            self.db.finish(key, state)
            self.db.export(key)
        return state
