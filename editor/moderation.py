"""Persisted replacement queue. Network operations stay on the editor worker."""

import math
import time
from collections import deque

from editor.book import check
from editor.service import RateLimit, TransportError, canonical
from editor.storage import BLOCK, HOLD, UNDO, PENDING, QUEUED, SAME, UNKNOWN


class Moderation:
    def __init__(self, engine, rows, records):
        self.e = engine
        self.db = engine.db
        self.rows = rows
        self.todo = deque(
            (n, r["cid"]) for n, r in records.items() if r["state"] == QUEUED
        )
        self.failures = 0
        self.suspended = False

    def change(self, n, cid, before, state, detail, **kw):
        changed = self.db.transfer(
            self.e.p, self.e.key, n, cid, before, state, detail, **kw
        )
        if changed and not kw.get("claim"):
            self.e.emit(n, state, detail)
        return changed

    def enqueue(self, n, cid):
        self.change(
            n,
            cid,
            "PUT",
            QUEUED,
            "Сайт предложил замену. Заявка в очереди.",
            score=self.e.score,
            risk=self.e.risk,
        )
        self.todo.append((n, cid))

    def step(self, drain=False):
        if not self.todo or self.suspended:
            return
        engine = self.e
        n, cid = self.todo[0]
        ready, spacing = self.db.pacing()
        delay = ready - time.time()
        if delay > 0:
            if not drain:
                return
            if delay > 3600:
                self.suspended = True
                engine.emit(
                    n,
                    QUEUED,
                    "Долгое ожидание по лимиту сайта. Продолжите позже из истории.",
                )
                return
            engine.countdown(n, delay, "Очередь заявок")
        engine.wait(0)
        engine.active_number = n
        if not self.db.owns_queue(engine.p, engine.key, n, cid):
            detail = "Статус в реестре изменён вручную. Заявка не отправлена."
            self.db.status(engine.key, n, HOLD, detail, cid, None, 0)
            engine.emit(n, HOLD, detail)
            self.todo.popleft()
            return
        row = self.rows.get(n)
        try:
            plan = self.db.load(engine.key, n)
            check(
                engine.opt.moderate and plan["epub"] == engine.job["hash"],
                "Проверьте параметры и EPUB.",
            )
            check(
                row
                and row["id"] == cid
                and plan["row"]["id"] == cid
                and row["volume"] == plan["row"]["volume"],
                "Изменился ID или том главы.",
            )
            sent = plan["sent"]
            current, _ = engine.api.read(engine.p, row)
            if canonical(current) == canonical(sent):
                self.change(
                    n, cid, "QUEUE", SAME, "Правка уже на сайте. Заявка не нужна."
                )
                self.todo.popleft()
                return
            check(
                canonical(current) == canonical(plan["old"]),
                "Глава изменилась. Сверьте заново.",
            )
        except (ValueError, KeyError, TypeError, OSError) as exc:
            self.change(
                n, cid, "QUEUE", BLOCK, "Заявка не отправлена. " + str(exc)[:155]
            )
            self.todo.popleft()
            return

        engine.wait(0)
        if engine.kind != UNDO and hasattr(engine.book, "stamp"):
            check(
                engine.book.signature == engine.book.stamp(),
                "EPUB изменился во время работы.",
            )
        if not self.change(
            n,
            cid,
            "QUEUE",
            UNKNOWN,
            "POST replacement",
            claim=True,
            pace=(time.time() + spacing, spacing),
        ):
            return
        engine.emit(n, "Модерация", "Отправка заявки")
        try:
            engine.api.submit(row, sent)
        except RateLimit as exc:
            self.failures += 1
            spacing = min(60, math.ceil(spacing * 1.5))
            backoff = max(exc.after or 0, 60 * 2 ** (self.failures - 1))
            self.suspended = self.failures >= 3 or backoff > 3600
            info = f"{exc} · пауза заявок {backoff} с" + (
                " · продолжите из истории" if self.suspended else ""
            )
            self.change(
                n, cid, "POST", QUEUED, info, pace=(time.time() + backoff, spacing)
            )
            if exc.remaining == "0":
                if self.suspended:
                    raise TransportError(
                        "Лимит сайта исчерпан. Очередь сохранена. Продолжите позже из истории."
                    ) from exc
                engine.countdown(n, backoff, "Лимит запросов сайта")
            return
        except Exception as exc:
            self.change(
                n,
                cid,
                "POST",
                UNKNOWN,
                "Нет подтверждения заявки. Сверьте с сайтом. " + str(exc)[:140],
            )
            raise
        self.failures = 0
        self.change(
            n,
            cid,
            "POST",
            PENDING,
            "Заявка принята сайтом",
            pace=(time.time() + spacing, max(8, spacing - 0.1)),
        )
        self.todo.popleft()
