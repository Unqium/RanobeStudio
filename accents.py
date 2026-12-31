"""Short, local animations for the Studio navigation controls."""

from math import pi, sin, exp
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QFrame


def smooth(x):
    x = max(0.0, min(x, 1.0))
    return x * x * (3 - 2 * x)


def timeline(parent, ms, update):
    anim = QVariantAnimation(parent)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(ms)
    anim.valueChanged.connect(update)
    return anim


class TabRail(QFrame):
    """The buttons stay put. Only the single background moves between them."""

    def __init__(self):
        super().__init__()
        self.target = None
        self.start_rect = QRectF()
        self.glide = timeline(self, 205, lambda _: self.update())
        self.glide.finished.connect(self.update)

    def indicator(self):
        if self.target is None:
            return QRectF()
        end = QRectF(self.target.geometry())
        if self.glide.state() == self.glide.State.Stopped:
            return end
        t = self.glide.currentValue()
        old = self.start_rect
        amount = smooth(t)
        x = old.x() + (end.x() - old.x()) * amount
        width = old.width() + (end.width() - old.width()) * amount
        extra = min(abs(end.x() - old.x()) * 0.09, 21) * sin(pi * t) ** 2
        return QRectF(x - extra, end.y(), width + 2 * extra, end.height())

    def select(self, tab, animate):
        origin = self.indicator()
        self.glide.stop()
        self.target = tab
        if animate and tab and not origin.isEmpty() and self.isVisible():
            self.start_rect = origin
            self.glide.start()
        self.update()

    def resizeEvent(self, e):
        self.glide.stop()
        super().resizeEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.target is None:
            return
        r = self.indicator()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(230, 19, 3, 38))
        p.drawRoundedRect(r.adjusted(2, 6, -2, -6), 9, 9)
        x = r.center().x()
        y = r.bottom() - 1
        radius = r.width() * 0.4
        g = QLinearGradient(x - radius, y, x + radius, y)
        for k, c in [(0, "#00ca160e"), (0.5, "#ff3218"), (1, "#00ca160e")]:
            g.setColorAt(k, QColor(c))
        p.fillRect(QRectF(x - radius, y - 1, 2 * radius, 2), g)
        p.end()


def symbol(p, index, box, color, phase=0.0, check=0.0):
    # All poses use the same paths, including the first and last hover frame.
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(box.topLeft())
    p.scale(box.width() / 24, box.height() / 24)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def stroke(points, ink=color, width=1.85):
        path = QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:
            if len(pt) == 2:
                path.lineTo(*pt)
            else:
                path.quadTo(*pt)
        p.strokePath(
            path,
            QPen(
                QColor(ink),
                width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            ),
        )

    u = sin(pi * phase) ** 2
    opacity = p.opacity()
    p.setOpacity(opacity * (1 - smooth(check * 3)))
    if index in (1, 5):
        d = 1 if index == 1 else -1
        y = (14 if index == 1 else 4) + d * (2.5 * u - 1.5 * sin(2 * pi * phase) * u)
        stroke([(3, 15), (3, 20), (21, 20), (21, 15)])
        stroke([(12, y - 11 * d), (12, y)])
        stroke([(7.7, y - 4.3 * d), (12, y), (16.3, y - 4.3 * d)])
    elif index == 2:
        stroke(
            [
                (3, 7),
                (3, 17),
                (12, 22),
                (21, 17),
                (21, 7),
                (12, 2),
                (3, 7),
                (12, 12),
                (21, 7),
            ]
        )
        stroke([(12, 12), (12, 22)])
        # Fold the two lids away from the seam, keeping the hinges fixed.
        for side in (-1, 1):
            x = 7.5 + 6.2 * side * u
            y = 4.5 - 3.8 * u
            anchor = (3, 7) if side < 0 else (12, 2)
            stroke(
                [anchor, (x, y), (x + 9, y + 5), (anchor[0] + 9, anchor[1] + 5)],
                width=1.55,
            )
    elif index == 3:
        dx = 4 * u
        if u:
            stroke([(3, 20.8), (3 + dx, 20.8)], width=1.35)
        p.save()
        p.translate(dx * 0.74, -u * 1.25)
        p.rotate(4 * u)
        stroke(
            [
                (3, 21),
                (4, 15),
                (16, 3),
                (18, 1.5, 21, 5),
                (22, 6, 20.5, 7.5),
                (8, 20),
                (3, 21),
            ]
        )
        stroke([(13, 6), (18, 11)])
        p.restore()
    elif index == 4:
        for side in (-1, 1):
            x = 12 + side * (9.6 + 0.9 * u)
            stroke(
                [
                    (12, 6),
                    (12 + 4 * side, 3 - u, x, 4 - u),
                    (x, 18 - u),
                    (12 + 5 * side, 17 - u, 12, 20),
                    (12, 6),
                ]
            )
        if u:
            x = 12 + 5.8 * sin(2 * pi * phase) * u
            stroke([(12, 20), (x, 16), (x, 3 - u), (12, 6)], width=1.22)
    if check > 0:
        p.setOpacity(opacity * smooth(check * 3))
        g = QRadialGradient(12, 12, 16)
        g.setColorAt(0, QColor("#5894ffce"))
        g.setColorAt(1, QColor("#0081ffcd"))
        p.fillRect(QRectF(-4, -4, 32, 32), g)
        a, b = min(1, check * 3), max(0, (check * 3 - 1) / 2)
        stroke(
            [
                (4, 12),
                (4 + 5 * a, 12 + 5 * a),
                (4 + 5 * a + 11 * b, 12 + 5 * a - 11 * b),
            ],
            "#99ffcf",
            2.5,
        )
    p.restore()


