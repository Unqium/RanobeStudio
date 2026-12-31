"""Read-only RanobeLib client. Every API attempt uses a single shared budget."""

import re, time, threading, requests, json
from collections import deque
from urllib.parse import urlsplit, parse_qs, urljoin
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor


class Cancel(Exception):
    pass


class Fatal(Exception):
    pass


def check(ok, why):
    if not ok:
        raise ValueError(why)


def parse(link):
    link = link.strip()
    u = urlsplit(link if "://" in link else "https://" + link)
    m = re.search(r"/([1-9]\d*--[\w-]+)(?:/|$)", u.path)
    check(
        u.hostname
        in ("ranobelib.me", "www.ranobelib.me", "ranobelib.org", "ranobelib.ru")
        and m,
        "Вставьте ссылку на книгу или главу RanobeLib.",
    )
    return m[1], parse_qs(u.query).get("bid", [""])[0]


def number(n):
    s = str(n).strip()
    return Decimal(s) if re.fullmatch(r"\d+(?:\.\d+)?", s) else Decimal("Infinity")


def group(data):
    groups = {}
    # The reader addresses a chapter by branch, volume and number, not by ID.
    # Record every allowed ID, but schedule exactly one request per address.
    slots = {}
    for item in data:
        for b in item.get("branches") or [item]:
            if (b.get("moderation") or {}).get("id") == 0:
                continue
            bid = str(b.get("branch_id") or 0)
            g = groups.setdefault(bid, dict(teams=[], rows=[]))
            for t in b.get("teams") or []:
                if (
                    isinstance(t, dict)
                    and t.get("name")
                    and t["name"] not in g["teams"]
                ):
                    g["teams"].append(t["name"])
            v, n = str(item.get("volume", "1")), str(item["number"])
            slot = bid, v, n
            cid = b["id"]
            if slot not in slots:
                slots[slot] = dict(id=cid, v=v, n=n, b=bid)
                g["rows"].append(slots[slot])
            row = slots[slot]
            if cid != row["id"]:
                ids = row.setdefault("candidates", [row["id"]])
                if cid not in ids:
                    ids.append(cid)
    for g in groups.values():
        g["rows"].sort(key=lambda r: (number(r["v"]), r["v"], number(r["n"])))
        g["title"] = ", ".join(g.pop("teams")) or "Основной перевод"
    check(groups, "Не найдено доступных переводов.")
    return groups


def spec(expr):
    ranges = []
    for s in re.split("[,;]", expr):
        if not s.strip():
            continue
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)?\s*([-–—])?\s*(\d+(?:\.\d+)?)?\s*", s)
        check(
            m and (m[1] or m[3]) and (m[2] or not m[3]),
            "Пример выбора глав — 1–40, 45, 50.5, 80–",
        )
        lo = number(m[1] or 0)
        hi = number(m[3]) if m[2] else lo
        check(lo <= hi, "Начало диапазона больше конца.")
        ranges.append((lo, hi))
    return lambda n: any(a <= number(n) <= b for a, b in ranges)


def select(rows, volume="", mode=0, start="", end="", custom="", exclude="", last=50):
    out = [r for r in rows if not volume or r["v"] == volume]
    if mode == 1:
        check(start or end, "Введите начало или конец диапазона.")
        check(
            all(not v or number(v).is_finite() for v in [start, end]),
            "Введите номера глав, например 10 или 10.5.",
        )
        test = spec(start + "-" + end)
        out = [r for r in out if test(r["n"])]
    if mode == 2:
        test = spec(custom)
        out = [r for r in out if test(r["n"])]
    if mode == 3:
        out = out[-last:]
    if exclude:
        skip = spec(exclude)
        out = [r for r in out if not skip(r["n"])]
    check(out, "Нет глав с такими номерами в выбранном переводе.")
    validate_rows(out)
    return out


def validate_rows(rows):
    slots, ids = set(), set()
    for r in rows:
        slot = r["v"], r["n"]
        allowed = r.get("candidates") or (r["id"],)
        check(
            slot not in slots and ids.isdisjoint(allowed),
            "В списке глав конфликт номеров или ID. Найдите книгу заново и проверьте перевод.",
        )
        slots.add(slot)
        ids.update(allowed)


class Control:
    def __init__(self):
        self.stop = threading.Event()
        self.pause = threading.Event()
        self.resume_at = 0.0

    def wait(self, s=0):
        until = time.monotonic() + s
        while True:
            if self.stop.is_set():
                raise Cancel
            left = until - time.monotonic()
            if not self.pause.is_set() and left <= 0:
                return
            self.stop.wait(0.12 if left <= 0 else min(left, 0.16))


