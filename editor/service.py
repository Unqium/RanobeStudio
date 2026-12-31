"""RanobeLib transport. Tokens never go into the workspace or to image hosts."""

import json
import mimetypes
import math
from email.utils import parsedate_to_datetime
import re
import time
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from editor.book import check

BASE = "https://api.cdnlibs.org/api"
REF = "https://ranobelib.me/"


def team_id(s):
    if not s.strip():
        return None
    m = re.fullmatch(
        r"(?:https?://[^/]+/(?:\w+/)?team/)?(\d+)(?:--[^/?]+)?/?(?:\?.*)?", s.strip()
    )
    check(m and int(m[1]) > 0, "Проверьте ссылку или номер команды.")
    return int(m[1])


@dataclass(frozen=True)
class Project:
    slug: str
    bid: int | None
    team: int | None
    volume: str = ""

    @property
    def mid(self):
        return int(self.slug.split("--")[0])

    @property
    def key(self):
        return f"{self.mid}_{self.bid or 'main'}_{self.team or 'any'}"

    @classmethod
    def parse(cls, url, team="", volume="", branch=""):
        u = urlsplit(url.strip())
        m = re.search(r"(?:^|/)([1-9]\d*--[\w-]+)(?:/|$)", u.path, re.ASCII)
        check(m, "Укажите ссылку на книгу с номером и названием.")
        bid = branch.strip() or parse_qs(u.query).get("bid", [""])[0]
        check(not bid or (bid.isdecimal() and int(bid) > 0), "Неверный номер ветки")
        check(
            not volume or re.fullmatch(r"\d+(?:\.\d+)?", volume), "Проверьте номер тома"
        )
        return cls(m[1], int(bid) if bid else None, team_id(team), volume)

    def read(self, row):
        p = {"branch_id": self.bid} if self.bid else {}
        p.update(volume=row["volume"], number=row["number"])
        return f"/manga/{self.slug}/chapter?" + urlencode(p)

    def page(self, row):
        return f"{REF}ru/{self.slug}/read/v{row['volume']}/c{row['number']}" + (
            f"?bid={self.bid}" if self.bid else ""
        )


def teams(d):
    return sorted(
        int(x["id"] if isinstance(x, dict) else x)
        for x in (d.get("team_ids") or d.get("teams") or [])
    )


def resolve(project, branches):
    from dataclasses import replace

    choices = [
        x
        for x in branches
        if (not project.bid or x["id"] == project.bid)
        and (not project.team or project.team in teams(x))
    ]
    if not branches and not project.bid:
        return project
    check(len(choices) == 1, "Выберите одну подходящую ветку и проверьте команду.")
    return replace(project, bid=choices[0]["id"])


def match(project, raw):
    groups = defaultdict(list)
    ids = Counter()
    for entry in raw:
        v = str(entry.get("volume", ""))
        n = str(entry.get("number", ""))
        if not re.fullmatch(r"\d+(?:\.0+)?", n) or not re.fullmatch(r"\d+(\.\d+)?", v):
            continue
        for b in entry.get("branches") or [entry]:
            if b.get("branch_id") != project.bid:
                continue
            if project.volume and v != project.volume:
                continue
            cid = b.get("id")
            if type(cid) != int or cid < 1:
                continue
            ids[cid] += 1
            if project.team and teams(b) and project.team not in teams(b):
                continue
            num = int(n.split(".")[0])
            groups[num].append(
                dict(
                    number=num,
                    volume=v,
                    id=cid,
                    branch_id=project.bid,
                    manga_id=project.mid,
                    # The catalogue heading belongs to its own chapter ID.
                    site=b.get(
                        "name", entry.get("name") if entry.get("id") == cid else None
                    ),
                )
            )
    return {n: g[0] for n, g in groups.items() if len(g) == 1 and ids[g[0]["id"]] == 1}


