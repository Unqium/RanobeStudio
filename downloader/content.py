import html, re, io, hashlib
from collections import Counter
from PIL import Image, ImageOps
from downloader.network import check
from bs4 import BeautifulSoup, Comment, NavigableString


def esc(s):
    return html.escape(
        re.sub(
            "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(s or "")
        )
    )


def plain(s):
    return html.unescape(
        re.sub(
            "<[^>]*>", "", re.sub(r"</(?:p|h[1-6]|figcaption|li)>|<br\s*/>", "\n", s)
        )
    ).strip()


def summary(x):
    if isinstance(x, str):
        return plain(x)
    if isinstance(x, list):
        return "".join(map(summary, x))
    if isinstance(x, dict):
        return (
            x.get("text", "")
            + summary(x.get("content", []))
            + ("\n" if x.get("type") == "paragraph" else "")
        )
    return ""


def convert(data, quality):
    with Image.open(io.BytesIO(data)) as im:
        check(im.width * im.height < 72000000, "Слишком большое изображение.")
        im.load()
        if quality == 0 and im.format in ["JPEG", "PNG", "GIF", "WEBP"]:
            return data, {"JPEG": "jpg"}.get(im.format, im.format.lower())
        im = ImageOps.exif_transpose(im)
        if quality:
            im.thumbnail(
                ((2000, 3000) if quality == 1 else (900, 1300)),
                Image.Resampling.LANCZOS,
            )
        out = io.BytesIO()
        if "A" in im.getbands() or "transparency" in im.info:
            im.convert("RGBA").save(out, format="PNG")
            return out.getvalue(), "png"
        im.convert("RGB").save(
            out, format="JPEG", quality=[96, 92, 81][quality], optimize=True
        )
        return out.getvalue(), "jpg"


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


class TextCheck:
    """Warn about repeated source text. Never drop or rewrite a numbered chapter."""

    def __init__(self):
        self.seen = {}
        self.previous = None
        self.notes = []

    def add(self, row, body):
        label = row["v"], row["n"]
        lines = [
            " ".join(line.split()) for line in plain(body).splitlines() if line.strip()
        ]
        text = " ".join(lines)
        if not text:
            self.previous = None
            return
        digest = fingerprint(text.encode())
        first = self.seen.setdefault(digest, label)
        counts = Counter(lines)
        size = sum(map(len, lines))
        if first != label:
            self.warn(first, label, "совпадают")
        elif self.previous and size >= 500:
            # Compare neighbouring chapters in reading order. Weight by length
            # so repeated separators and short dialogue cannot dominate.
            last, other, length = self.previous
            common = sum(len(line) * min(n, other[line]) for line, n in counts.items())
            if common >= 0.9 * max(size, length):
                self.warn(last, label, "почти совпадают")
        self.previous = label, counts, size

    def warn(self, first, second, similarity):
        v, n = first
        w, k = second
        pair = (
            f"Том {v}, главы {n} и {k}"
            if v == w
            else f"Том {v}, глава {n} и том {w}, глава {k}"
        )
        self.notes.append(f"{pair} — тексты {similarity}. Обе главы сохранены.")


TAGS = dict(
    paragraph="p",
    bulletList="ul",
    orderedList="ol",
    listItem="li",
    heading="h2",
    blockquote="blockquote",
    bold="strong",
    italic="em",
    strike="s",
    underline="u",
    code="code",
    codeBlock="pre",
    subscript="sub",
    superscript="sup",
    table="table",
    tableRow="tr",
    tableHeader="th",
    tableCell="td",
)


def render(d, pictures=True):
    media = {}

    def art(src, cap="", alt=""):
        if not pictures:
            return ""
        check(isinstance(src, str) and src, "Не найдена ссылка на иллюстрацию.")
        key = fingerprint(src.encode())
        media[key] = src
        caption = "<figcaption>" + esc(cap) + "</figcaption>" if cap else ""
        return f'<figure><img src="assets/{key}" alt="{esc(alt or cap)}"/>{caption}</figure>'

    def node(x):
        typ = x.get("type")
        a = x.get("attrs") or {}
        if typ == "text":
            body = esc(x.get("text")).replace("\n", "<br/>")
            for m in x.get("marks") or []:
                tag = TAGS.get(m.get("type"))
                if tag:
                    body = f"<{tag}>{body}</{tag}>"
            return body
        if typ == "image":
            if not pictures:
                return ""
            result = ""
            for item in a.get("images") or [a]:
                i = item.get("image")
                match = next(
                    (
                        v
                        for v in d.get("attachments", [])
                        if i is not None
                        and str(i) in (str(v.get("name")), str(v.get("id")))
                    ),
                    {},
                )
                result += art(
                    match.get("originalUrl")
                    or match.get("url")
                    or item.get("src")
                    or item.get("url"),
                    item.get("description") or a.get("description"),
                    a.get("alt"),
                )
            return result
        if typ == "hardBreak":
            return "<br/>"
        if typ == "horizontalRule":
            return "<hr/>"
        body = "".join(node(z) for z in x.get("content", []))
        if typ == "doc":
            return body
        tag = TAGS.get(typ)
        if not tag:
            check(body, "Неизвестный элемент текста — " + str(typ))
            return body
        align = a.get("textAlign") or a.get("align")
        cls = (
            f' class="{align}"'
            if align in ["left", "right", "center", "justify"]
            else ""
        )
        if tag == "p" and "<figure>" in body:
            return "".join(
                t if t.startswith("<figure>") else f"<p{cls}>{t}</p>"
                for t in re.split("(<figure>.*?</figure>)", body, flags=re.S)
                if t
            )
        return f"<{tag}{cls}>{body}</{tag}>"

    def legacy(el):
        if isinstance(el, Comment):
            return ""
        if isinstance(el, NavigableString):
            return esc(el)
        t = el.name
        if t in ["script", "style", "iframe", "head", "object"]:
            return ""
        if t == "img":
            return art(el.get("src"), "", el.get("alt"))
        if t in ["br", "hr"]:
            return f"<{t}/>"
        s = "".join(map(legacy, el.children))
        if t == "p" and "<figure>" in s:
            return "".join(
                p if p.startswith("<figure>") else "<p>" + p + "</p>"
                for p in re.split("(<figure>.*?</figure>)", s, flags=re.S)
                if p
            )
        return (
            f"<{t}>{s}</{t}>"
            if t in set(TAGS.values()) | {"b", "i", "div", "h3", "h4"}
            else s
        )

    x = d["content"]
    if isinstance(x, str):
        if re.search(r"<[a-zA-Z][^>]*>", x):
            text = legacy(BeautifulSoup(x, "html.parser"))
            if "<p>" not in text and "<figure>" not in text:
                text = "".join(
                    "<p>" + p + "</p>" for p in text.split("<br/>") if p.strip()
                )
        else:
            text = "".join("<p>" + esc(l) + "</p>" for l in x.splitlines() if l.strip())
    else:
        text = node(x if isinstance(x, dict) else dict(type="doc", content=x))
    check(plain(text) or media, "Нет доступного текста или иллюстраций.")
    return text, media
