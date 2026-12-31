from functools import lru_cache
from math import cos, exp, pi, sin
from pathlib import Path
from time import monotonic

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QLinearGradient,
    QPainter,
    QImage,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget


# File, visible top and visible height in the original Commons photograph.
SCENES = {1: (6, 112, 495), 2: (10, 61, 356), 3: (5, 56, 455), 5: (0, 82, 457)}


@lru_cache(maxsize=4)
def photo(scene):
    file, _, _ = SCENES[scene]
    original = QImage(str(Path(__file__).with_name("scenes") / f"{file}.jpg"))
    if original.isNull():
        return QPixmap()
    # Qt applies the tonal curve once, retaining the source grain and edges.
    grey = original.convertToFormat(QImage.Format.Format_Grayscale8)
    grey.reinterpretAsFormat(QImage.Format.Format_Indexed8)
    tones = [
        (0, (8, 4, 4)),
        (50, (36, 8, 7)),
        (112, (99, 15, 8)),
        (182, (191, 30, 12)),
        (227, (254, 77, 26)),
        (255, (255, 208, 112)),
    ]
    palette = []
    for (lo, left), (hi, right) in zip(tones, tones[1:]):
        for n in range(lo, hi):
            palette.append(
                QColor(
                    *(
                        round(a + (b - a) * (n - lo) / (hi - lo))
                        for a, b in zip(left, right)
                    )
                ).rgb()
            )
    grey.setColorTable(palette + [QColor("#ffd070").rgb()])
    return QPixmap.fromImage(grey.convertToFormat(QImage.Format.Format_RGB32))


@lru_cache(maxsize=1)
def lunar_disc():
    # The moon in the NASA frame has a slightly compressed vertical axis.
    texture = QPixmap(str(Path(__file__).with_name("scenes") / "13.jpg"))
    disc = QPixmap(144, 144)
    disc.fill(Qt.GlobalColor.transparent)
    p = QPainter(disc)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.drawPixmap(QRectF(0, 0, 144, 144), texture, QRectF(299, 221, 127, 120))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    p.fillRect(disc.rect(), QColor("#ff3613"))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    alpha = QRadialGradient(72, 72, 72)
    alpha.setColorAt(0.955, QColor("#ffffff"))
    alpha.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(disc.rect(), alpha)
    p.end()
    return disc


def temple():
    return photo(2)


def draw(p, area, scene):
    pic = photo(scene)
    _, top, h = SCENES[scene]
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(area, QColor("#1a0907"))
    p.drawPixmap(area, pic, QRectF(0, top, 960, h))
    g = QLinearGradient(0, 0, area.width(), 0)
    for at, c in [
        (0, "#1a0907"),
        (0.13, "#dc1a0907"),
        (0.38, "#241a0907"),
        (0.84, "#0c180504"),
        (1, "#55150604"),
    ]:
        g.setColorAt(at, QColor(c))
    p.fillRect(area, g)


def glow(p, x, y, r, color, strength):
    c = QColor(color)
    c.setAlpha(round(strength))
    g = QRadialGradient(x, y, r)
    g.setColorAt(0, c)
    c.setAlpha(0)
    g.setColorAt(1, c)
    p.setBrush(g)
    p.drawEllipse(QPointF(x, y), r, r)


def mist():
    # Build the irregular banks once, not on every frame.
    pic = QPixmap(600, 92)
    pic.fill(Qt.GlobalColor.transparent)
    p = QPainter(pic)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(32):
        p.save()
        p.translate(92 + 13 * i, 47 + 8 * sin(i * 0.36) + 4 * cos(i * 0.97))
        p.scale(1, 0.11 + 0.08 * (1 + sin(i * 1.38)))
        glow(p, 0, 0, 48 + 38 * abs(cos(i * 0.39)), "#ff9781", 8 + 5 * sin(i * 0.83))
        p.restore()
    p.end()
    return pic