def snapshot(project, row, d):
    for k in ("manga_id", "id", "branch_id", "volume", "number"):
        check(str(d.get(k)) == str(row[k]), f"Не совпадает поле {k}. Проверьте проект.")
    check(
        project.mid == d["manga_id"]
        and project.bid == d.get("branch_id")
        and (not project.volume or str(d["volume"]) == project.volume),
        "Глава вне проекта",
    )
    check(
        "teams" in d and (not project.team or project.team in teams(d)),
        "Команда не совпадает.",
    )
    check(
        d["expired_type"] == 0
        and not d.get("pages")
        and not d.get("pages_count")
        and not d.get("has_pages")
        and d.get("publish_at") is None
        and d.get("bundle_id") is None,
        "Особые параметры доступа, страниц или публикации",
    )
    doc = d["content"]
    if isinstance(doc, str):
        doc = json.loads(doc)
    check(
        isinstance(doc, dict)
        and set(doc) == {"type", "content"}
        and doc["type"] == "doc"
        and isinstance(doc["content"], list)
        and doc["content"],
        "Нет полного текста главы",
    )
    check(
        isinstance(d.get("attachments"), list) and isinstance(d["name"], str),
        "Неизвестный формат главы",
    )
    return dict(
        content=deepcopy(doc),
        volume=str(d["volume"]),
        number=str(row["number"]),
        name=d["name"],
        branch_id=project.bid,
        bundle_id=None,
        attachments=attachments(d["attachments"]),
        pages=[],
        expired_type=0,
        manga_id=project.mid,
        publish_at=None,
        teams=teams(d),
    )


def attachments(items):
    return sorted(
        [dict(name=a["name"], extension=a["extension"]) for a in items],
        key=lambda a: a["name"],
    )


def canonical(doc):
    value = deepcopy(doc)

    def clean(node):
        if node.get("type") == "image" and not node.get("attrs", {}).get("description"):
            node.get("attrs", {}).pop("description", None)
        for k in ("attrs", "marks", "content"):
            if k in node and not node[k]:
                node.pop(k)
        for child in node.get("content", []):
            clean(child)

    clean(value["content"])
    value["attachments"] = attachments(value["attachments"])
    return value


class Denied(Exception):
    def __init__(self, body, headers):
        self.offer = (
            isinstance(body, dict)
            and isinstance(body.get("meta"), dict)
            and body["meta"].get("replacement_available") is True
        )
        self.limited = bool(headers.get("Retry-After")) or any(
            k in part
            for k in (
                "restriction",
                "retry_after",
                "blocked",
                "ban",
                "limit",
                "errors",
                "retryAfter",
            )
            for part in (body, body.get("meta") or {})
            if isinstance(part, dict)
        )
        super().__init__("Сайт отклонил изменение главы (403).")


class Stopped(Exception):
    pass


class TransportError(Exception):
    pass


def retry_seconds(headers):
    raw = str(headers.get("Retry-After", "")).strip()
    if raw.isdecimal() and len(raw) <= 12:
        return int(raw)
    try:
        until = parsedate_to_datetime(raw)
        if until.tzinfo:
            return max(0, math.ceil(until.timestamp() - time.time()))
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


class RateLimit(TransportError):
    def __init__(self, method, headers):
        self.after = retry_seconds(headers)
        self.remaining = str(headers.get("X-RateLimit-Remaining", ""))
        self.limit = str(headers.get("X-RateLimit-Limit", ""))
        diag = [f"HTTP 429 при {method}"]
        if self.after is not None:
            diag.append(f"Retry-After {self.after} с")
        if self.limit.isdecimal():
            diag.append("лимит " + self.limit[:12])
        if self.remaining.isdecimal():
            diag.append("остаток " + self.remaining[:12])
        super().__init__(" · ".join(diag))


