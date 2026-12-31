"""Offline, streaming EPUB preparation. No GUI dependencies."""

import os
import posixpath
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from lxml import etree, html

from novel_translator import terms
from novel_translator.terms import (
    GlossaryIndex,
    build_package,
    clean_title,
    find_previous_translation,
    is_ad_paragraph,
    normalize_ws,
    parse_glossary,
    read_txt_flexibly,
    take_last_words,
)
from novel_translator.writer import write_headers, xhtml_page


class Cancelled(Exception):
    pass


def check(stop):
    if stop():
        raise Cancelled()


def read(z, member):
    if z.getinfo(member).file_size > 64 * 1024 * 1024:
        raise ValueError(f"Слишком большой раздел EPUB — {member}.")
    return z.read(member)


def xml(z, member):
    return etree.fromstring(
        read(z, member), etree.XMLParser(resolve_entities=False, no_network=True)
    )


def sources(z, default):
    names = z.namelist()
    opf = next((x for x in names if x.lower().endswith(".opf")), None)
    if "META-INF/container.xml" in names:
        opf = xml(z, "META-INF/container.xml").find(".//{*}rootfile").get("full-path")
    if not opf:
        return default, sorted(
            n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))
        )
    root = xml(z, opf)
    title = root.findtext(".//{*}title") or default
    manifest = {i.get("id"): i for i in root.findall(".//{*}manifest/{*}item")}
    paths = []
    for ref in root.findall(".//{*}spine/{*}itemref"):
        i = manifest.get(ref.get("idref"))
        if i is None:
            raise ValueError(f"В EPUB не найден раздел {ref.get('idref')}.")
        if "nav" in i.get("properties", "").split() or i.get("media-type") not in (
            "application/xhtml+xml",
            "text/html",
        ):
            continue
        path = unquote(i.get("href").split("#")[0])
        paths.append(
            posixpath.normpath(posixpath.join(posixpath.dirname(opf), path)).lstrip("/")
        )
    return title.strip(), paths


FILE_NUMBER = re.compile(
    r"^(?:(?:chapter|ch|c)[_ -]?)?(\d{1,7})(?:[_ -].*)?$", re.IGNORECASE
)
HEADING = re.compile(
    r"^(?:第\s*(\d+)\s*[章回節节]|(?:глава|chapter)\s*(\d+)\b)", re.IGNORECASE
)
AUX = re.compile(
    r"^(?:toc|ncx|titlepage|title|nav|cover|contents|copyright|index|about|colophon|frontmatter|info|annotation|front)(?:[-_]\d+)?$",
    re.IGNORECASE,
)
BLOCKS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "br",
    "li",
    "section",
    "div",
    "hr",
    "article",
    "blockquote",
    "tr",
    "pre",
    "center",
}
SKIP = {"head", "script", "style", "nav", "noscript", "rt", "rp", "svg"}


def parse(raw):
    encoding_order = ("utf-8-sig", "gb18030", "big5")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding_order = ("utf-16",)
    elif re.search(
        rb"(?:encoding|charset)\s*=\s*[\x22\x27]?big5", raw[:512], re.IGNORECASE
    ):
        encoding_order = ("big5", "utf-8-sig", "gb18030")
    for enc in encoding_order:
        try:
            s = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("Не удалось определить кодировку текста.")
    s = re.sub(r"^\s*<\?xml[^>]+\?>", "", s, count=1)
    root = html.fromstring(
        s.encode("utf8"), parser=html.HTMLParser(encoding="utf-8", no_network=True)
    )
    lines = []
    buf = []

    def flush():
        t = normalize_ws("".join(buf))
        buf.clear()
        if t:
            lines.append(t)

    def walk(el):
        if not isinstance(el.tag, str):
            return
        tag = el.tag.split(":")[-1]
        if tag in SKIP or "hidden" in el.attrib:
            return
        if tag in BLOCKS:
            flush()
        if el.text:
            buf.append(el.text)
        for sub in el:
            walk(sub)
            if sub.tail:
                buf.append(sub.tail)
        if tag in BLOCKS:
            flush()

    walk(root)
    heading = next(
        (
            x.text_content().strip()
            for x in root.iter("h1", "h2", "h3", "h4")
            if x.text_content().strip()
        ),
        "",
    )
    if (
        not heading
        and lines
        and (
            HEADING.match(lines[0])
            or re.match(r"^第[零〇一二三四五六七八九十百千万两\d]+章", lines[0])
        )
        and len(lines[0]) < 130
    ):
        heading = lines[0]
    # A heading is often repeated in the first paragraph. Never strip later mentions.
    for _ in range(2):
        if heading and lines and normalize_ws(heading) == lines[0]:
            lines.pop(0)
        else:
            break
    return heading, lines


