"""Read the OPF spine and preserve EPUB paragraph and art order."""

import hashlib
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def check(ok, why):
    if not ok:
        raise ValueError(why)


def norm(s):
    return " ".join(s.split())


def text(el):
    return re.sub(r"\s*\n\s*", " ", "".join(el.itertext())).strip()


def tag(el):
    return el.tag.split("}")[-1].lower()


def link(base, s):
    return posixpath.normpath(
        posixpath.join(posixpath.dirname(base), unquote(s.split("#")[0]))
    )


def sha(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@dataclass
class Chapter:
    name: str
    lines: list
    art: list
    breaks: list = field(default_factory=list)
    rich: dict = field(default_factory=dict)


def inline_style(el, plain):
    # Apply supported emphasis only when its text equals the parsed paragraph.
    chunks = []

    def visit(node, marks):
        fmt = {"b": "bold", "strong": "bold", "i": "italic", "em": "italic"}.get(
            tag(node)
        )
        if fmt and fmt not in marks:
            marks = marks + [fmt]
        if node.text:
            chunks.append([node.text, marks])
        for child in node:
            visit(child, marks)
            if child.tail:
                chunks.append([child.tail, marks])

    visit(el, [])
    if not chunks or not any(m for _, m in chunks):
        return None
    while chunks and not chunks[0][0].strip():
        chunks.pop(0)
    while chunks and not chunks[-1][0].strip():
        chunks.pop()
    if not chunks:
        return None
    chunks[0][0] = chunks[0][0].lstrip()
    chunks[-1][0] = chunks[-1][0].rstrip()
    if "".join(x[0] for x in chunks) != plain:
        return None
    return [
        dict(
            type="text",
            text=t,
            **({"marks": [{"type": m} for m in marks]} if marks else {}),
        )
        for t, marks in chunks
        if t
    ]


def parse_body(body, member, names, title_el):
    parents = {c: p for p in body.iter() for c in p}
    skips = set()
    images = {}
    for el in body.iter():
        if tag(el) not in ("img", "image"):
            continue
        ref = (
            el.get("src")
            or el.get("href")
            or el.get("{http://www.w3.org/1999/xlink}href", "")
        )
        src = link(member, ref)
        check(src in names, f"{member} — не найден арт {ref[:90]}")
        box = parents.get(el)
        if box is not None and tag(box) == "p" and not text(box):
            box = parents.get(box)
        caption = ""
        if box is not None and tag(box) in ("div", "figure"):
            caps = [
                i
                for i in box
                if tag(i) in ("p", "figcaption")
                and text(i)
                and not any(tag(j) in ("img", "image") for j in i.iter())
            ]
            if len(caps) == 1 and (
                tag(box) == "figure"
                or len(box) <= 3
                or "illustration" in box.get("class", "")
            ):
                caption = text(caps[0])
                skips.add(caps[0])
        images[el] = (src, caption, el.get("alt", ""))
    lines = []
    art = []
    breaks = []
    rich = {}
    for el in body.iter():
        if el is title_el or el in skips:
            continue
        if el in images:
            src, caption, alt = images[el]
            art.append(dict(pos=len(lines), src=src, alt=alt, caption=caption))
        elif tag(el) == "hr":
            breaks.append(len(lines))
        elif tag(el) == "p":
            s = text(el)
            if len(el):
                spans = inline_style(el, s)
                if spans:
                    rich[len(lines)] = spans
            lines.append(s)
        elif tag(el) == "pre" and not lines:
            raw = "".join(el.itertext())
            if (
                "ЛОКАЛЬНЫЙ ГЛОССАРИЙ ДЛЯ ЭТОЙ ГЛАВЫ" in raw
                and "КИТАЙСКИЙ ОРИГИНАЛ" in raw
            ):
                raise ValueError(
                    "Это задание для ИИ из сборщика. Выберите EPUB с готовым переводом."
                )
            for s in raw.splitlines():
                s = norm(s)
                if s == "КИТАЙСКИЙ ОРИГИНАЛ":
                    break
                if s and not re.fullmatch("=+", s):
                    lines.append(s)
    return lines, art, breaks, rich


class Book(dict):
    def __init__(self, path):
        super().__init__()
        self.path = Path(path).resolve()
        self.signature = self.stamp()
        self.digest = filehash(self.path)
        self.skipped = []
        self.cover = b""
        self.identifier = ""
        with ZipFile(self.path) as z:
            names = set(z.namelist())
            check(
                len(names) == len(z.infolist())
                and sum(i.file_size for i in z.infolist()) < 2_000_000_000,
                "Слишком большой или неоднозначный архив EPUB",
            )

            def xml(key):
                raw = z.read(key)
                check(
                    len(raw) < 32_000_000 and b"<!ENTITY" not in raw,
                    "Не поддерживается структура XML",
                )
                return ET.fromstring(raw)

            op = xml("META-INF/container.xml").find(".//{*}rootfile").get("full-path")
            package = xml(op)
            self.title = package.findtext(".//{*}title") or self.path.stem
            self.identifier = package.findtext(".//{*}identifier") or ""
            manifest = {
                i.get("id"): link(op, i.get("href"))
                for i in package.findall(".//{*}manifest/{*}item")
            }
            for key, src in manifest.items():
                if (
                    ("cover" in key.lower() or "cover" in src.lower())
                    and src.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                    and src in names
                ):
                    self.cover = z.read(src)
                    break
            for ref in package.findall(".//{*}spine/{*}itemref"):
                member = manifest[ref.get("idref")]
                doc = xml(member)
                body = doc.find(".//{*}body")
                if body is None:
                    self.skipped.append(member)
                    continue
                h = body.find(".//{*}h1")
                if h is None:
                    h = body.find(".//{*}p")
                title = text(h) if h is not None else ""
                m = re.match(r"Глава\s+(\d+)(?!\d|[.,]\d)", title, re.I)
                if not m:
                    self.skipped.append(member)
                    continue
                n = int(m[1])
                check(n not in self, f"В EPUB две главы с номером {n}. Разделите тома.")
                lines, art, breaks, rich = parse_body(body, member, names, h)
                check(any(lines), f"Не удалось прочитать текст главы {n}")
                self[n] = Chapter(
                    re.sub(r"^\s*Глава\s+\d+\s*[.:\-–—]?\s*", "", title, flags=re.I),
                    lines,
                    art,
                    breaks,
                    rich,
                )
        check(self, "В EPUB нет глав с заголовком «Глава N»")

    def stamp(self):
        st = self.path.stat()
        return (st.st_size, st.st_mtime_ns)

    def bytes(self, key):
        check(self.signature == self.stamp(), "EPUB изменился, откройте его заново.")
        with ZipFile(self.path) as z:
            return z.read(key)

    def verify(self):
        check(
            filehash(self.path) == self.digest,
            "Файл EPUB изменился. Откройте его и выполните сверку заново.",
        )
