"""Shared Studio colors and native, event-driven controls."""

import time
from math import cos, exp, hypot, pi, sin, tanh
from pathlib import Path
from random import Random

from accents import smooth, symbol, timeline
from hair import BackHair
from illumination import Moon, Reflections
from novel_translator.theme import icon, style
from PyQt6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
)
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTransform,
)
from PyQt6.QtWidgets import QPushButton, QWidget

BASE = Path(__file__).parent
INK = "#faf9f7"
DIM = "#a4afc0"
BG = "#0a0605"
MODES = [
    ("Загрузчик", "download-simple", "Скачать книгу с RanobeLib"),
    ("Сборщик", "package", "Собрать EPUB для перевода с ИИ"),
    ("Редактор", "pencil-simple", "Сверить и обновить главы на RanobeLib"),
    ("Гайд по переводу с ИИ", "book-open", ""),
    ("Публикация", "upload-simple", "Добавить новые главы на RanobeLib"),
]
NO = Qt.PenStyle.NoPen
C = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


def apply(app, home):
    style(app, home)
    app.setStyleSheet(
        app.styleSheet()
        + """
    QFrame#rail{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #190a09,stop:1 #0d0908);border-right:1px solid #361715}
    QHeaderView::section{background:#21100d}
    QTableView{background:qlineargradient(x1:0,y1:0,x2:1,y2:0.28,stop:0 #1c0d0b,stop:1 #0e0908)}
    QFrame#rule{min-height:1px}
    QFrame#panel{background:qlineargradient(x1:0,y1:0,x2:1,y2:0.36,stop:0 #300d09,stop:0.36 #1d0e0b,stop:1 #100a09);border-color:#50211a}
    QPushButton#primary{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #a51009,stop:1 #780603);color:#ffffff;border:1px solid #cc2515;padding:8px 13px;font-size:14px}
    QPushButton#primary:hover{background:#bc160b;border-color:#f5361b}
    QPushButton#primary:pressed{background:#710905}
    QPushButton#primary:disabled{background:#1e1716;color:#90817b;border-color:#351a17}
    QFrame#rail QPushButton#nav:checked{background:transparent;color:#fff8f2;border:1px solid transparent}
    QMenu,QTabWidget::pane{background:#1c1110;border:1px solid #522722;border-radius:8px}
    QMenu::item{padding:9px 18px}
    QMenu::item:selected,QTabBar::tab:selected{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #68110a,stop:1 #270c09);color:#fffbf7}
    QTabBar::tab{background:#181110;padding:10px 15px;border-top-left-radius:7px;border-top-right-radius:7px}
    QPushButton::menu-indicator{width:0}
    QToolTip{background:#251412;color:#f1ebe8;border:1px solid #63211b;padding:6px}
    QFrame#strip{background:#100909;border-bottom:1px solid #46130f}
    """
    )


def font(px, weight=500):
    f = QFont("Segoe UI")
    f.setPixelSize(int(px))
    f.setWeight(QFont.Weight(weight))
    return f


def gradient(x, y, x1, y1, *stops):
    g = QLinearGradient(x, y, x1, y1)
    for t, col in stops:
        g.setColorAt(t, QColor(col))
    return g


def halo(p, x, y, r, color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    g = QRadialGradient(x, y, r)
    g.setColorAt(0, c)
    c.setAlpha(0)
    g.setColorAt(1, c)
    p.setPen(NO)
    p.setBrush(g)
    p.drawEllipse(QPointF(x, y), r, r)


def poly(p, xy, color):
    p.setPen(NO)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in xy]))


def star(p, x, y, r, color):
    poly(
        p,
        [
            (
                x + r * cos(a * pi / 4) * (1 if a % 2 == 0 else 0.30),
                y + r * sin(a * pi / 4) * (1 if a % 2 == 0 else 0.30),
            )
            for a in range(8)
        ],
        color,
    )


def mark(p, x, y, size):
    p.save()
    p.translate(x, y)
    p.scale(size / 100, size / 100)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    poly(p, [(2, 23), (42, 41), (46, 92), (5, 73)], "#d51b0c")
    poly(p, [(54, 92), (58, 41), (98, 23), (95, 73)], INK)
    star(p, 50, 21, 21, "#ffffff")
    p.restore()


