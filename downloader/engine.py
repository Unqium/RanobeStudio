from downloader.network import check, Cancel, Fatal, GATE, validate_rows
from downloader.content import render, convert, esc, plain, fingerprint, TextCheck
from downloader.exporter import publish
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import threading
from tempfile import SpooledTemporaryFile
import sqlite3, json, time, zlib, re, uuid, os
from contextlib import contextmanager

HOME = Path(
    os.environ.get(
        "RLD_HOME",
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RanobeLibDownloader2",
    )
)
DEFAULT = dict(
    folder=str(Path.home() / "Downloads"),
    format="EPUB",
    style=0,
    cover=True,
    images=True,
    quality=0,
    group=True,
    slow=False,
    keep=True,
    translator=False,
)


def dump(x):
    return json.dumps(x, ensure_ascii=False)


def key(m, r):
    if "candidates" in r:
        ids = ",".join(sorted(map(str, r["candidates"])))
        return f"{m['id']}/{r['b']}/slot/{r['v']}/{r['n']}/{ids}"
    return f"{m['id']}/{r['b']}/{r['id']}"


def header(r, d):
    return "Глава " + r["n"] + (" — " + d["name"] if d["name"] else "")


class _Handle:
    """One connection per worker, cleaned up with its thread-local storage."""

    def __init__(self, path):
        self.conn = sqlite3.connect(path, timeout=20, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA synchronous=NORMAL")

    def __del__(self):
        if hasattr(self, "conn"):
            self.conn.close()


class Store:
    def __init__(self, home=HOME):
        home.mkdir(parents=True, exist_ok=True)
        self.local = threading.local()
        self.path = home / "library.db"
        with self.db() as c:
            c.executescript("""PRAGMA journal_mode=WAL;
   CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,stamp TEXT,title TEXT,state TEXT,total INT,done INT,path TEXT,note TEXT,body TEXT);
   CREATE TABLE IF NOT EXISTS chapters(k TEXT PRIMARY KEY,body BLOB,stamp TEXT);
   CREATE TABLE IF NOT EXISTS images(k TEXT PRIMARY KEY,raw BLOB);
   CREATE TABLE IF NOT EXISTS prefs(body TEXT);""")

    @contextmanager
    def db(self):
        if not hasattr(self.local, "handle"):
            self.local.handle = _Handle(self.path)
        with self.local.handle.conn as c:
            yield c

    def options(self, opt=None):
        with self.db() as c:
            if opt is not None:
                c.execute("DELETE FROM prefs")
                c.execute("INSERT INTO prefs VALUES (?)", (dump(opt),))
            x = c.execute("SELECT * FROM prefs").fetchone()
            return DEFAULT | json.loads(x[0]) if x else DEFAULT.copy()

    def new(self, m, rows, opts, filename="", refresh=False, partial=False):
        uid = uuid.uuid4().hex
        body = dict(
            meta=m,
            rows=rows,
            opts=opts,
            filename=filename,
            refresh=refresh,
            partial=partial,
        )
        with self.db() as c:
            c.execute(
                "INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    uid,
                    time.strftime("%d.%m.%Y %H:%M"),
                    m["title"],
                    "В очереди",
                    len(rows),
                    0,
                    "",
                    "",
                    dump(body),
                ),
            )
        return uid

    def jobs(self):
        with self.db() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT id,stamp,title,state,total,done,path,note,json_extract(body,'$.meta.cover') as cover FROM jobs ORDER BY rowid DESC"
                )
            ]

    def get(self, uid):
        with self.db() as c:
            return json.loads(
                c.execute("SELECT body FROM jobs WHERE id=?", (uid,)).fetchone()[0]
            )

    def status(self, uid, state, n, note="", path=""):
        with self.db() as c:
            c.execute(
                "UPDATE jobs SET state=?,done=?,note=?,path=? WHERE id=?",
                (state, n, note, path, uid),
            )

    def cached(self, m, b):
        with self.db() as c:
            return {
                r[0]: r[1]
                for r in c.execute(
                    "SELECT k,stamp FROM chapters WHERE k LIKE ?",
                    (str(m["id"]) + "/" + b + "/%",),
                )
            }

    def doc(self, k):
        with self.db() as c:
            row = c.execute("SELECT body FROM chapters WHERE k=?", (k,)).fetchone()
            return json.loads(zlib.decompress(row[0])) if row else None

    def save(self, k, doc, uid):
        data = zlib.compress(dump(doc).encode(), 1)
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO chapters VALUES(?,?,?)", (k, data, uid))

    def image(self, k, data=None):
        with self.db() as c:
            if data is not None:
                c.execute("INSERT OR REPLACE INTO images VALUES(?,?)", (k, data))
            row = c.execute("SELECT raw FROM images WHERE k=?", (k,)).fetchone()
            return row[0] if row else None

    def clear(self):
        with self.db() as c:
            c.executescript("DELETE FROM chapters; DELETE FROM images; VACUUM;")

    def gallery(self, job):
        seen = set()
        for r in job["rows"]:
            d = self.doc(key(job["meta"], r))
            if not d:
                continue
            for k in render(d)[1]:
                if k not in seen:
                    seen.add(k)
                    raw = self.image(k)
                    if raw:
                        yield r["n"], raw