def details(p, scene, t, fog):
    if scene == 5:
        for i, (x, y, r) in enumerate(
            (
                (656, 188, 77),
                (619, 339, 41),
                (575, 311, 31),
                (544, 364, 27),
                (274, 185, 40),
                (224, 108, 32),
            )
        ):
            a = 0.57 + 0.27 * sin(t * 1.6 + i) + 0.16 * cos(t * 2.7 - i)
            glow(p, x, y, r, "#ff4508", 118 * a)
            glow(p, x, y, r * 0.54, "#ffbb51", 135 * a)
        for i in range(10):
            phase = (t * (0.09 + 0.006 * (i % 3)) + i * 0.381) % 1
            x = 360 + 48 * i + 10 * sin(phase * 5 + i) + 26 * phase
            y = 491 - 281 * phase
            glow(p, x, y, 4.7, "#ffb35a", 222 * sin(pi * phase) ** 2)
    elif scene == 3:
        a = 0.57 + 0.18 * sin(t * 4.2) + 0.17 * cos(t * 6.7) + 0.08 * sin(t * 10.4)
        glow(p, 480, 153, 113, "#ff5004", 119 * a)
        glow(p, 480 + 2.6 * sin(5 * t), 150, 36, "#fff498", 198 * a)
        glow(p, 520, 337, 179, "#ff9b35", 92 * a)
        for i in range(10):
            f = (t * 0.064 + 0.368 * i) % 1
            glow(
                p,
                237 + 51 * i + 12 * sin(t * 0.73 + i),
                413 - 261 * f,
                4.2,
                "#ffbf6a",
                164 * sin(f * pi) ** 2,
            )
    else:
        if scene == 2:
            for i, y in enumerate((250, 286, 324)):
                glow(p, 630, y, 52, "#ff5a14", 64 + 32 * sin(t * 1.46 + i))
                for j in range(5):
                    glow(
                        p,
                        596 + j * 16,
                        y,
                        6,
                        "#ffb552",
                        120 + 68 * sin(t * 2.3 + j + i),
                    )
            x, y, r = 466, 213, 53
        else:
            x, y, r = 692, 189, 43
            for i in range(21):
                f = (t * 0.18 + i * 0.618) % 1
                x0 = (
                    562 + 95 * sin(i * 57 + t * 0.7)
                    if i < 12
                    else 765 + 48 * cos(i + t)
                )
                p.save()
                p.translate(x0, (543 if i < 12 else 432) + 66 * f)
                p.scale(1, 0.08)
                glow(p, 0, 0, 35, "#ff8840", 211 * sin(f * pi) ** 2)
                p.restore()
        glow(p, x, y, r * 2.6, "#ff3014", 63 + 23 * sin(0.86 * t))
        p.setOpacity(0.92)
        p.drawPixmap(
            QRectF(x - r, y - r, 2 * r, 2 * r), lunar_disc(), QRectF(0, 0, 144, 144)
        )
        p.setOpacity(0.52)
        p.drawPixmap(
            QRectF(x - 247 + 50 * sin(0.22 * t), y - 13, 434, 62),
            fog,
            QRectF(fog.rect()),
        )
        p.drawPixmap(
            QRectF(258 + 64 * cos(0.19 * t), 320, 610, 93), fog, QRectF(fog.rect())
        )


class Banner(QWidget):
    """The still panorama is cached at screen resolution. Only the lit area moves."""

    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(40)
        self.elapsed = 0.0
        self.last = monotonic()
        self.shift = QPointF()
        self.fog = mist()
        self.timer.timeout.connect(self.step)
        self.cache_key = None
        self.scene = 2

    def eligible(self):
        cover = getattr(self, "cover", None)
        w = self.window()
        return (
            self.isVisible()
            and w.isActiveWindow()
            and not w.isMinimized()
            and getattr(w, "motion", False)
            and not getattr(w, "closing", False)
            and (cover is None or cover.isNull())
        )

    def sync(self):
        if self.eligible():
            if not self.timer.isActive():
                self.last = monotonic()
                self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def event(self, e):
        if e.type() in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.WindowStateChange,
        ) and hasattr(self, "timer"):
            self.sync()
        return super().event(e)

    def step(self):
        if not self.eligible():
            self.sync()
            return
        now = monotonic()
        dt = min(0.08, now - self.last)
        self.last = now
        self.elapsed += dt
        win = self.window()
        pos = win.mapFromGlobal(QCursor.pos())
        aim = (
            QPointF(2 * pos.x() / win.width() - 1, 2 * pos.y() / win.height() - 1)
            if win.rect().contains(pos)
            else QPointF()
        )
        self.shift += (aim - self.shift) * (1 - exp(-8 * dt))
        fast = (aim - self.shift).manhattanLength() > 0.006
        self.timer.setInterval(16 if fast else 40)
        span = min(self.width(), int(self.height() * 4.4) + 12)
        self.update(self.width() - span, 0, span, self.height())

    def draw_scene(self, p, path):
        w, h = self.width(), self.height()
        dpr = self.devicePixelRatioF()
        key = (w, h, dpr, self.scene)
        width = h * 960 / SCENES[self.scene][2]
        # Only cache the illustrated end of long banners. Overscan keeps
        # the edges covered while the two layers follow the pointer.
        if key != self.cache_key:
            self.cached = QPixmap(round(width * dpr), round(h * dpr))
            self.cached.setDevicePixelRatio(dpr)
            layer = QPainter(self.cached)
            draw(layer, QRectF(0, 0, width, h), self.scene)
            layer.end()

            self.cache_key = key
        if not self.timer.isActive() and self.eligible():
            self.last = monotonic()
            self.timer.start()
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(self.rect(), QColor("#1a0907"))
        sx, sy = self.shift.x(), self.shift.y()
        dest = QRectF(w - width - 5 - 1.6 * sx, -3 - 0.85 * sy, width + 10, h + 6)
        p.drawPixmap(dest, self.cached, QRectF(self.cached.rect()))
        t = self.elapsed

        p.translate(dest.left(), dest.top())
        p.scale(dest.width() / 960, dest.height() / SCENES[self.scene][2])
        p.translate(0, -SCENES[self.scene][1])
        details(p, self.scene, t, self.fog)
        p.restore()
        p.setPen(QPen(QColor("#811913"), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