# Custom angular wordmark drawn as vector outlines in logical pixels.
def lettering(p, x, y, w, shine=1.0):
    p.save()
    p.translate(x, y)
    p.scale(w / 354, w / 354)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    offset = 0

    def metal(path):
        nonlocal offset
        p.fillPath(
            path,
            gradient(0, 0, 0, 43, (0, "#ffffff"), (0.48, "#f1f0ee"), (1, "#bdb8b5")),
        )
        if 0 < shine < 1:
            at = -72 + 510 * shine - offset
            p.fillPath(
                path,
                gradient(
                    at - 50,
                    0,
                    at + 50,
                    31,
                    (0, "#00af5941"),
                    (0.22, "#38a65b45"),
                    (0.45, "#eafff1d7"),
                    (0.53, "#ffffff"),
                    (0.8, "#36c07055"),
                    (1, "#00c07055"),
                ),
            )
        p.translate(61, 0)
        offset += 61

    def glyph(outer, inner=None):
        path = QPainterPath()
        for points in [outer, inner]:
            if points:
                path.addPolygon(QPolygonF([QPointF(a, b) for a, b in points]))
                path.closeSubpath()
        metal(path)

    glyph(
        [
            (0, 0),
            (44, 0),
            (52, 8),
            (52, 22),
            (45, 29),
            (39, 29),
            (53, 43),
            (37, 43),
            (23, 29),
            (12, 29),
            (12, 43),
            (0, 43),
        ],
        [(12, 10), (38, 10), (40, 12), (40, 18), (38, 20), (12, 20)],
    )
    glyph(
        [(-5, 43), (18, 0), (34, 0), (57, 43), (43, 43), (39, 35), (13, 35), (9, 43)],
        [(18, 25), (26, 10), (34, 25)],
    )
    glyph(
        [
            (0, 43),
            (0, 0),
            (13, 0),
            (40, 26),
            (40, 0),
            (52, 0),
            (52, 43),
            (40, 43),
            (12, 16),
            (12, 43),
        ]
    )
    glyph(
        [(0, 9), (9, 0), (43, 0), (52, 9), (52, 34), (43, 43), (9, 43), (0, 34)],
        [
            (12, 13),
            (15, 10),
            (37, 10),
            (40, 13),
            (40, 30),
            (37, 33),
            (15, 33),
            (12, 30),
        ],
    )
    b = QPainterPath()
    for pts in [
        [
            (0, 0),
            (44, 0),
            (51, 7),
            (51, 17),
            (46, 22),
            (52, 27),
            (52, 36),
            (45, 43),
            (0, 43),
        ],
        [(12, 9), (37, 9), (39, 11), (39, 15), (37, 17), (12, 17)],
        [(12, 26), (38, 26), (40, 28), (40, 32), (38, 34), (12, 34)],
    ]:
        b.addPolygon(QPolygonF([QPointF(a, c) for a, c in pts]))
        b.closeSubpath()
    metal(b)
    glyph(
        [
            (0, 0),
            (49, 0),
            (49, 10),
            (12, 10),
            (12, 17),
            (44, 17),
            (44, 26),
            (12, 26),
            (12, 33),
            (49, 33),
            (49, 43),
            (0, 43),
        ]
    )
    p.restore()


def portrait():
    # Cache the contrast-enhanced display layer, keeping the supplied artwork intact.
    src = QImage(str(BASE / "moon.jpg"))
    if src.isNull():
        raise ValueError("Не удалось открыть встроенный фон.")
    pix = QPixmap.fromImage(src)
    p = QPainter(pix)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
    p.setOpacity(0.84)
    p.drawImage(0, 0, src)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    p.setOpacity(1)
    p.fillRect(
        pix.rect(),
        gradient(
            0,
            0,
            0,
            pix.height(),
            (0, "#cf8b45"),
            (0.17, "#f7dc68"),
            (0.255, "#fff379"),
            (0.40, "#e6ab41"),
            (1, "#a64c27"),
        ),
    )
    p.fillRect(
        pix.rect(),
        gradient(
            0,
            0,
            pix.width(),
            0,
            (0, "#cfb575"),
            (0.31, "#eced72"),
            (0.54, "#ffffd3"),
            (0.72, "#ffffff"),
            (1, "#e6d9ac"),
        ),
    )
    p.end()
    return pix


