from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtCore import QBuffer, QIODevice, Qt
from PIL import Image
from io import BytesIO
from appearance import mark, gradient

app = QApplication([])
im = QImage(512, 512, QImage.Format.Format_ARGB32)
im.fill(Qt.GlobalColor.transparent)
p = QPainter(im)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setBrush(gradient(0, 0, 410, 530, (0, "#870e08"), (0.5, "#290704"), (1, "#100403")))
p.setPen(Qt.PenStyle.NoPen)
p.drawRoundedRect(4, 4, 504, 504, 122, 122)
mark(p, 55, 49, 402)
p.end()
buf = QBuffer()
buf.open(QIODevice.OpenModeFlag.WriteOnly)
im.save(buf, "PNG")
Image.open(BytesIO(bytes(buf.data()))).save(
    "studio.ico", sizes=[(i, i) for i in [16, 24, 32, 48, 64, 128, 256]]
)
