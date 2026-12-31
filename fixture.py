"""Non-network integration test data, including two local illustrations."""

from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path
from io import BytesIO
from PIL import Image


def fixture(path, count=1):
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="package.opf"/></rootfiles></container>',
        )
        manifest = []
        spine = []
        for color in ("red", "blue"):
            buf = BytesIO()
            Image.new("RGB", (140, 200), color).save(buf, "JPEG")
            z.writestr(color + ".jpg", buf.getvalue())
            manifest.append(
                f'<item id="{color}" href="{color}.jpg" media-type="image/jpeg"/>'
            )
        for n in range(10, 10 + count):
            manifest.append(
                f'<item id="c{n}" href="c{n}.xhtml" media-type="application/xhtml+xml"/>'
            )
            spine.append(f'<itemref idref="c{n}"/>')
            text = [f"<h1>Глава {n} — Северный ветер</h1>"]
            for i in range(72):
                if i in (5, 50):
                    color = "red" if i == 5 else "blue"
                    text.append(f'<figure><img src="{color}.jpg"/></figure>')
                text.append(
                    f"<p>Ли Цин шёл вдоль реки. Глава {n}, абзац {i}. 風雨。青天。</p>"
                )
            z.writestr(f"c{n}.xhtml", "<html><body>" + "".join(text) + "</body></html>")
        z.writestr(
            "package.opf",
            "<package><metadata><title>Северный ветер</title></metadata><manifest>"
            + "".join(manifest)
            + "</manifest><spine>"
            + "".join(spine)
            + "</spine></package>",
        )
    return path


if __name__ == "__main__":
    fixture(Path("check.epub"))
