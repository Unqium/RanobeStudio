"""Import chapter files and produce the chapter document used by Uploader 2.3."""

import html
import re
from dataclasses import dataclass, field
from uuid import uuid4
from zipfile import ZipFile

from editor.book import check, link, norm, tag
from lxml import etree as ET

NUM = r"[0-9]+(?:[.,][0-9]+)?"
PREFIX = r"(?:глава|chapter|chap\.?|ch\.?)\s*[-–—:#№]*\s*"
FORMATS = (".txt", ".md", ".docx", ".epub")


def number(value):
    s = str(value).strip().replace(",", ".")
    check(
        re.fullmatch(NUM, s) and len(s) <= 24,
        "Введите номер главы, например 12 или 12.5.",
    )
    a, _, b = s.partition(".")
    return (str(int(a)) + "." + b.rstrip("0")).rstrip(".")


@dataclass
class Chapter:
    num: str
    title: str
    body: str
    source: str = "Вручную"
    status: str = "pending"
    error: str = ""
    date: str = ""
    remote: str = ""
    selected: bool = True
    uid: str = field(default_factory=lambda: uuid4().hex)
    images: int = 0


def clean(ch):
    title = norm(ch.title)
    suffix = r"\s*(?:[.。:：\-–—]\s*)?"
    name = re.sub("^" + PREFIX + NUM + suffix, "", title, flags=re.IGNORECASE)
    if name == title:
        name = re.sub(
            r"^0*" + re.escape(ch.num).replace(r"\.", "[.,]") + r"(?!\d)" + suffix,
            "",
            title,
        )
    ch.title = name.strip() or title
    ch.body = ch.body.replace("\r\n", "\n").replace("\r", "\n").strip()
    first, _, rest = ch.body.partition("\n")
    head = re.match(r"^#{1,6}\s+(.+)", first)

    def key(s):
        return re.sub(r"[\W_]+", "", html.unescape(s).casefold().replace("ё", "е"))

    line = head[1] if head else first
    m = re.match(PREFIX + f"({NUM})", line, re.IGNORECASE)
    if rest.strip() and (
        (m and number(m[1]) == ch.num)
        or (head and key(line) in (key(title), key(ch.title)))
    ):
        ch.body = rest.strip()
    return ch


def xml(z, member, xhtml=False):
    check(z.getinfo(member).file_size < 32_000_000, "Слишком большой раздел " + member)
    data = z.read(member)
    check(b"<!ENTITY" not in data, "Объявления сущностей XML не поддерживаются.")
    if xhtml:
        data = data.replace(b"&nbsp;", b"&#160;")
    try:
        return ET.fromstring(
            data,
            ET.XMLParser(
                no_network=True,
                resolve_entities=False,
                remove_comments=True,
                remove_pis=True,
            ),
        )
    except ET.XMLSyntaxError:
        if not xhtml:
            raise
        return ET.fromstring(
            data,
            ET.HTMLParser(
                no_network=True, remove_comments=True, remove_pis=True, encoding="utf-8"
            ),
        )


def markdown(body):
    parts = []

    def inline(el):
        t = tag(el)
        if t == "br":
            return "\n"
        if t in ("img", "image"):
            return el.get("alt", "")
        if t in ("script", "style"):
            return ""
        s = (el.text or "") + "".join(inline(c) + (c.tail or "") for c in el)
        mark = {
            "strong": "**",
            "b": "**",
            "i": "*",
            "em": "*",
            "s": "~~",
            "strike": "~~",
            "del": "~~",
        }.get(t)
        if mark and s.strip():
            return mark + s.strip() + mark
        return s

    def visit(el):
        t = tag(el)
        if t in ("script", "style", "nav", "head", "img", "image"):
            return
        if t == "hr":
            parts.append("---")
            return
        if t in ("blockquote", "li") or re.fullmatch("h[1-6]", t) or t in ("p", "pre"):
            s = re.sub(r"[ \t]+", " ", inline(el)).strip()
            if not s:
                return
            if t.startswith("h"):
                s = "#" * max(2, min(4, int(t[1]))) + " " + s
            elif t == "blockquote":
                s = "> " + re.sub(r"\s*\n\s*", "\n> ", s)
            elif t == "li":
                s = "- " + s
            parts.append(s)
            return
        if not any(
            tag(c)
            in (
                "div",
                "section",
                "article",
                "p",
                "pre",
                "ul",
                "ol",
                "li",
                "blockquote",
                "hr",
                "figure",
                "aside",
                "header",
                "main",
                "nav",
                "table",
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
            )
            for c in el
        ):
            s = inline(el).strip()
            if s:
                parts.append(s)
            return
        if (el.text or "").strip():
            parts.append(el.text.strip())
        for c in el:
            visit(c)
            if (c.tail or "").strip():
                parts.append(c.tail.strip())

    visit(body)
    return "\n\n".join(parts)