class Sky(QWidget):
    def __init__(self):
        super().__init__()
        from cicada import Cicada, resting_jade

        self.insect = Cicada()
        self.moon = Moon()
        self.reflections = Reflections()
        self.reset_response()

        self.art = portrait()
        self.jade = resting_jade()
        self.sparkle = QTimer(self)
        self.sparkle.setTimerType(Qt.TimerType.PreciseTimer)
        self.sparkle.setSingleShot(True)
        self.sparkle.timeout.connect(self.tick)
        self.pose_time = 0.0
        self.static_capture = False
        self.depth = QPointF()
        self.drift = QPointF()
        self.last_twinkle = -1.0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.lights = [(0.082, 0.25), (0.417, 0.64), (0.872, 0.11), (0.617, 0.895)]
        self.frame = None
        rng = Random(311)
        self.stars = [
            (rng.random(), rng.random(), rng.random(), rng.randint(48, 170))
            for _ in range(122)
        ]

    def render_sky(self, w, h, dpr):
        pix = QPixmap(round(w * dpr), round(h * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(QColor(BG))
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(
            0,
            0,
            w,
            h,
            gradient(0, 0, w, h, (0, "#1b0805"), (0.6, "#0a0605"), (1, "#080606")),
        )
        aw = max(w * 0.655, h * 0.88)
        ah = aw * 4 / 3
        ax = w * 0.244 - aw * 0.49
        ay = min(-1, h * 0.31 - ah * 0.237)
        target = QRectF(ax, ay, aw, ah)
        p.drawPixmap(target, self.art, QRectF(self.art.rect()))
        p.fillRect(
            0,
            0,
            w,
            h,
            gradient(
                0,
                0,
                0,
                h,
                (0, "#95140403"),
                (0.24, "#00140403"),
                (0.46, "#00140403"),
                (1, "#800e0302"),
            ),
        )
        # Edge fades keep the illustration separate from the controls.
        p.fillRect(
            0,
            0,
            w,
            h,
            gradient(
                0,
                0,
                w,
                0,
                (0, "#70100402"),
                (0.17, "#000a0605"),
                (0.33, "#000a0605"),
                (0.45, "#450a0605"),
                (0.56, "#ff0a0605"),
                (1, "#090606"),
            ),
        )
        p.fillRect(
            0,
            0,
            w,
            h,
            gradient(
                0,
                0,
                0,
                h,
                (0, "#bf0c0302"),
                (0.14, "#000c0302"),
                (0.62, "#000c0302"),
                (1, "#ec0b0302"),
            ),
        )
        halo(p, w * 0.735, h * 0.39, h * 0.62, "#b70c05", 27)
        for sx, sy, r, a in self.stars:
            if (0.48 < sx < 0.956 and 0.15 < sy < 0.87) or (
                0.14 < sx < 0.37 and 0.19 < sy < 0.94
            ):
                continue
            x, y = sx * w, sy * h
            if (
                abs(x - ax - aw * 1036 / 1440) < aw * 0.085
                and abs(y - ay - aw * 487 / 1440) < aw * 0.083
            ):
                continue
            p.setPen(NO)
            p.setBrush(QColor(255, 127, 83, a))
            p.drawEllipse(QPointF(x, y), r + 0.15, r + 0.15)
            if r > 0.962:
                halo(p, x, y, 10, "#ff310e", 74)
                star(p, x, y, 4.2, INK)
        self.orb = (ax + aw * 1036 / 1440, ay + aw * 487 / 1440)
        p.end()
        # Work in the supplied painting's coordinates. The localized layers use
        # the already composited, color-graded screen pixels for seamless edges.
        self.origin = QPointF(ax, ay)
        self.unit = aw / 1440
        self.hair = BackHair(pix, self.origin, self.unit)

        def region_for(bounds):
            x, y, x2, y2 = bounds
            return (
                QRectF(
                    self.origin + QPointF(x, y) * self.unit,
                    self.origin + QPointF(x2, y2) * self.unit,
                )
                .adjusted(-16, -12, 16, 12)
                .toAlignedRect()
            )

        self.moon_areas = [region_for(bounds) for bounds in self.moon.regions]
        self.light_area = region_for((700, 300, 1180, 760))
        self.layers = []
        for x, y, rx, ry in [
            (1036, 487, 102, 84),
            (815, 387, 34, 53),
            (888, 472, 40, 43),
        ]:
            center = self.origin + QPointF(x, y) * self.unit
            rx *= self.unit
            ry *= self.unit
            region = QRectF(center.x() - rx, center.y() - ry, rx * 2, ry * 2)
            physical = QRectF(
                region.topLeft() * dpr, region.size() * dpr
            ).toAlignedRect()
            patch = pix.copy(physical)
            alpha = QPixmap(patch.size())
            alpha.fill(Qt.GlobalColor.transparent)
            a = QPainter(alpha)
            a.drawPixmap(
                0,
                0,
                patch.width(),
                patch.height(),
                patch,
                0,
                0,
                patch.width(),
                patch.height(),
            )
            a.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            a.scale(alpha.width(), alpha.height())
            mask = QRadialGradient(0.5, 0.5, 0.5)
            mask.setColorAt(0.74, QColor(0, 0, 0, 255))
            mask.setColorAt(1, QColor(0, 0, 0, 0))
            a.fillRect(QRectF(0, 0, 1, 1), mask)
            a.end()
            # Pure translation of a pixmap is rounded to physical pixels by
            # Qt's raster fast path. Cache a 3x sampling grid just for each
            # sprite so fractional shifts and small rotations are filtered.
            # Odd scale preserves the center of the original pixels.
            alpha = alpha.scaled(
                alpha.size() * 3,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            alpha.setDevicePixelRatio(dpr * 3)
            margin = max(16, 13 * self.unit)
            self.layers.append(
                (
                    alpha,
                    QPointF(physical.topLeft()) / dpr,
                    region.adjusted(-margin, -margin, margin, margin).toAlignedRect(),
                )
            )
        return pix

    def motion_state(self):
        active = (
            self.isVisible()
            and self.window().isActiveWindow()
            and not self.window().isMinimized()
            and self.studio.motion
            and not self.studio.closing
            and not self.studio.entrance.active
        )
        if active and not self.sparkle.isActive():
            self.deadline = time.monotonic()
            self.schedule_frame()
            self.animate_lights()
        elif not active:
            self.pause_motion()

    def pause_motion(self):
        # Keep the last drawn pose, including when switching to another app.
        self.sparkle.stop()

    def schedule_frame(self):
        hz = self.screen().refreshRate() or 60.0
        self.period = 1.0 / min(120.0, max(24.0, hz))
        self.deadline += self.period
        self.sparkle.start(max(1, round(1000 * (self.deadline - time.monotonic()))))

    def tick(self):
        # Accumulate fractional deadlines rather than assuming an integer
        # millisecond period. Skip missed frames instead of rushing to catch up.
        now = time.monotonic()
        late = max(0.0, now - self.deadline)
        skipped = int(late / self.period)
        self.deadline += skipped * self.period
        elapsed = min(0.05, self.period * (1 + skipped))
        self.pose_time += elapsed
        cursor = self.mapFromGlobal(QCursor.pos())
        if self.rect().contains(cursor):
            target = QPointF(
                2 * cursor.x() / self.width() - 1, 2 * cursor.y() / self.height() - 1
            )
        else:
            target = QPointF()
        self.follow(target, elapsed)
        self.respond(cursor, elapsed)
        self.schedule_frame()
        self.animate_lights()

    def follow(self, target, elapsed):
        # A critically damped spring follows the mouse without overshooting.
        prev = self.depth
        diff = prev - target
        if diff.manhattanLength() < 0.001 and self.drift.manhattanLength() < 0.012:
            return
        rate = 15.0
        decay = exp(-rate * elapsed)
        impulse = self.drift + diff * rate
        self.depth = target + (diff + impulse * elapsed) * decay
        self.drift = (self.drift - impulse * (rate * elapsed)) * decay
        self.update(0, 0, int(self.width() * 0.57) + 1, self.height())
        self.last_twinkle = -1

    def reset_response(self):
        self.attention = self.turn = 0.0

    def respond(self, cursor, elapsed):
        if not hasattr(self, "orb"):
            return
        # The trigger is the centre of the resting orbit. The lift and
        # banking cannot feed back into the proximity measurement.
        camera = QTransform()
        self.camera(camera)
        distance = QPointF(cursor) - camera.map(QPointF(*self.orb))
        radius = max(78.0, 154 * self.unit)
        x, y = distance.x() / radius, distance.y() / radius
        proximity = smooth((1 - hypot(x, y)) / 0.69)
        target = proximity * tanh(4.2 * x + 1.4 * y - 0.22)
        self.turn += (target - self.turn) * (1 - exp(-10 * elapsed))
        rate = 7.6 if proximity > self.attention else 5.2
        self.attention += (proximity - self.attention) * (1 - exp(-rate * elapsed))
        if not proximity and self.attention < 0.0005:
            self.reset_response()

    def animate_lights(self):
        if not hasattr(self, "layers"):
            return
        # Keep the frequent Windows backing-store flush local to the
        # portrait. The dim corner stars need a much slower cadence.
        if self.pose_time - self.last_twinkle >= 1 / 25 - 1e-6:
            self.last_twinkle = self.pose_time
            for area in self.moon_areas:
                self.update(area)
            for x, y in self.lights:
                self.update(
                    round(x * self.width()) - 26, round(y * self.height()) - 24, 52, 48
                )
        self.update(self.light_area)
        self.update(self.hair.area.adjusted(-10, -10, 10, 10))
        for _, _, area in self.layers:
            self.update(area.adjusted(-9, -10, 9, 10))

    def motion_frame(self, p, t, dirty=None, show_orb=True, source=None, power=1.0):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Foreground lights travel farther than the distant portrait.
        # Keep the same clear area around the title on the captured and live menu.
        actions = getattr(self, "actions", None)
        clear = (
            actions.geometry().adjusted(-24, -24, 24, 24)
            if actions is not None
            else None
        )
        for i, (sx, sy) in enumerate(self.lights):
            if clear is not None and clear.contains(
                round(sx * self.width()), round(sy * self.height())
            ):
                continue
            x = sx * self.width() - self.depth.x() * (7.6 if i % 2 else 6.2)
            y = sy * self.height() - self.depth.y() * (5.2 if i % 2 else 4.3)
            if dirty is not None and not dirty.intersects(
                QRectF(x - 16, y - 16, 32, 32).toAlignedRect()
            ):
                continue
            strength = (1 + sin(t * 1.65 + i * 1.72)) * 0.5
            halo(p, x, y, 14, "#ff401d", int(46 + 82 * strength))
            star(p, x, y, 3.5 + strength * 2.15, "#fff4de")
        self.camera(p)
        if dirty is None or any(dirty.intersects(a) for a in self.moon_areas):
            p.save()
            p.translate(self.origin)
            p.scale(self.unit, self.unit)
            self.moon.paint(p, t)
            p.restore()
        self.hair.paint(p, t)
        if show_orb:
            self.paint_orb(p, t)
        # The two free locks pivot at their roots, with a small lag at the tips.
        angles = self.hair_angles(t)
        for (patch, point, _), x, y, angle in (
            (self.layers[1], 796, 324, angles[0]),
            (self.layers[2], 839, 495, angles[1]),
        ):
            pivot = self.origin + QPointF(x, y) * self.unit
            p.save()
            p.translate(pivot)
            p.rotate(angle)
            p.drawPixmap(point - pivot, patch)
            p.restore()

        self.flight_light(p, t, source, power, angles)

    @staticmethod
    def hair_angles(t):
        return (
            2.1 * sin(1.19 * t) + 0.47 * sin(2.4 * t),
            3.8 * sin(1.19 * t - 0.74) + 1.2 * sin(2.16 * t),
        )

    def flight_light(self, p, t, source, power, angles):
        if power > 0:
            if source is None:
                pos = QPointF(1036, 487) + self.orb_offset(t) / self.unit
            else:
                camera = QTransform()
                self.camera(camera)
                pos = (camera.inverted()[0].map(source) - self.origin) / self.unit
            p.save()
            p.translate(self.origin)
            p.scale(self.unit, self.unit)
            self.reflections.paint(p, pos, t, self.attention, power, angles)
            p.restore()

    def orb_offset(self, t):
        return (
            QPointF(
                1.9 * sin(0.92 * t) + 7 * self.turn,
                -2 + 8.8 * sin(1.47 * t) - 14 * self.attention,
            )
            * self.unit
        )

    def paint_orb(self, p, t):
        p.save()
        offset = self.orb_offset(t)
        patch, point, _ = self.layers[0]
        # Keep the heavier aureole anchored over the palm. At full lift
        # only the insect rises out of its centre, leaving no second arc
        # from the stationary underpainting. Blend after hiding the old pose.
        mix = smooth(self.attention / 0.46)
        lift = offset * (0.88 * smooth((self.attention - 0.2) / 0.8))
        ring = QPointF(*self.orb) + offset - lift
        p.drawPixmap(point + offset - lift, patch)
        x, y = ring.x(), ring.y()
        halo(
            p,
            x,
            y,
            83 * self.unit,
            "#fff7a1",
            int(58 + 31 * cos(1.47 * t)),
        )
        p.setOpacity(0.9 * (1 - mix))
        r = 32 * self.unit
        p.drawPixmap(
            QRectF(x - r, y - r, 2 * r, 2 * r),
            self.jade,
            QRectF(self.jade.rect()),
        )
        if mix > 0:
            # Replace just the painted silhouette, retaining its original halo.
            p.translate(x, y)
            p.scale(self.unit, self.unit)
            p.setOpacity(mix)
            core = QRadialGradient(0, 0, 48)
            core.setColorAt(0, QColor("#fff5a0"))
            core.setColorAt(0.65, QColor("#ffd96c"))
            core.setColorAt(1, QColor(255, 199, 62, 0))
            p.fillRect(QRectF(-48, -48, 96, 96), core)
            p.translate(lift / self.unit)
            opening = smooth((self.attention - 0.15) / 0.85)
            self.insect.paint(
                p,
                t,
                0.39 * opening,
                t * 6.4,
                14 * self.turn,
                25 + (34 * self.turn - 7 * opening) * mix,
                0.7 * opening,
                mix,
                0.29 * opening,
                with_aura=False,
            )
        p.restore()

    def cicada_center(self):
        center = QPointF(*self.orb) + self.orb_offset(self.pose_time)
        camera = QTransform()
        self.camera(camera)
        return camera.map(center)

    def camera(self, p):
        # A narrow overscan keeps the picture edge outside the viewport.
        # Apply the same transform to the portrait, hair and cicada.
        p.translate(-4.5 - 3.1 * self.depth.x(), -3.2 - 2.1 * self.depth.y())
        p.scale(1 + 15 / self.width(), 1 + 6.4 / self.height())

    def paintEvent(self, e):
        key = (self.width(), self.height(), self.devicePixelRatioF())
        if self.frame is None or self.key != key:
            self.frame = self.render_sky(*key)
            self.key = key
        p = QPainter(self)
        split = int(self.width() * 0.57)
        if e.rect().right() >= split:
            p.save()
            p.setClipRect(split, 0, self.width() - split, self.height())
            p.drawPixmap(0, 0, self.frame)
            p.restore()
        if e.rect().left() < split:
            p.save()
            p.setClipRect(0, 0, split, self.height())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self.camera(p)
            p.drawPixmap(0, 0, self.frame)
            p.restore()
        if not self.static_capture:
            self.motion_frame(p, self.pose_time, e.region())
        p.end()


class Title(QWidget):
    blank = False

    def paintEvent(self, e):
        if not self.blank:
            p = QPainter(self)
            self.draw(p)
            p.end()

    def draw(self, p, t=2.0):
        p.save()
        w, h = self.width(), self.height()
        span = min(w * 0.87, h * 3.35)
        x = (w - span) / 2
        y = (h - span * 0.223) / 2
        lettering(p, x, y, span, smooth((t - 0.72) / 1.08))
        cy = y + span * 0.19
        f = font(span * 0.042, 600)
        p.setFont(f)
        p.setPen(QColor("#e1321b"))
        alpha = p.opacity()
        spacing = span * (0.016 + 0.013 * smooth((t - 0.58) / 1.02))
        metrics = p.fontMetrics()
        widths = [metrics.horizontalAdvance(c) for c in "STUDIO"]
        left = (w - sum(widths) - 5 * spacing) / 2
        for i, (c, width) in enumerate(zip("STUDIO", widths)):
            k = smooth((t - 0.60 - i * 0.084) / 0.48)
            p.setOpacity(alpha * k)
            p.drawText(QRectF(left - 3, cy - 18 + (1 - k) * 3, width + 6, 36), C, c)
            left += width + spacing
        p.setOpacity(alpha * smooth((t - 0.66) / 0.72))
        for a, b in [(x, x + span * 0.29), (w - x, w - x - span * 0.29)]:
            p.fillRect(
                QRectF(min(a, b), cy, abs(a - b), 1),
                gradient(a, 0, b, 0, (0, "#0092110c"), (1, "#d6ef1d0f")),
            )
        p.restore()


class Action(QPushButton):
    """Only animate the small hovered control. There is no frame loop at rest."""

    def __init__(self, studio, i, kind):
        super().__init__()
        self.studio = studio
        self.i = i
        self.kind = kind
        self.label, self.symbol, self.desc = (
            MODES[i - 1] if i else ("Главная", "house", "")
        )
        self.setAccessibleName(self.label)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hover = 0.0
        self.current = False
        self.busy = False
        self.pending = False
        self.anim = QPropertyAnimation(self, b"amount", self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.setDuration(190)
        self.clicked.connect(lambda: studio.switch(i))
        self.setToolTip(self.label + "   ·   Ctrl+" + str(i))
        self.feedback = None
        self.gesture = timeline(self, 460, lambda _: self.update())
        self.arr = icon("arrow-right", "#ce3927")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self):
        return QSize(425, 93) if self.kind == "card" else QSize(163, 49)

    def get_amount(self):
        return self.hover

    def set_amount(self, x):
        self.hover = x
        self.update()

    amount = pyqtProperty(float, get_amount, set_amount)

    def change(self, t):
        self.anim.stop()
        if not self.studio.motion:
            self.set_amount(t)
            return
        self.anim.setStartValue(self.hover)
        self.anim.setEndValue(t)
        self.anim.start()

    def draw_symbol(self, p, x, y, size):
        symbol(
            p,
            self.i,
            QRectF(x, y, size, size),
            "#ff3820" if self.kind == "card" else "#f5f2ed",
            self.gesture.currentValue(),
            self.feedback.tick() if self.feedback else 0.0,
        )

    def enterEvent(self, e):
        if self.studio.motion and self.i:
            self.gesture.start()
        self.change(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.change(0.0)
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        k = max(
            self.hover,
            0.85
            if self.hasFocus()
            and self.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
            else 0,
        )
        if self.isDown():
            k = 0.65
        if self.kind == "shortcut":
            if self.isChecked() or k:
                p.setPen(NO)
                p.setBrush(
                    QColor("#460b06")
                    if self.isChecked()
                    else QColor(200, 40, 15, int(46 * k))
                )
                p.drawRoundedRect(QRectF(1, 2, w - 2, h - 4), 9, 9)
            self.draw_symbol(p, 9, h / 2 - 9, 18)
            p.setFont(font(14, 600))
            p.setPen(QColor(INK))
            p.drawText(QRectF(34, 0, w - 34, h), LEFT, "Гайд")
        elif self.kind == "guide":
            width = min(259, w - 15)
            left = w - width - 7
            mid = h / 2
            p.fillRect(
                QRectF(8, mid, left - 28, 1),
                gradient(8, 0, left, 0, (0, "#007c160a"), (1, "#912215")),
            )
            star(p, left - 22, mid, 4, "#e4321b")
            p.setPen(QPen(QColor(144 + int(k * 85), 38, 19), 1))
            p.setBrush(gradient(left, 0, w, h, (0, "#220c09"), (1, "#140908")))
            p.drawRoundedRect(QRectF(left, 4, width, h - 8), 12, 12)
            if k:
                p.setPen(NO)
                p.setBrush(QColor(221, 23, 4, int(36 * k)))
                p.drawRoundedRect(QRectF(left, 4, width, h - 8), 12, 12)
            self.draw_symbol(p, left + 15, int(mid) - 10, 21)
            p.setPen(QColor("#fff6ef"))
            p.setFont(font(14, 600))
            p.drawText(QRectF(left + 47, 0, width - 72, h), LEFT, self.label)
            self.arr.paint(p, round(w - 43 + 4 * k), int(mid) - 9, 18, 18)
        elif self.kind == "card":
            r = QRectF(7, 7, w - 14, h - 14)
            if k:
                for j in range(1, 7):
                    p.setPen(QPen(QColor(252, 22, 4, int((7 - j) * 3 * k)), 1.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(r.adjusted(-j, -j, j, j), 15 + j, 15 + j)
            p.setBrush(
                gradient(0, 0, w, h, (0, "#290d0a"), (0.6, "#1d0d0b"), (1, "#150b0a"))
            )
            p.setPen(
                QPen(QColor(101 + int(k * 133), 25 + int(k * 18), 16 + int(k * 10)), 1)
            )
            p.drawRoundedRect(r, 15, 15)
            if k:
                p.setPen(NO)
                p.setBrush(QColor(224, 18, 3, int(22 * k)))
                p.drawRoundedRect(r, 15, 15)
            side = min(48, h - 31)
            x = 23
            p.setBrush(QColor(239, 16, 2, 34 + int(k * 25)))
            p.setPen(QColor(245, 36, 9, 82 + int(k * 76)))
            p.drawRoundedRect(QRectF(x, (h - side) / 2, side, side), 12, 12)
            self.draw_symbol(p, int(x + side / 2 - 13), h // 2 - 13, 26)
            tx = x + side + 16
            p.setPen(QColor(INK))
            p.setFont(font(18, 600))
            p.drawText(QRectF(tx, h / 2 - 24, w - tx - 56, 26), LEFT, self.label)
            p.setFont(font(13))
            p.setPen(QColor("#bbb0aa"))
            desc = (
                "Требуется внимание"
                if self.pending
                else ("Идёт обработка…" if self.busy else self.desc)
            )
            p.drawText(
                QRectF(tx, h / 2 + 3, w - tx - 52, 20),
                LEFT,
                p.fontMetrics().elidedText(
                    desc, Qt.TextElideMode.ElideRight, w - tx - 53
                ),
            )
            self.arr.paint(p, round(w - 52 + 5 * k), h // 2 - 10, 20, 20)
        elif self.kind == "brand":
            mark(p, 15, (h - 31) / 2, 31)
            p.setFont(font(16, 600))
            p.setPen(QColor("#ffffff" if k else "#f7f4f1"))
            p.drawText(QRectF(55, 0, w - 55, h), LEFT, "Ranobe Studio")
        else:
            if k:
                p.setPen(NO)
                p.setBrush(QColor(230, 19, 3, int(22 * k)))
                p.drawRoundedRect(QRectF(2, 6, w - 4, h - 12), 9, 9)
            p.setOpacity(1 if self.current else 0.72 + 0.28 * k)
            p.setFont(font(14, 600))
            p.setPen(QColor(INK))
            x = (w - p.fontMetrics().horizontalAdvance(self.label) - 28) // 2
            self.draw_symbol(p, x, h // 2 - 10, 20)
            p.drawText(QRectF(x + 28, 0, w - x - 28, h), LEFT, self.label)
        if self.feedback:
            area = (
                QRectF(24, h - 10, w - 48, 3)
                if self.kind == "card"
                else QRectF(14, h - 8, w - 28, 3)
            )
            self.feedback.paint(p, area, self.busy)
        if self.busy or self.pending:
            hue = "#ffca82" if self.pending else "#93eada"
            p.setOpacity(1)
            halo(p, w - 14, 13, 9, hue, 70)
            p.setBrush(QColor(hue))
            p.drawEllipse(QPointF(w - 14, 13), 3, 3)
        p.end()