class Client:
    def __init__(self, token="", pause=time.sleep):
        self.token = re.sub(r"^Bearer\s+", "", token.strip(), flags=re.I)
        self.pause = pause
        self.session = requests.Session()
        self.session.trust_env = False

    def request(self, method, path, **kwargs):
        check(path.startswith("/") and ".." not in path, "Некорректный адрес")
        headers = {
            "Accept": "application/json",
            "Referer": REF,
            "Cache-Control": "no-cache",
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if "files" in kwargs:
            headers["Site-Id"] = "3"
        for i in range(4):
            try:
                res = self.session.request(
                    method,
                    BASE + path,
                    headers=headers,
                    allow_redirects=False,
                    timeout=(10, 45),
                    **kwargs,
                )
            except requests.RequestException:
                if method == "GET" and i < 3:
                    self.pause(2**i)
                    continue
                raise TransportError(
                    "Нет ответа сервера. Проверьте интернет."
                ) from None
            if res.status_code == 429:
                limit = RateLimit(
                    "POST replacement"
                    if method == "POST" and path.endswith("/replacement")
                    else method,
                    res.headers,
                )
                if method == "GET" and i < 3 and (limit.after or 0) <= 300:
                    self.pause(
                        max(5 * 2**i, limit.after if limit.after is not None else 60)
                    )
                    continue
                raise limit
            if (
                method == "GET"
                and res.status_code in (408, 500, 502, 503, 504)
                and i < 3
            ):
                wait = res.headers.get("Retry-After", "")
                if wait and (not wait.isdecimal() or int(wait) > 120):
                    raise TransportError(
                        "Сервер просит подождать. Возобновите очередь позже."
                    )
                self.pause(max(2**i, int(wait or "0")))
                continue
            try:
                body = res.json()
            except ValueError:
                body = {}
            if method == "PUT" and res.status_code == 403:
                raise Denied(body, res.headers)
            if res.status_code != 200:
                raise TransportError(
                    f"HTTP {res.status_code} при {method}. Проверьте доступ и лимиты."
                )
            if not isinstance(body, dict) or "data" not in body or body.get("errors"):
                raise TransportError("Неожиданный ответ RanobeLib.")
            return body["data"]

    def branches(self, p):
        return self.request("GET", f"/branches/{p.mid}")

    def chapters(self, p):
        return match(p, self.request("GET", f"/manga/{p.slug}/chapters"))

    def read(self, p, row):
        d = self.request("GET", p.read(row))
        return snapshot(p, row, d), d["attachments"]

    def upload(self, filename, raw):
        ext = filename.rsplit(".", 1)[-1].lower()
        check(
            ext in ("jpg", "jpeg", "png", "gif", "webp"),
            "Формат арта не поддерживается сайтом",
        )
        d = self.request(
            "POST",
            "/upload/image",
            files={
                "content[]": (
                    filename,
                    raw,
                    mimetypes.guess_type(filename)[0] or "image/jpeg",
                )
            },
        )
        a = d[0] if isinstance(d, list) and d else d
        check(
            isinstance(a, dict)
            and re.fullmatch("[A-Za-z0-9_-]+", a.get("name", ""))
            and a.get("extension") in ("jpg", "jpeg", "png", "gif", "webp"),
            "Загрузка арта не подтверждена",
        )
        return attachments([a])[0]

    def write(self, row, data):
        d = self.request("PUT", f"/chapters/{int(row['id'])}", json=data)
        check(
            all(
                str(d.get(k)) == str(row[k])
                for k in ("id", "number", "volume", "manga_id", "branch_id")
            ),
            "Не подтверждён ID записанной главы.",
        )

    def submit(self, row, data):
        d = self.request(
            "POST",
            f"/chapters/{int(row['id'])}/replacement",
            json={k: data[k] for k in ("name", "content", "attachments")},
        )
        check(
            isinstance(d, dict) and (d.get("toast") or {}).get("type") == "success",
            "Заявка не подтверждена",
        )

    def image(self, a):
        u = urlsplit(a.get("originalUrl") or a.get("url") or "")
        check(not u.scheme or u.scheme == "https", "Неверная ссылка на арт")
        host = u.netloc or "cover.cdnlibs.org"
        check(
            re.fullmatch(r"[a-z0-9-]+\.cdnlibs\.org", host)
            and re.fullmatch(r"/uploads/[\w./-]+", u.path)
            and ".." not in u.path,
            "Неизвестный источник изображения",
        )
        try:
            with self.session.get(
                "https://" + host + u.path,
                headers={"Referer": REF},
                timeout=(10, 25),
                allow_redirects=False,
                stream=True,
            ) as resp:
                check(resp.status_code == 200, "Арт недоступен на сервере")
                raw = bytearray()
                for part in resp.iter_content(65536):
                    raw.extend(part)
                    check(len(raw) < 40_000_000, "Слишком большой арт")
                return bytes(raw)
        except requests.RequestException:
            raise TransportError("Не удалось скачать иллюстрацию") from None