@dataclass(frozen=True)
class Book:
    path: Path
    title: str
    files: dict
    stamp: tuple
    by_order: bool = False


def stamp(path):
    s = path.stat()
    return s.st_size, s.st_mtime_ns


def inspect(path, stop=lambda: False):
    path = Path(path).resolve()
    signature = stamp(path)
    try:
        with ZipFile(path) as z:
            title, items = sources(z, path.stem)
            chapters = []
            for item in items:
                check(stop)
                stem = Path(item).stem
                if AUX.fullmatch(stem):
                    continue
                m = FILE_NUMBER.match(stem)
                number = int(m[1]) if m else None
                if item not in z.NameToInfo:
                    raise ValueError(f"В книге отсутствует файл {item}.")
                if not m or stem.lower().startswith("c"):
                    h, lines = parse(read(z, item))
                    hm = HEADING.match(h)
                    if hm:
                        number = int(hm[1] or hm[2])
                    if not lines and not h and not m:
                        continue
                chapters.append((number, item))
    except (BadZipFile, KeyError, AttributeError, etree.Error) as e:
        raise ValueError(
            f"Не удалось прочитать структуру EPUB. Проверьте книгу. {e}"
        ) from e
    if not chapters:
        raise ValueError("В книге не найдены текстовые главы.")
    by_order = all(n is None for n, _ in chapters)
    files = {}
    for pos, (n, item) in enumerate(chapters, 1):
        if by_order:
            n = pos
        if n is None:
            raise ValueError(
                f"Не удалось определить номер раздела {item}. Проверьте нумерацию EPUB."
            )
        if n in files:
            raise ValueError(
                f"Две главы с номером {n} — {files[n]} и {item}. Объедините части перед сборкой."
            )
        files[n] = item
    return Book(path, title, dict(sorted(files.items())), signature, by_order)


@dataclass(frozen=True)
class Options:
    notes: bool = True
    compact: bool = True
    skip: bool = True
    ads: bool = True
    story: str = ""
    previous: str = ""
    words: int = 800
    clean: bool = False
    txt: bool = False


@dataclass(frozen=True)
class Project:
    book: Book
    prompt: str
    glossary: str
    start: int
    end: int
    folder: Path
    opts: Options = Options()

    def numbers(self):
        if stamp(self.book.path) != self.book.stamp:
            raise ValueError("Исходный EPUB изменился. Откройте его заново.")
        if self.end < self.start:
            raise ValueError("Последняя глава должна быть не меньше первой.")
        nums = [k for k in self.book.files if self.start <= k <= self.end]
        if len(nums) != self.end - self.start + 1:
            missing = []
            for n in range(self.start, self.end + 1):
                if n not in self.book.files:
                    missing.append(str(n))
                    if len(missing) == 10:
                        break
            raise ValueError(
                "В выбранном диапазоне нет глав "
                + ", ".join(missing)
                + ". Уточните диапазон."
            )
        return nums

    def filename(self):
        stem = self.book.path.stem[:100].rstrip(" .")
        tag = "Оригинал" if self.opts.clean else "Для перевода"
        span = str(self.start) if self.start == self.end else f"{self.start}–{self.end}"
        return f"{stem} — {tag} {span}." + ("txt" if self.opts.txt else "epub")


@dataclass
class Page:
    text: str
    body: str
    title: str
    matches: list
    details: dict
    previous: str


