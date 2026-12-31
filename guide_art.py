"""Hand-drawn vector examples for the six workflow pages."""

from functools import lru_cache

from appearance import INK, LEFT, C, font, gradient, halo
from novel_translator.theme import icon
from panorama import temple
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

MUTED = "#d4b8aa"
SCARLET = "#ff5631"
GOLD = "#ffca87"
JADE = "#8fe0bc"


@lru_cache(maxsize=32)
def glyph(name, tint):
    return icon(name, tint)


class Scene(QWidget):
    def __init__(self):
        super().__init__()
        self.page = 0
        self.setMinimumHeight(140)
        self.setMaximumHeight(222)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        area = QRectF(self.rect()).adjusted(0.7, 0.7, -0.7, -0.7)
        path.addRoundedRect(area, 15, 15)
        p.setClipPath(path)
        w, h = self.width(), self.height()
        img = temple()
        p.fillRect(area, QColor("#200806"))
        p.drawPixmap(QRectF(0, (h - w / 3) * 0.42, w, w / 3), img, QRectF(img.rect()))
        p.fillRect(
            area,
            gradient(
                0, 0, w, h, (0, "#a2240804"), (0.54, "#aa190403"), (1, "#91120202")
            ),
        )
        p.setPen(QPen(QColor("#731e12"), 1))
        p.drawPath(path)
        scale = min(w / 810, h / 163)
        p.translate((w - 800 * scale) / 2, (h - 160 * scale) / 2)
        p.scale(scale, scale)

        def text(x, y, width, s, size=15, tint=INK, bold=True, align=C):
            p.setPen(QColor(tint))
            face = font(size, 600 if bold else 400)
            if any("\u4e00" <= ch <= "\u9fff" for ch in s):
                face.setFamily("Microsoft YaHei UI")
            p.setFont(face)
            p.drawText(QRectF(x, y - 14, width, 28), align, s)

        def ico(x, y, name, tint=SCARLET, size=22):
            glyph(name, tint).paint(p, int(x - size / 2), int(y - size / 2), size, size)

        def panel(x, y, width, height, edge="#8d2b1d", fill="#f51b0c0a", radius=10):
            p.setPen(QPen(QColor(edge), 1.2))
            p.setBrush(QColor(fill))
            p.drawRoundedRect(QRectF(x, y, width, height), radius, radius)

        def node(x, y, name, tint=SCARLET, r=18):
            halo(p, x, y, r * 1.6, "#ec220b", 72)
            p.setPen(QPen(QColor(tint), 1))
            p.setBrush(QColor("#310d09"))
            p.drawEllipse(QPointF(x, y), r, r)
            ico(x, y, name, tint, round(r * 1.15))

        def line(x, y, x2, y2, tint="#bc4529"):
            p.setPen(QPen(QColor(tint), 1.4))
            p.drawLine(QPointF(x, y), QPointF(x2, y2))

        def arrow(x, y, x2):
            line(x, y, x2, y)
            line(x2 - 7, y - 5, x2, y, GOLD)
            line(x2 - 7, y + 5, x2, y, GOLD)

        def file(x, y, ext, caption, tint=SCARLET):
            halo(p, x, y, 60, "#ff2b0d", 58)
            path = QPainterPath()
            path.moveTo(x - 31, y - 37)
            path.lineTo(x + 12, y - 37)
            path.lineTo(x + 31, y - 18)
            path.lineTo(x + 31, y + 36)
            path.lineTo(x - 31, y + 36)
            path.closeSubpath()
            p.setPen(QPen(QColor(tint), 1.4))
            p.setBrush(QColor("#2a0f0c"))
            p.drawPath(path)
            line(x + 12, y - 37, x + 12, y - 18, tint)
            line(x + 12, y - 18, x + 31, y - 18, tint)
            for i, n in enumerate((13, 30, 22)):
                line(x - 19, y - 22 + i * 7, x - 19 + n, y - 22 + i * 7, MUTED)
            panel(x - 38, y + 3, 64, 25, tint, "#42120c", 5)
            text(x - 38, y + 15, 64, ext, 13, tint)
            text(x - 113, y + 60, 226, caption, 15)

        def agents(cx, cy):
            for j in range(6):
                x = cx + (j % 3 - 1) * 49
                y = cy + (-21 if j < 3 else 21)
                node(x, y, "user", GOLD, 16)
            text(cx - 105, cy + 60, 210, "6 субагентов")

        if self.page == 0:
            file(132, 68, "EPUB", "Китайский оригинал")
            file(400, 68, "TXT", "01_Переводчик", GOLD)
            file(668, 68, "JSON", "Глоссарий", JADE)
            ico(265, 68, "plus", MUTED)
            ico(535, 68, "plus", MUTED)
        elif self.page == 1:
            agents(104, 68)
            arrow(194, 69, 245)
            panel(264, 17, 294, 110)
            text(282, 38, 220, "Пример записи JSON", 13, GOLD, True, LEFT)
            for n, (k, v) in enumerate(
                [
                    ("original", "李青"),
                    ("rus", "Ли Цин"),
                    ("note", "Лекарь, м. р., глава 3"),
                ]
            ):
                text(282, 63 + n * 22, 74, k, 14, MUTED, False, LEFT)
                text(358, 63 + n * 22, 195, v, 15, INK, False, LEFT)
            arrow(576, 69, 622)
            node(693, 68, "check", JADE, 33)
            text(603, 128, 180, "Твоё решение")
        elif self.page == 2:
            panel(24, 16, 315, 128)
            for n, (key, item) in enumerate(
                [
                    ("Оригинал", "Книга.epub"),
                    ("Промпт", "01_Переводчик.txt"),
                    ("Глоссарий", "Термины.json"),
                ]
            ):
                y = 44 + 36 * n
                ico(48, y, "check-circle", JADE, 18)
                text(66, y, 90, key, 14, MUTED, False, LEFT)
                text(158, y, 179, item, 14, INK, True, LEFT)
            arrow(352, 80, 386)
            panel(400, 59, 132, 42, "#df3217", "#950e06", 9)
            text(400, 80, 132, "Создать EPUB", 14)
            arrow(546, 80, 581)
            panel(595, 16, 182, 128)
            text(609, 40, 155, "Глава 3", 17, GOLD, True, LEFT)
            line(607, 57, 764, 57, "#6b2619")
            for n, s in enumerate(("Промпт", "李青 → Ли Цин", "Текст главы")):
                text(609, 73 + 24 * n, 159, s, 14, INK, False, LEFT)
        elif self.page == 3:
            panel(25, 19, 278, 119)
            text(42, 43, 235, "Dots", 17, GOLD, True, LEFT)
            for i, s in enumerate(("Для перевода.epub", "02_Координатор.txt")):
                ico(54, 77 + 30 * i, "paperclip", MUTED, 18)
                text(74, 77 + 30 * i, 222, s, 15, INK, False, LEFT)
            arrow(315, 72, 360)
            agents(449, 69)
            arrow(539, 72, 580)
            panel(594, 26, 184, 100)
            text(594, 51, 184, "Пробный перевод", 15, GOLD)
            text(594, 79, 184, "10–20 глав", 20)
            text(594, 105, 184, "Утверди стиль", 14, MUTED, False)
        elif self.page == 4:
            panel(21, 17, 213, 126)
            text(39, 42, 190, "ChatGPT", 16, GOLD, True, LEFT)
            for i, s in enumerate(("Перевод", "Оригинал", "Глоссарий")):
                ico(48, 72 + i * 24, "paperclip", MUTED, 16)
                text(65, 72 + i * 24, 160, s, 14, INK, False, LEFT)
            arrow(247, 79, 286)
            panel(299, 17, 245, 126)
            text(315, 42, 220, "Глава 3  ·  имя героя", 15, MUTED, False, LEFT)
            text(315, 78, 220, "Ли Цзин", 18, "#ff7452", True, LEFT)
            line(315, 79, 390, 79, "#f54e32")
            text(315, 111, 200, "李青 → Ли Цин", 18, JADE, True, LEFT)
            ico(519, 111, "check", JADE)
            arrow(557, 79, 604)
            agents(697, 69)
        else:
            file(126, 68, "EPUB", "Чистовой перевод", JADE)
            arrow(191, 67, 255)
            panel(272, 14, 225, 129)
            for n, s in enumerate(
                ("Все главы на месте", "Имена сверены", "Нет текста заданий")
            ):
                ico(296, 46 + n * 33, "check-circle", JADE, 19)
                text(316, 46 + n * 33, 175, s, 14, INK, False, LEFT)
            line(497, 79, 543, 79)
            line(543, 46, 543, 112)
            for n, (symbol, s) in enumerate(
                [("upload-simple", "Публикация"), ("pencil-simple", "Редактор")]
            ):
                y = 46 + n * 66
                arrow(543, y, 591)
                panel(605, y - 21, 163, 42)
                ico(630, y, symbol, GOLD, 19)
                text(652, y, 108, s, 15, INK, True, LEFT)
        p.end()
