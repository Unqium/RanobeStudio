"""EPUB 3 with an NCX for older readers."""

import html
import re
import uuid
import zipfile
from datetime import UTC, datetime


def escape(s):
    return html.escape(
        re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", s)
    )


def xhtml_page(chapter, package_text):
    safe = escape(package_text)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" lang="ru" xml:lang="ru">
<head><title>Глава {chapter}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body><h1>Глава {chapter}</h1><pre>{safe}</pre></body>
</html>"""


def write_headers(archive, numbers, name):
    """Create a standards-compatible EPUB 3 with EPUB 2 NCX fallback."""
    book_id = f"urn:uuid:{uuid.uuid4()}"
    nav_items = "\n".join(
        f'<li><a href="chapter_{chapter:04d}.xhtml">Глава {chapter}</a></li>'
        for chapter in numbers
    )
    manifest_items = "\n".join(
        f'<item id="ch{chapter}" href="chapter_{chapter:04d}.xhtml" media-type="application/xhtml+xml"/>'
        for chapter in numbers
    )
    spine_items = "\n".join(f'<itemref idref="ch{chapter}"/>' for chapter in numbers)
    ncx_items = "\n".join(
        f'<navPoint id="nav{index}" playOrder="{index}"><navLabel><text>Глава {chapter}</text></navLabel>'
        f'<content src="chapter_{chapter:04d}.xhtml"/></navPoint>'
        for index, chapter in enumerate(numbers, 1)
    )
    container = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
    nav = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="ru">
<head><title>Оглавление</title></head><body><nav epub:type="toc" id="toc"><h1>Оглавление</h1><ol>{nav_items}</ol></nav></body></html>"""
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="ru">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">{book_id}</dc:identifier>
<dc:title>{escape(name)}</dc:title><dc:language>ru</dc:language>
<meta property="dcterms:modified">{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}</meta></metadata>
<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
<item id="css" href="style.css" media-type="text/css"/>{manifest_items}</manifest>
<spine toc="ncx">{spine_items}</spine></package>"""
    ncx = f'''<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head>
<meta name="dtb:uid" content="{book_id}"/></head><docTitle><text>{escape(name)}</text></docTitle>
<navMap>{ncx_items}</navMap></ncx>'''
    css = "body{font-family:serif;margin:5%;} pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;font-family:serif;line-height:1.45;} h1{page-break-before:always;}"

    archive.writestr(
        "mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED
    )
    archive.writestr("META-INF/container.xml", container)
    archive.writestr("OEBPS/content.opf", opf)
    archive.writestr("OEBPS/nav.xhtml", nav)
    archive.writestr("OEBPS/toc.ncx", ncx)
    archive.writestr("OEBPS/style.css", css)