class Feedback:
    """One result per workspace. Reaching the final chapter alone is not success."""

    def __init__(self, studio, actions):
        self.host = studio
        self.actions = actions
        for action in actions:
            action.feedback = self
        self.progress = 0.0
        self.phase = None
        self.level = self.clock = 0.0
        self.flight = QTimer(studio)
        self.flight.setTimerType(Qt.TimerType.PreciseTimer)
        self.flight.setInterval(16)
        self.flight.timeout.connect(self.flap)
        self.anim = timeline(studio, 1050, self.advance)
        self.reset = QTimer(studio)
        self.reset.setSingleShot(True)
        self.fade = timeline(studio, 190, self.fade_step)
        self.fade.finished.connect(self.clear)
        self.reset.timeout.connect(self.dismiss)
        self.visibility = 1.0
        self.anim.finished.connect(lambda: self.reset.start(1250))

    def sync(self):
        active = (
            self.host.motion
            and self.host.isActiveWindow()
            and not self.host.isMinimized()
            and not self.host.closing
            and not self.host.entrance.active
            and self.phase is None
            and any(a.busy and a.isVisible() for a in self.actions)
        )
        if active and not self.flight.isActive():
            self.last = monotonic()
            self.flight.start()
        elif not active:
            self.flight.stop()

    def flap(self):
        self.sync()
        if not self.flight.isActive():
            return
        now = monotonic()
        dt = min(0.08, now - self.last)
        self.last = now
        self.clock += dt
        self.level += (self.progress - self.level) * (1 - exp(-14 * dt))
        self.repaint()

    def repaint(self):
        for action in self.actions:
            action.update()

    def dismiss(self):
        if self.host.motion:
            self.fade.start()
        else:
            self.clear()

    def fade_step(self, t):
        self.visibility = 1 - smooth(t)
        self.repaint()

    def clear(self):
        self.anim.stop()
        self.reset.stop()
        self.fade.stop()
        self.visibility = 1.0
        self.progress = self.level = 0.0
        self.phase = None
        self.repaint()

    def track(self, value):
        self.progress = min(1.0, max(0.0, value))
        if not self.flight.isActive():
            self.repaint()

    def advance(self, t):
        self.phase = t
        self.repaint()

    def complete(self):
        if self.host.closing:
            return
        self.anim.stop()
        self.reset.stop()
        self.fade.stop()
        self.visibility = 1.0
        if self.host.motion:
            self.advance(0.0)
            self.anim.start()
        else:
            self.advance(1.0)
            self.reset.start(1600)

    def tick(self):
        return (
            0.0
            if self.phase is None
            else self.visibility * smooth((self.phase - 0.45) / 0.28)
        )

    def paint(self, p, area, busy):
        if self.phase is None and (
            not busy or (not self.progress and not self.host.motion)
        ):
            return
        t = self.phase or 0.0
        # Leave room for final file I/O or acknowledgement by the server.
        level = 0.91 * (self.level if self.host.motion else self.progress)
        level += (1 - level) * smooth(t / 0.35)
        p.save()
        p.setOpacity(self.visibility)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#63251c"))
        p.drawRoundedRect(area, 1.5, 1.5)
        fill = QRectF(area)
        fill.setWidth(area.width() * level)
        p.setBrush(QColor("#ff462a"))
        p.drawRoundedRect(fill, 1.5, 1.5)
        if t:
            p.setOpacity(self.visibility * smooth((t - 0.18) / 0.3))
            p.setBrush(QColor("#80ebbd"))
            p.drawRoundedRect(fill, 1.5, 1.5)
            x = fill.x() + (-0.25 + 1.5 * smooth((t - 0.22) / 0.48)) * fill.width()
            r = area.width() * 0.22
            g = QLinearGradient(x - r, 0, x + r, 0)
            for k, c in [(0, "#00ffffff"), (0.5, "#ffffff"), (1, "#00ffffff")]:
                g.setColorAt(k, QColor(c))
            p.fillRect(fill, g)
        if self.host.motion and t < 0.61:
            from panorama import glow

            p.setOpacity(1.0)
            p.translate(
                fill.right(), area.center().y() - 3 + 0.75 * sin(3 * self.clock)
            )
            end = smooth((t - 0.3) / 0.3)
            glow(p, 0, 0, 12, "#76ffc0", 75 + 170 * sin(pi * end))
            size = (0.32 if area.width() < 160 else 0.43) * (1 - 0.55 * end)
            p.rotate(6 * sin(3 * self.clock))
            p.setOpacity(1 - end)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            frame = self.host.home.insect.miniature(self.clock)
            edge = 94 * size
            p.drawPixmap(
                QRectF(-edge / 2, -edge / 2, edge, edge), frame, QRectF(frame.rect())
            )
        p.restore()