class Gate:
    def __init__(self):
        self.lock = threading.Lock()
        self.calls = deque()
        self.limit = 96
        self.until = 0
        self.next = 0

    def remaining_wait(self, t):
        # Both rolling windows apply to all jobs, previews, retries and catalogues.
        return (
            max(
                self.until,
                self.next,
                self.calls[-self.limit] + 60.2 if len(self.calls) >= self.limit else 0,
                self.calls[-12] + 1.01 if len(self.calls) >= 12 else 0,
            )
            - t
        )

    def acquire(self, c, slow, fast=True):
        while True:
            c.wait()
            with self.lock:
                t = time.monotonic()
                while self.calls and self.calls[0] <= t - 60.2:
                    self.calls.popleft()
                delay = self.remaining_wait(t)
                if delay <= 0:
                    self.calls.append(t)
                    self.next = t + (
                        1.25 if slow else (0 if fast else 60.2 / self.limit)
                    )
                    return
                if delay >= 1:
                    c.resume_at = max(c.resume_at, t + delay)
            c.wait(min(delay, 0.5))

    def response(self, r):
        with self.lock:
            cap = r.headers.get("X-RateLimit-Limit", "")
            left = r.headers.get("X-RateLimit-Remaining", "")
            if cap.isdigit():
                self.limit = min(self.limit, max(1, int(cap) - 3))
            if r.status_code == 429:
                secs = r.headers.get("Retry-After", "")
                self.until = max(
                    self.until,
                    time.monotonic() + (max(1, int(secs)) if secs.isdigit() else 61),
                )
                self.limit = max(1, int(self.limit * 0.8))
            elif left.isdigit() and int(left) <= 6:
                # The last few responses can arrive out of order. When our own
                # window is full, wait for its rollover, not another full minute.
                now = time.monotonic()
                rollover = (
                    self.calls[0] + 60.3
                    if self.calls and len(self.calls) >= self.limit - 6
                    else now + 61
                )
                self.until = max(self.until, rollover)


GATE = Gate()
LOCAL = threading.local()


def session():
    if not hasattr(LOCAL, "s"):
        LOCAL.s = requests.Session()
        LOCAL.s.headers.update({"Referer": "https://ranobelib.me/"})
    return LOCAL.s


class Client:
    def __init__(self, token="", control=None, slow=False):
        self.token = re.sub("^Bearer +", "", token.strip(), flags=re.I)
        self.control = control or Control()
        self.slow = slow
        self.fast = True
        self.received = 0

    def request(self, path, params=None, image=False):
        headers = {}
        if image:
            url = urljoin("https://cover.cdnlibs.org/", path)
            u = urlsplit(url)
            check(
                u.scheme == "https"
                and re.fullmatch(r"([a-z0-9-]+\.)?cdnlibs\.org|ranobelib\.me", u.netloc)
                and u.path.startswith(("/uploads/", "/static/")),
                "Неизвестный адрес иллюстрации.",
            )
        else:
            url = "https://api.cdnlibs.org/api/" + path
            headers = {"Site-Id": "3", "Accept": "application/json"}
            if self.token:
                headers["Authorization"] = "Bearer " + self.token
        for i in range(4):
            self.control.wait([0, 1, 3, 7][i])
            if not image:
                GATE.acquire(self.control, self.slow, self.fast)
            try:
                with session().get(
                    url,
                    params=params,
                    headers=headers,
                    stream=True,
                    allow_redirects=False,
                    timeout=(6, 22),
                ) as r:
                    if not image:
                        GATE.response(r)
                    if r.status_code == 401 and not image:
                        raise Fatal(
                            "Нужен действующий API-токен. Введите его и продолжите загрузку."
                        )
                    if r.status_code == 429:
                        if image or i >= 1:
                            raise Fatal("Лимит запросов сайта. Продолжите позже.")
                        continue
                    if r.status_code in (408, 500, 502, 503, 504):
                        continue
                    check(
                        r.status_code == 200,
                        f"HTTP {r.status_code} · нет доступа или материал недоступен",
                    )
                    data = bytearray()
                    for part in r.iter_content(65536):
                        self.control.wait()
                        data.extend(part)
                        self.received += len(part)
                        check(len(data) < 100_000_000, "Слишком большой ответ сайта.")
                    if image:
                        return bytes(data)
                    doc = json.loads(data)
                    check(
                        isinstance(doc, dict)
                        and doc.get("data") is not None
                        and not doc.get("errors"),
                        "Сайт не вернул данные.",
                    )
                    return doc["data"]
            except (requests.RequestException, json.JSONDecodeError):
                continue
        raise Fatal("Сайт не отвечает. Проверьте соединение и продолжите загрузку.")

    def catalog(self, link):
        slug, bid = parse(link)
        root = "manga/" + slug
        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(self.request, root + "/chapters")
            d = self.request(root, {"fields[]": ["authors", "summary", "genres"]})
            check(str(d["id"]) == slug.split("--")[0], "Неверный ID книги.")
            groups = group(future.result())

        def names(key):
            return ", ".join(
                x.get("rus_name") or x.get("name") or "" for x in d.get(key) or []
            )

        meta = dict(
            id=d["id"],
            slug=slug,
            title=d.get("rus_name") or d["name"],
            author=names("authors"),
            summary=d.get("summary") or "",
            genres=names("genres"),
            cover=(d.get("cover") or {}).get("default"),
        )
        return meta, groups, bid

    def chapter(self, meta, row):
        q = dict(volume=row["v"], number=row["n"])
        if row["b"] != "0":
            q["branch_id"] = row["b"]
        d = self.request("manga/" + meta["slug"] + "/chapter", q)
        check(
            (
                d.get("manga_id"),
                str(d.get("branch_id") or 0),
                str(d.get("volume")),
                str(d.get("number")),
            )
            == (meta["id"], row["b"], row["v"], row["n"])
            and d.get("id") in row.get("candidates", [row["id"]]),
            "Сайт вернул другую главу или перевод.",
        )
        content = d.get("content")
        if isinstance(content, str) and content.lstrip().startswith("{"):
            try:
                content = json.loads(content)
            except ValueError:
                pass
        check(content and not d.get("pages"), "Текст недоступен.")
        return dict(
            source_id=d["id"],
            name=d.get("name") or "",
            content=content,
            attachments=d.get("attachments") or [],
        )
