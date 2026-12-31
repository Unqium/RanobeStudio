from pathlib import Path
import base64, os, re, uuid, time
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as ET
from downloader.content import esc, summary, plain
from downloader.network import check
from collections import OrderedDict

CSS = """body{line-height:1.55;margin:5%;overflow-wrap:break-word}h1,h2{text-align:center;line-height:1.25}h1{font-size:1.45em;margin:2em 0}figure,figcaption{text-align:center;margin:1em 0}figcaption{font-size:.9em;font-style:italic}img{max-width:100%;height:auto;max-height:92vh}hr{width:24%;margin:1.75em auto}.center{text-align:center;text-indent:0}.left{text-align:left}.right{text-align:right}.justify{text-align:justify}pre{white-space:pre-wrap}"""


def mime(f):
    return "image/" + ("jpeg" if f.endswith(".jpg") else f.split(".")[-1])


def xhtml(title, body, nav=False):
    return f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ru"><head><title>{esc(title)}</title><link href="book.css" rel="stylesheet" type="text/css"/></head><body>{body}</body></html>'


def epub(dest, m, chapters, assets, read, css, group, ctrl):
    title = esc(m["title"])
    uid = "ranobelib-" + str(m["id"])
    manifest = []
    spine = []

    def item(i, path, kind, prop=""):
        manifest.append(
            f'<item id="{i}" href="{path}" media-type="{kind}"'
            + (f' properties="{prop}"' if prop else "")
            + "/>"
        )

    def page(i, t, s):
        f = i + ".xhtml"
        z.writestr(f, xhtml(t, s))
        item(i, f, "application/xhtml+xml")
        spine.append(f'<itemref idref="{i}"/>')

    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=3) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=0)
        z.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        z.writestr("book.css", css)
        item("style", "book.css", "text/css")
        metadata = f'<dc:identifier id="uid">{uid}</dc:identifier><dc:language>ru</dc:language><dc:title>{title}</dc:title>'
        for k, v in [
            ("creator", m.get("author")),
            ("description", summary(m.get("summary"))),
            ("subject", m.get("genres")),
            ("contributor", m.get("team")),
        ]:
            if v:
                metadata += f"<dc:{k}>{esc(v)}</dc:{k}>"
        if "cover" in assets:
            page(
                "front",
                "Обложка",
                '<figure><img src="' + assets["cover"] + '" alt="Обложка"/></figure>',
            )
            metadata += '<meta name="cover" content="cover"/>'
        for j, (k, path) in enumerate(assets.items()):
            ctrl.wait()
            item(
                "cover" if k == "cover" else "img" + str(j),
                path,
                mime(path),
                "cover-image" if k == "cover" else "",
            )
            z.writestr(path, read(k), compress_type=0)
        toc = OrderedDict()
        ncx = ""
        for j, (v, t, body) in enumerate(chapters(), 1):
            ctrl.wait()
            page("c" + str(j), t, "<h1>" + esc(t) + "</h1>" + body)
            toc.setdefault(v, []).append(f'<li><a href="c{j}.xhtml">{esc(t)}</a></li>')
            ncx += f'<navPoint id="n{j}" playOrder="{j}"><navLabel><text>{esc(t)}</text></navLabel><content src="c{j}.xhtml"/></navPoint>'
        links = "".join(
            f"<li><span>Том {esc(v)}</span><ol>{''.join(ls)}</ol></li>"
            if group and len(toc) > 1
            else "".join(ls)
            for v, ls in toc.items()
        )
        z.writestr(
            "nav.xhtml",
            xhtml(
                "Оглавление",
                f'<nav epub:type="toc"><h1>Оглавление</h1><ol>{links}</ol></nav>',
            ),
        )
        item("nav", "nav.xhtml", "application/xhtml+xml", "nav")
        z.writestr(
            "toc.ncx",
            f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{title}</text></docTitle><navMap>{ncx}</navMap></ncx>',
        )
        item("ncx", "toc.ncx", "application/x-dtbncx+xml")
        modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        z.writestr(
            "package.opf",
            f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{metadata}<meta property="dcterms:modified">{modified}</meta></metadata><manifest>{"".join(manifest)}</manifest><spine toc="ncx">{"".join(spine)}</spine></package>',
        )
    with ZipFile(dest) as z:
        names = set(z.namelist())
        check(len(names) == len(z.infolist()), "В архиве повторяется файл.")
        for name in names:
            ctrl.wait()
            if name.endswith((".xml", ".xhtml", ".opf", ".ncx")):
                for e in ET.fromstring(z.read(name)).iter():
                    for k in ("href", "src", "full-path"):
                        if k in e.attrib:
                            check(e.get(k) in names, "Повреждена ссылка внутри книги.")
            else:
                z.read(name)