def epub(path):
    out = []
    with ZipFile(path) as z:
        check(
            len(z.namelist()) == len(set(z.namelist()))
            and sum(i.file_size for i in z.infolist()) < 2_000_000_000,
            "Неоднозначный или слишком большой EPUB.",
        )
        op = xml(z, "META-INF/container.xml").find(".//{*}rootfile").get("full-path")
        package = xml(z, op)
        items = {
            i.get("id"): (
                link(op, i.get("href")),
                i.get("media-type", ""),
                i.get("properties", "").split(),
            )
            for i in package.findall(".//{*}manifest/{*}item")
        }
        titles = {}
        for src, kind, props in items.values():
            if "ncx" in kind:
                for p in xml(z, src).findall(".//{*}navPoint"):
                    c = p.find("{*}content")
                    if c is not None and c.get("src"):
                        titles.setdefault(
                            link(src, c.get("src")),
                            norm(p.findtext("{*}navLabel/{*}text", "")),
                        )
            if "nav" in props:
                for nav in xml(z, src, True).findall(".//{*}nav"):
                    if (
                        "toc"
                        not in nav.get(
                            "{http://www.idpf.org/2007/ops}type", "toc"
                        ).split()
                    ):
                        continue
                    for a in nav.findall(".//{*}a"):
                        if a.get("href"):
                            titles[link(src, a.get("href"))] = norm(
                                "".join(a.itertext())
                            )
        for ref in package.findall(".//{*}spine/{*}itemref"):
            src, kind, props = items[ref.get("idref")]
            if "html" not in kind or "nav" in props:
                continue
            doc = xml(z, src, True)
            body = doc.find(".//{*}body")
            if body is None:
                body = doc
            s = markdown(body)
            if not s:
                continue
            guard(s)
            h = re.search(r"^#{1,6}\s+(.+)$", s, re.MULTILINE)
            title = (
                titles.get(src)
                or (h[1] if h else "")
                or (
                    s.splitlines()[0]
                    if re.match(PREFIX + NUM, s, re.IGNORECASE)
                    else ""
                )
                or doc.findtext(".//{*}title")
                or f"Глава {len(out) + 1}"
            )
            m = re.search(PREFIX + f"({NUM})", title, re.IGNORECASE) or re.search(
                f"({NUM})", title
            )
            n = number(m[1] if m else len(out) + 1)
            ch = clean(
                Chapter(
                    n,
                    title,
                    s,
                    f"{path.name} • {src}",
                    images=sum(tag(i) in ("img", "image") for i in body.iter()),
                )
            )
            out.append(ch)
    check(out, "В EPUB нет текстовых глав.")
    return out


def guard(s):
    check(s.strip(), "Пустой текст главы.")
    check(
        not (
            "КИТАЙСКИЙ ОРИГИНАЛ" in s
            and ("ЛОКАЛЬНЫЙ ГЛОССАРИЙ" in s or "ПРОМПТ ПЕРЕВОДЧИКА" in s)
        ),
        "Выберите готовый перевод. В файле найдены задания Сборщика для ИИ.",
    )


def read(path, fallback):
    ext = path.suffix.lower()
    check(ext in FORMATS, "Поддерживаются EPUB, TXT, MD и DOCX.")
    if ext == ".epub":
        return epub(path)
    if ext == ".docx":
        with ZipFile(path) as z:
            doc = xml(z, "word/document.xml")
            body = "\n\n".join(
                "".join(t.text or "" for t in p.findall(".//{*}t")).strip()
                for p in doc.findall(".//{*}p")
            )
    else:
        raw = path.read_bytes()
        try:
            body = raw.decode(
                "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            )
        except UnicodeDecodeError:
            body = raw.decode("cp1251")
    guard(body)
    m = re.search(NUM, path.stem)
    n = number(m[0] if m else fallback)
    title = re.sub(NUM, " ", path.stem, count=1).strip(" _-.—")
    if re.match(PREFIX + NUM, path.stem, re.IGNORECASE):
        title = re.sub(PREFIX + NUM, "", path.stem, count=1, flags=re.IGNORECASE).strip(
            " _-.—:"
        )
    return [Chapter(n, norm(title), body.strip(), path.name)]


TOKEN = re.compile(
    r"\*\*.+?\*\*|__.+?__|~~.+?~~|(?<!\*)\*[^*\r\n]+?\*(?!\*)|(?<!_)_[^_\r\n]+?_(?!_)"
)


def inline(s):
    nodes = []
    pos = 0
    for m in TOKEN.finditer(s):
        if m.start() > pos:
            nodes.append({"type": "text", "text": html.unescape(s[pos : m.start()])})
        mark = {"**": "bold", "__": "bold", "~~": "strike"}.get(m[0][:2], "italic")
        k = 1 if mark == "italic" else 2
        nodes.append(
            {
                "type": "text",
                "text": html.unescape(m[0][k:-k]),
                "marks": [{"type": mark}],
            }
        )
        pos = m.end()
    if pos < len(s):
        nodes.append({"type": "text", "text": html.unescape(s[pos:])})
    return nodes


def para(s):
    return {"type": "paragraph", "content": inline(s)} if s else {"type": "paragraph"}


def document(s):
    guard(s)
    blocks = []
    for raw in re.split(
        r"\n\s*\n", s.replace("\r\n", "\n").replace("\r", "\n").strip()
    ):
        b = raw.strip()
        lines = [l.strip() for l in b.split("\n")]
        heading = re.match(r"^(#{1,6})\s+(.+)$", b, re.DOTALL)
        bullet = r"^(?:[-+*]|\d+[.)])\s+"
        if heading:
            node = {
                "type": "heading",
                "attrs": {"level": max(2, min(4, len(heading[1])))},
                "content": inline(heading[2].replace("\n", " ")),
            }
        elif re.fullmatch(r"-{3,}|_{3,}", b):
            node = {"type": "horizontalRule"}
        elif all(l.startswith(">") for l in lines):
            node = {
                "type": "blockquote",
                "content": [para(" ".join(l[1:].strip() for l in lines))],
            }
        elif all(re.match(bullet, l) for l in lines):
            ordered = lines[0][0].isdigit()
            node = {
                "type": "orderedList" if ordered else "bulletList",
                "content": [
                    {"type": "listItem", "content": [para(re.sub(bullet, "", l))]}
                    for l in lines
                ],
            }
            if ordered:
                node["attrs"] = {"start": 1}
        else:
            node = para(b.replace("\n", " "))
        blocks.append(node)
    return {"type": "doc", "content": blocks}