def run(db, uid, api, emit):
    with SpooledTemporaryFile(max_size=16 * 1024 * 1024) as spool:
        return _assemble(db, uid, api, emit, spool)


def _assemble(db, uid, api, emit, spool):
    # Only the coordinator writes the spool. Page order comes from the catalogue.
    def save_bytes(data):
        offset = spool.tell()
        spool.write(data)
        return offset, len(data)

    def load_bytes(span):
        spool.seek(span[0])
        return spool.read(span[1])

    job = db.get(uid)
    m, rows, o = job["meta"], job["rows"], job["opts"]
    ctrl = api.control
    total = len(rows)
    cached = db.cached(m, rows[0]["b"])
    partial = job["partial"]
    needed = (
        sum(
            k not in cached or (job["refresh"] and cached[k] != uid)
            for k in (key(m, r) for r in rows)
        )
        if not partial
        else 0
    )
    # Short jobs can finish within one quota. Pace long jobs to avoid long idle gaps.
    api.fast = needed <= GATE.limit
    pictures = o["images"] and o["format"] != "TXT"
    start = time.monotonic()
    valid = {}
    processed = {}
    assets = {}
    links = {}
    issues = []
    text_check = TextCheck()
    downloaded = 0
    done = 0
    last = 0

    def report(stage, force=False):
        nonlocal last
        now = time.monotonic()
        if force or now - last > 0.16:
            rate = downloaded * 60 / max(0.01, now - start)
            emit(
                done,
                total,
                stage,
                rate,
                len(issues),
                getattr(api, "received", 0) / 1048576 / max(0.01, now - start),
            )
            if force or done % 20 == 0:
                db.status(uid, "Загрузка", done)
            last = now

    def picture(k, url):
        ctrl.wait()
        raw = db.image(k)
        if not raw:
            check(not partial, "Нет иллюстрации в кэше.")
            raw = api.request(url, image=True)
            data, ext = convert(raw, o["quality"])
            db.image(k, raw)
        else:
            data, ext = convert(raw, o["quality"])
        return fingerprint(data) + "." + ext, data

    def text(r):
        ctrl.wait()
        k = key(m, r)
        d = (
            db.doc(k)
            if k in cached and (not job["refresh"] or cached[k] == uid or partial)
            else None
        )
        fresh = d is None
        if fresh:
            check(not partial, "Нет в кэше.")
            d = api.chapter(m, r)
        body, media = render(d, pictures)
        if o["style"] == 2:
            check(
                re.fullmatch(r"\d+", r["n"]) and plain(body),
                "Нужен целый номер и текст для Editor.",
            )
        if fresh:
            db.save(k, d, uid)
        return media, fresh, header(r, d), body.encode("utf8")

    def read(k):
        return load_bytes(processed[k])

    def chapters():
        for r in rows:
            if (r["v"], r["n"]) not in valid:
                continue
            ctrl.wait()
            title, media, span = valid[(r["v"], r["n"])]
            body = load_bytes(span).decode("utf8")
            text_check.add(r, body)
            for k in media:
                path = assets.get(links.get(k, k))
                if path:
                    body = body.replace('src="assets/' + k + '"', 'src="' + path + '"')
                else:
                    body = re.sub(
                        '<figure><img src="assets/' + k + '".*?</figure>',
                        "<p>[Иллюстрация недоступна]</p>",
                        body,
                        flags=re.S,
                    )
            if o["translator"] and o["style"] != 2:
                body += '<p class="right">' + esc(m["team"]) + "</p>"
            yield r["v"], title, body

    report("Подготовка", True)
    try:
        # Also validate jobs resumed from an earlier version of the library.
        validate_rows(rows)
        if o["style"] == 2:
            check(
                len({r["n"].lstrip("0") for r in rows}) == total,
                "Для Editor выберите том с уникальными номерами.",
            )
        tasks = {}
        queued = set()
        known = {}
        it = iter(rows)
        with (
            ThreadPoolExecutor(1 if o["slow"] else 6) as texts,
            ThreadPoolExecutor(1 if o["slow"] else 3) as images,
        ):

            def art(k, url, source):
                if k in queued:
                    return
                queued.add(k)

                tasks[images.submit(picture, links.get(k, k), url)] = (None, k, source)

            if o["cover"] and m.get("cover") and o["format"] != "TXT":
                coverkey = fingerprint(m["cover"].encode())
                tasks[images.submit(picture, coverkey, m["cover"])] = (
                    None,
                    "cover",
                    "Обложка",
                )

            def feed():
                r = next(it, None)
                if r:
                    tasks[texts.submit(text, r)] = (
                        r,
                        None,
                        "Том " + r["v"] + ", глава " + r["n"],
                    )

            for _ in range(8):
                feed()
            while tasks:
                ctrl.wait()
                finished, _ = wait(tasks, timeout=0.25, return_when=FIRST_COMPLETED)
                for f in finished:
                    r, k, label = tasks.pop(f)
                    try:
                        result = f.result()
                        if r:
                            media, fresh, title, body = result
                            downloaded += int(fresh)
                            valid[(r["v"], r["n"])] = (
                                title,
                                tuple(media),
                                save_bytes(body),
                            )
                            for h, url in media.items():
                                art(h, url, label + " · арт")
                        else:
                            result, data = result
                            if k == "cover" or result not in known:
                                processed[k] = save_bytes(data)
                            if k == "cover":
                                assets[k] = "assets/cover." + result.split(".")[-1]
                            elif result in known:
                                links[k] = known[result]
                            else:
                                known[result] = k
                                assets[k] = "assets/" + result
                    except (Cancel, Fatal):
                        ctrl.stop.set()
                        raise
                    except (ValueError, OSError, KeyError, TypeError) as e:
                        if isinstance(e, OSError) and e.errno is not None:
                            ctrl.stop.set()
                            raise
                        issues.append(label + " — " + str(e))
                    if r:
                        done += 1
                        feed()
                    report("Скачивание глав" if done < total else "Иллюстрации")
        ctrl.wait()
        if issues and not partial:
            db.status(uid, "Проверить", len(valid), "\n".join(issues))
            return
        check(valid, "Нет сохранённых глав.")
        report("Собираю " + o["format"], True)
        path = publish(job, chapters, assets, read, ctrl, bool(issues))
        db.status(
            uid,
            "Неполная" if issues else "Готово",
            len(valid),
            "\n".join(issues + text_check.notes),
            path,
        )
        if not o["keep"] and not issues:
            with db.db() as c:
                c.execute("DELETE FROM chapters WHERE stamp=?", (uid,))
    except Cancel:
        db.status(uid, "Остановлено", len(valid), "\n".join(issues))
    except Exception as e:
        db.status(uid, "Ошибка", len(valid), str(e))