def extra(fmt, dest, m, chapters, assets, read, css, ctrl):
    def b64(key):
        return base64.b64encode(read(key)).decode("ascii")

    rev = {v: k for k, v in assets.items()}

    def inline(match):
        path = match[1]
        return 'src="data:' + mime(path) + ";base64," + b64(rev[path]) + '"'

    with dest.open("w", encoding="utf8") as f:
        title = esc(m["title"])
        if fmt == "HTML":
            f.write(
                f'<!doctype html><html lang="ru"><meta charset="utf-8"><title>{title}</title><style>{css}body{{max-width:48rem;margin:auto}}</style><body>'
            )
            if "cover" in assets:
                f.write("<img " + inline([None, assets["cover"]]) + ' alt="Обложка">')
        elif fmt == "FB2":
            cover = (
                '<coverpage><image l:href="#icover"/></coverpage>'
                if "cover" in assets
                else ""
            )
            f.write(
                f'<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink"><description><title-info><genre>other</genre><author><nickname>{esc(m["author"] or "Неизвестен")}</nickname></author><book-title>{title}</book-title>{cover}<lang>ru</lang></title-info><document-info><author><nickname>RanobeLib Downloader</nickname></author><date>{time.strftime("%Y-%m-%d")}</date><id>{uuid.uuid4()}</id><version>1.0</version></document-info></description><body>'
            )
        for v, t, s in chapters():
            ctrl.wait()
            if fmt == "TXT":
                f.write(t + "\n\n" + plain(s) + "\n\n")
            if fmt == "HTML":
                f.write(
                    "<h1>"
                    + esc(t)
                    + "</h1>"
                    + re.sub('src="(assets/[^"]+)"', inline, s)
                )
            if fmt == "FB2":
                f.write("<section><title><p>" + esc(t) + "</p></title>")
                for piece in re.split("(<img [^>]+>)", s):
                    if piece.startswith("<img "):
                        key = rev[ET.fromstring(piece).get("src")]
                        f.write(f'<image l:href="#i{key}"/>')
                    else:
                        for p in plain(piece).splitlines():
                            if p:
                                f.write("<p>" + esc(p) + "</p>")
                f.write("</section>")
        if fmt == "HTML":
            f.write("</body></html>")
        if fmt == "FB2":
            f.write("</body>")
            for k, path in assets.items():
                f.write(
                    f'<binary id="i{k}" content-type="{mime(path)}">{b64(k)}</binary>'
                )
            f.write("</FictionBook>")


def safe(name):
    s = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "", name).strip(" .")[:115].rstrip(" .")
    return s or "Книга"


def publish(job, chapters, assets, read, ctrl, partial=False):
    opts = job["opts"]
    m = job["meta"]
    fmt = opts["format"]
    root = Path(opts["folder"])
    root.mkdir(exist_ok=True, parents=True)
    stem = safe(job.get("filename") or m["title"]) + (" — неполная" if partial else "")
    temp = root / ("." + uuid.uuid4().hex + ".part")
    css = CSS + (
        "p{text-indent:1.4em;margin:.2em 0;text-align:justify}"
        if opts["style"] == 1
        else ""
    )
    try:
        if fmt == "EPUB":
            epub(temp, m, chapters, assets, read, css, opts["group"], ctrl)
        else:
            extra(fmt, temp, m, chapters, assets, read, css, ctrl)
        ctrl.wait()
        for i in range(10000):
            path = root / (stem + (f" ({i})" if i else "") + "." + fmt.lower())
            if path.exists():
                continue
            try:
                if os.name == "nt":
                    temp.rename(path)
                else:
                    os.link(temp, path)
                return str(path)
            except FileExistsError:
                continue
        raise ValueError("Укажите другое имя книги.")
    finally:
        temp.unlink(missing_ok=True)