class Composer:
    def __init__(self, p):
        self.p = p
        self.o = p.opts
        if self.o.clean:
            return
        if not p.prompt.strip():
            raise ValueError("Добавьте промпт для перевода.")
        self.index = GlossaryIndex(parse_glossary(p.glossary))
        self.story = read_txt_flexibly(self.o.story) if self.o.story else ""
        if self.o.previous and not Path(self.o.previous).is_dir():
            raise ValueError("Папка с предыдущими переводами не найдена.")

    def page(self, z, n):
        o = self.o
        h, lines = parse(read(z, self.p.book.files[n]))
        if o.ads:
            lines = [s for s in lines if not is_ad_paragraph(s)]
        body = "\n\n".join(lines)
        if (
            "ЛОКАЛЬНЫЙ ГЛОССАРИЙ ДЛЯ ЭТОЙ ГЛАВЫ" in body
            and "КИТАЙСКИЙ ОРИГИНАЛ" in body
        ):
            raise ValueError(
                "Эта книга уже содержит промпт и глоссарий. Выберите китайский оригинал."
            )
        if not body:
            raise ValueError("Глава пуста после очистки.")
        if HEADING.match(h):
            h = HEADING.sub("", h).strip(" ：:-—.")
            title = f"第{n}章" + (
                " " + terms.PART_SUFFIX_RE.sub("", h).strip() if h else ""
            )
        else:
            title = clean_title(h, n)
        if o.clean:
            return Page(f"{title}\n\n{body}\n", body, title, [], {}, "")
        matches, details = self.index.select(body, title, n, o.skip, o.compact)
        prev = find_previous_translation(o.previous, n) if o.previous else None
        context = take_last_words(read_txt_flexibly(prev), o.words) if prev else ""
        text = build_package(
            self.p.prompt, title, body, matches, o.notes, self.story, context, n - 1
        )
        return Page(text, body, title, matches, details, prev.name if prev else "")


def preview(p, n):
    if stamp(p.book.path) != p.book.stamp or n not in p.book.files:
        raise ValueError("Глава не найдена или исходный EPUB изменился.")
    with ZipFile(p.book.path) as z:
        return Composer(p).page(z, n)


def publish(tmp, dest):
    i = 1
    while True:
        path = dest if i == 1 else dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        try:
            # Windows rename never replaces an existing path.
            if os.name == "nt":
                os.rename(tmp, path)
            else:
                os.link(tmp, path)
            return path
        except FileExistsError:
            i += 1


@dataclass
class Result:
    path: Path
    count: int
    hits: int
    empty: int
    previous: int
    ambiguous: int


def build(p, progress=lambda i, total, n: None, stop=lambda: False):
    numbers = p.numbers()
    check(stop)
    composer = Composer(p)
    p.folder.mkdir(parents=True, exist_ok=True)
    total = len(numbers)
    dest = p.folder / p.filename()
    tmp = None
    hits = empty = prev = ambiguous = 0
    try:
        with tempfile.NamedTemporaryFile(
            dir=p.folder, suffix=".part", delete=False
        ) as f:
            tmp = Path(f.name)
        with (
            ZipFile(p.book.path) as src,
            (
                tmp.open("w", encoding="utf-8-sig")
                if p.opts.txt
                else ZipFile(tmp, "w", ZIP_DEFLATED, compresslevel=5)
            ) as out,
        ):
            if p.opts.txt:
                out.write(
                    p.book.title
                    + "\n\nОГЛАВЛЕНИЕ\n"
                    + "\n".join(f"Глава {n}" for n in numbers)
                    + "\n\n"
                )
            else:
                write_headers(out, numbers, f"{p.book.title} — главы {p.start}–{p.end}")
            for i, n in enumerate(numbers, 1):
                check(stop)
                try:
                    page = composer.page(src, n)
                except Exception as e:
                    raise ValueError(f"Глава {n} ({p.book.files[n]}). {e}") from e
                hits += len(page.matches)
                empty += int(not page.matches)
                prev += int(bool(page.previous))
                ambiguous += len(page.details.get("ambiguous_forms_skipped", []))
                if p.opts.txt:
                    out.write(
                        f"===== НАЧАЛО ГЛАВЫ {n} =====\n\n{page.text}\n===== КОНЕЦ ГЛАВЫ {n} =====\n\n"
                    )
                else:
                    out.writestr(
                        f"OEBPS/chapter_{n:04d}.xhtml", xhtml_page(n, page.text)
                    )
                progress(i, total, n)
        check(stop)
        if stamp(p.book.path) != p.book.stamp:
            raise ValueError("Книга изменилась во время сборки.")
        return Result(publish(tmp, dest), total, hits, empty, prev, ambiguous)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def package_text(path, n):
    if path.suffix.lower() != ".epub":
        return read_txt_flexibly(path)
    with ZipFile(path) as z:
        name = f"OEBPS/chapter_{n:04d}.xhtml"
        if name not in z.namelist():
            raise ValueError(
                f"В этом EPUB нет пакета главы {n}. Выберите книгу из сборщика."
            )
        pre = xml(z, name).find(".//{*}pre")
        if pre is None:
            raise ValueError("В этой главе не найден пакет для перевода.")
        return "".join(pre.itertext())
