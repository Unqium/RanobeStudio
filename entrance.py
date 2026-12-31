"""An interactive entrance with a single scene clock and a live home-page handoff."""

from math import atan2, cos, degrees, exp, pi, sin, tau
from time import perf_counter

from appearance import NO, gradient, halo
from cicada import Cicada, radial
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPixmap, QTransform
from PyQt6.QtWidgets import QWidget

DURATION = 3.20
LAND = 2.74
MERGED = 3.16
LENGTH = 0.137


def ease(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * t * (10 + t * (6 * t - 15))


RISE = QPointF(0.088, -0.128)
APPROACH = QPointF(-0.082, -0.138)


def wing_phase(t, clock):
    # Integrate each smooth change in frequency. Never restart a stroke
    # on a speed change, a dropped frame or a pause.
    def ramp(start, end):
        u = min(1.0, max(0.0, (t - start) / (end - start)))
        return (end - start) * u**3 * (1 - 0.5 * u) + max(0.0, t - end)

    cycles = (
        0.50 * t
        + 8.55 * ramp(0.42, 0.82)
        - 2.45 * ramp(1.02, 1.42)
        + 2.55 * ramp(1.75, 2.13)
        - 6.35 * ramp(2.35, 2.72)
    )
    return 0.8 * (clock - t) + tau * cycles


def soft_limit(x, limit, width):
    """Round off a change in direction without a sudden stop."""
    blend = max(0.0, width - abs(x - limit)) / width
    return min(x, limit) - width * blend**2 / 4


def attitude(t, k, delta, resting, windup):
    # Look a little ahead along the Bezier tangent. As the insect starts
    # braking it turns upright and lets the last part of the arc carry it.
    u = soft_limit(k + 0.066, 0.68, 0.125)
    v = 1 - u
    tangent = (
        RISE * (v * v) + (delta + APPROACH - RISE) * (2 * u * v) - APPROACH * (u * u)
    )
    # Keep a leftward heading on narrow windows where the final tangent
    # can point straight down. The slight lead into the turn is intentional.
    dx = soft_limit(tangent.x(), 0.088 - 0.19 * ease(0.02, 0.64, u), 0.047)
    heading = degrees(atan2(dx, -tangent.y()))
    turn = ease(0.56, 1.01, t) * (1 - ease(1.85, 2.65, t))
    flare = sin(pi * ease(2.21, 2.74, t))
    bank = (
        -44 * sin(pi * ease(0.78, 1.88, t))
        + 33 * sin(pi * ease(1.66, 2.54, t))
        - 8 * flare
    )
    yaw = 25 + resting + 6 * windup + (heading - 25) * turn + 8 * flare
    return yaw, bank


def flight(t, center, goal, h):
    # Lift, bank towards the hand, then brake into the painted pose.
    # The body accelerates into the first downstroke and spends the
    # last few beats gliding. Do not come to a dead stop at the apex.
    u = max(0.0, min(1.0, (t - 0.68) / (LAND - 0.68)))
    k = u * u * (3 - 2 * u)
    s = 1 - k
    b = center + RISE * h
    c = goal + APPROACH * h
    return (
        center * (s**3) + b * (3 * s * s * k) + c * (3 * s * k * k) + goal * (k**3)
    ), k


class Scene:
    def __init__(self, awaken=True):
        self.awaken = awaken
        self.bug = Cicada()
        self.position = None
        self.scale = 1.0
        self.pose = (0.0, 0.0, 0.0, 25.0)
        self.shade = QPixmap(256, 256)
        self.shade.fill(Qt.GlobalColor.transparent)
        p = QPainter(self.shade)
        p.fillRect(
            self.shade.rect(),
            radial(
                128, 128, 128, (0, "#c7000000"), (0.5, "#55000000"), (1, "#00000000")
            ),
        )
        p.end()

    def capture(self, home):
        # The orb and the insect are part of the source painting. For the
        # whole flight, draw the unlit red sky across that part of the moon.
        # The animated handoff uses only the saved, original landing patch.
        self.home = home
        home.static_capture = True
        try:
            menu = home.grab()
            if self.awaken:
                title = home.title
                self.logo_pos = title.mapTo(home, QPoint())
                self.logo_rect = QRectF(
                    QPointF(self.logo_pos), QRectF(title.rect()).size()
                )
                title.blank = True
                self.under = home.grab(self.logo_rect.toRect())
        finally:
            home.title.blank = False
            home.static_capture = False
        self.goal = home.cicada_center()
        self.unit = home.unit
        camera = QTransform()
        home.camera(camera)
        center = camera.map(QPointF(*home.orb))
        r = self.unit * 190
        rect = QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r)
        dpr = menu.devicePixelRatioF()
        area = QRectF(rect.topLeft() * dpr, rect.size() * dpr).toAlignedRect()
        self.landing = menu.copy(area)
        self.landing.setDevicePixelRatio(1.0)
        self.location = area.topLeft()
        sky = QPixmap(380, 380)
        sky.fill(Qt.GlobalColor.transparent)
        p = QPainter(sky)
        p.translate(190, 190)
        p.setPen(NO)
        p.setBrush(
            gradient(
                -135, -25, 146, 23, (0, "#ff1111"), (0.53, "#ef150c"), (1, "#b80d04")
            )
        )
        p.drawRect(-190, -190, 380, 380)
        halo(p, -24, 78, 160, "#ffac34", 170)
        halo(p, 67, -36, 122, "#ff4a17", 57)
        # Match the grain of the surrounding sky; sampled once per layout.
        from random import Random

        from PyQt6.QtGui import QPen

        rng = Random(1701)
        for tone in ("#0bffde95", "#080e0000"):
            p.setPen(QPen(QColor(tone), 1))
            p.drawPoints(
                [
                    QPoint(rng.randrange(-158, 158), rng.randrange(-150, 96))
                    for _ in range(12500)
                ]
            )
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.save()
        p.rotate(-12)
        p.fillRect(
            -240,
            -240,
            480,
            480,
            gradient(
                0,
                51,
                0,
                81,
                (0, "#ff000000"),
                (0.40, "#fb000000"),
                (0.70, "#7f000000"),
                (1, "#00000000"),
            ),
        )
        p.restore()
        p.translate(0, -29)
        p.scale(1.09, 1)
        p.fillRect(
            -190,
            -190,
            380,
            420,
            radial(
                0,
                0,
                131,
                (0, "#ff000000"),
                (0.706, "#ff000000"),
                (0.76, "#f5000000"),
                (0.87, "#80000000"),
                (0.96, "#12000000"),
                (1, "#00000000"),
            ),
        )
        p.end()
        p = QPainter(menu)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(rect, sky, QRectF(sky.rect()))
        p.end()
        menu.setDevicePixelRatio(1.0)
        # Prepare the dark reveal once, using the exact first live pose.
        # The flying light is painted independently on every frame.
        self.dawn = menu.copy()
        q = QPainter(self.dawn)
        q.scale(dpr, dpr)
        self.dawn_pose = home.pose_time - max(0.0, getattr(self, "last_t", 0.0) - 1.48)
        home.motion_frame(q, self.dawn_pose, show_orb=False, power=0)
        q.end()
        return menu

    def background(self, p, w, h, menu, t):
        reveal = ease(0.19, 1.52, t)
        if reveal == 0:
            p.fillRect(0, 0, w, h, Qt.GlobalColor.black)
            return
        # Keep the actual colours of the painting. Fade the edges first,
        # leaving a soft, diminishing shadow behind the wings.
        p.save()
        dpr = p.device().devicePixelRatioF()
        p.scale(1 / dpr, 1 / dpr)
        p.drawPixmap(0, 0, self.dawn if t < 1.48 else menu)
        if t > LAND:
            landing = self.landing
            if t < MERGED:
                # The original contains the stationary insect. Cover it with
                # the floating one BEFORE fading the whole patch in, otherwise
                # the separate opacities reveal a second outline underneath.
                landing = QPixmap(self.landing)
                q = QPainter(landing)
                q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                q.setRenderHint(QPainter.RenderHint.Antialiasing)
                q.translate(-self.location)
                q.scale(dpr, dpr)
                self.home.camera(q)
                self.home.paint_orb(q, self.home.pose_time)
                q.end()
            # Bring up the warm light just ahead of the fading wings.
            p.setOpacity(ease(LAND, MERGED - 0.095, t))
            p.drawPixmap(self.location, landing)
        p.restore()
        if self.awaken and t < 1.82:
            # Replace just the wordmark, keeping the menu snapshot immutable.
            p.save()
            p.translate(self.logo_pos)
            p.fillRect(self.home.title.rect(), Qt.GlobalColor.black)
            p.drawPixmap(0, 0, self.under)
            self.home.title.draw(p, t)
            p.restore()
        # Use the same clock, subpixel hair animation and star positions
        # through the reveal and through the first unrestricted home frame.
        p.save()
        power = ease(0.85, 1.87, t)
        if t < 1.48:
            if power > 0:
                self.home.camera(p)
                a = self.dawn_pose
                angles = self.home.hair_angles(a)
                self.home.flight_light(p, a, self.position, power, angles)
        else:
            self.home.motion_frame(
                p,
                self.home.pose_time,
                show_orb=t >= MERGED,
                source=self.position if t < LAND else None,
                power=power,
            )
        p.restore()
        if reveal < 1:
            p.fillRect(0, 0, w, h, QColor(0, 0, 0, round(255 * (1 - reveal))))
        shadow = ease(0.23, 0.94, t) * (1 - ease(0.93, 1.78, t))
        if shadow > 0.002:
            radius = h * (0.327 - 0.24 * ease(0.41, 1.72, t))
            p.save()
            p.setOpacity(shadow)
            p.drawPixmap(
                QRectF(w * 0.5 - radius, h * 0.5 - radius, radius * 2, radius * 2),
                self.shade,
                QRectF(self.shade.rect()),
            )
            p.restore()

    def paint(self, p, w, h, menu, t, clock, hover):
        self.last_t = t
        if t >= MERGED:
            self.background(p, w, h, menu, t)
            self.position = self.home.cicada_center()
            self.scale = self.unit
            return
        self.goal = self.home.cicada_center()
        rest = 1 - ease(0.05, 0.81, t)
        length = min(w * 0.16, h * LENGTH)
        # Breathing, a slight recoil and a forward lift all overlap with
        # the fade. Perspective follows the flight, not the menu opacity.
        windup = exp(-(((t - 0.593) / 0.158) ** 2))
        lift = ease(0.53, 1.14, t)
        center = (
            QPointF(w * 0.5, h * 0.5)
            + QPointF(
                0.009 * sin(clock * 1.29) * rest - 0.035 * windup,
                0.026 * sin(clock * 1.94) * rest + 0.102 * windup - 0.13 * lift,
            )
            * length
        )
        pt, k = flight(t, center, self.goal, h)
        light = 0.32 * hover * rest + 0.8 * ease(0.0, 0.44, t) * (
            1 - ease(0.46, 1.67, t)
        )
        span = 0.023 + rest * (0.015 * sin(clock * 2.35) + 0.054 * hover)
        span += (
            0.25 * ease(0.01, 0.36, t)
            - 0.21 * ease(0.32, 0.54, t)
            + 0.86 * ease(0.47, 0.91, t)
        )
        span *= 1 - ease(2.19, LAND, t)
        phase = wing_phase(t, clock)
        depth = 0.73 * k + 0.27 * ease(0.77, 1.99, t)
        size = (
            length / 52 * (1 + 0.035 * hover * rest + 0.056 * windup) * (1 - depth)
            + self.unit * depth
        )
        yaw, bank = attitude(
            t, k, (self.goal - center) / h, 1.75 * sin(clock * 1.55) * rest, windup
        )
        # The body has inertia: it follows the slower banking motion.
        # Only a small fraction of each wing impulse reaches the thorax.
        stroke = sin(phase - 0.65) * span
        pt += (
            QPointF(
                0.48 * sin(t * 8.6) * span, 0.64 * cos(t * 9.5) * span + 0.19 * stroke
            )
            * size
        )
        yaw += stroke * 0.36
        self.position = pt
        self.background(p, w, h, menu, t)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.save()
        self.pose = (span, phase, bank, yaw)
        self.scale = size
        p.translate(pt)
        p.scale(size, size)
        self.bug.paint(
            p,
            clock,
            span,
            phase,
            bank,
            yaw,
            light,
            1 - ease(LAND + 0.095, MERGED, t),
            1 - ease(0.33, 0.95, depth),
        )
        p.restore()


class Entrance(QWidget):
    """Opaque sibling of the home page: no workspaces are re-rendered per frame."""

    def __init__(self, studio):
        super().__init__(studio.root)
        self.studio = studio
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Цикада. Нажмите Enter для входа или Esc для пропуска.")
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.step)
        self.scene = None
        self.first_open = True
        self.menu = None
        self.active = False
        self.playing = False
        self.elapsed = 0.0
        self.clock = 0.0
        self.hover = 0.0
        self.over = False
        self.hide()
        studio.root.installEventFilter(self)

    def eventFilter(self, obj, event):
        if self.active and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.DevicePixelRatioChange,
        ):
            self.setGeometry(obj.rect())
            self.menu = None
            self.update()
        return False

    def begin(self):
        if self.active or self.studio.index or not self.studio.motion:
            return
        self.active = True
        self.studio.exit_full.setEnabled(True)
        self.playing = False
        self.hover = self.clock = self.elapsed = 0.0
        self.over = False
        self.menu = None
        self.studio.transitions.stop()
        h = self.studio.home
        h.pause_motion()
        h.reset_response()
        h.intro = False
        h.fade.stop()
        h.effect.setEnabled(False)
        self.studio.tools.hide()
        self.scene = Scene(self.first_open)
        self.first_open = False
        self.setGeometry(self.parentWidget().rect())
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.show()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.raise_()
        self.setFocus()
        self.sync()

    def sync(self):
        if (
            not self.active
            or self.studio.closing
            or not self.isVisible()
            or self.studio.isMinimized()
            or not self.studio.isActiveWindow()
        ):
            self.timer.stop()
        elif not self.timer.isActive():
            self.last = self.due = perf_counter()
            self.timer.start(1)

    def showEvent(self, e):
        super().showEvent(e)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.sync()

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def step(self):
        if not self.active:
            return
        now = perf_counter()
        dt = min(0.15, max(0.0, now - self.last))
        self.last = now
        self.clock += dt
        self.hover += (float(self.over) - self.hover) * (1 - exp(-11 * dt))
        if self.playing:
            self.elapsed += dt
            if self.elapsed >= DURATION:
                self.finish()
                return
            if self.elapsed < 1.85 or self.menu is None:
                self.update()
            else:
                h = self.height()
                # The rest of the menu is stationary after the fade.
                for x, y in self.studio.home.lights:
                    self.update(round(x * self.width()) - 27, round(y * h) - 27, 54, 54)
                self.update(self.studio.home.light_area)
                for area in self.studio.home.moon_areas:
                    self.update(area)
                self.update(self.studio.home.hair.area.adjusted(-10, -10, 10, 10))
                for _, _, area in self.studio.home.layers[1:]:
                    self.update(area.adjusted(-10, -10, 10, 10))
                left = min(
                    self.width() * 0.5 - h * 0.28,
                    self.scene.goal.x() - self.scene.unit * 205,
                )
                top = min(h * 0.24, self.scene.goal.y() - self.scene.unit * 205)
                self.update(
                    QRectF(
                        left, top, self.width() * 0.5 + h * 0.28 - left, h * 0.76 - top
                    ).toAlignedRect()
                )
        else:
            h = self.height()
            self.update(
                QRectF(
                    self.width() * 0.5 - h * 0.34, h * 0.16, h * 0.68, h * 0.68
                ).toAlignedRect()
            )
        fps = min(
            120 if self.playing else 60, max(30, self.screen().refreshRate() or 60)
        )
        self.due += 1 / fps
        # Never schedule a burst of catch-up ticks after a slow paint.
        if self.due < now:
            self.due = now + min(0.002, 0.2 / fps)
        self.timer.start(max(1, round((self.due - perf_counter()) * 1000)))

    def hit(self, point):
        f = min(self.width() * 0.16, self.height() * LENGTH)
        x = (point.x() - self.width() / 2) / f
        y = (point.y() - self.height() / 2) / f
        return x * x + y * y < 1.24**2

    def mouseMoveEvent(self, e):
        if self.playing:
            return
        self.over = self.hit(e.position())
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self.over
            else Qt.CursorShape.ArrowCursor
        )

    def leaveEvent(self, e):
        self.over = False

    def dragEnterEvent(self, e):
        self.studio.home.dragEnterEvent(e)

    def dropEvent(self, e):
        self.finish()
        self.studio.home.dropEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.hit(e.position()):
            self.ignite()
        e.accept()

    def mouseDoubleClickEvent(self, e):
        e.accept()

    def focusNextPrevChild(self, next):
        return False if self.active else super().focusNextPrevChild(next)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not e.isAutoRepeat():
                self.ignite()
            e.accept()
        else:
            super().keyPressEvent(e)

    def ignite(self):
        if not self.active or self.playing:
            return
        self.playing = True
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.last = self.due = perf_counter()
        self.sync()
        self.update()

    def finish(self):
        if not self.active:
            return
        self.active = False
        self.studio.exit_full.setEnabled(self.studio.isFullScreen())
        self.timer.stop()
        self.hide()
        self.unsetCursor()
        self.menu = self.scene = None
        self.playing = False
        self.studio.home.setFocus()
        self.studio.home.motion_state()
        self.studio.home.update()

    def paintEvent(self, e):
        if not self.active:
            return
        if self.menu is None:
            self.menu = self.scene.capture(self.studio.home)

        self.studio.home.pose_time = self.scene.dawn_pose + max(
            0.0, self.elapsed - 1.48
        )

        p = QPainter(self)
        self.scene.paint(
            p,
            self.width(),
            self.height(),
            self.menu,
            self.elapsed,
            self.clock,
            self.hover,
        )
        p.end()


class Farewell(QWidget):
    """One frozen frame, a last illuminated silhouette, then a pinpoint of jade."""

    def __init__(self, studio):
        super().__init__(studio)

        self.hide()
        self.studio = studio
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.clock = QTimer(self)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock.setInterval(12)
        self.clock.timeout.connect(self.step)
        self.progress = 0.0
        self.frame = None
        self.done = False
        self.bug = None

    def begin(self):
        self.started = perf_counter()
        self.pose = (0.0, 0.0, 0.0, 25.0)
        w = self.studio
        w.tools.hide()
        self.frame = w.grab()
        self.setGeometry(w.rect())
        self.center = QPointF(self.width() / 2, self.height() / 2)
        self.scale = min(self.width(), self.height()) * 0.00125
        self.on_art = (
            w.index == 0 and not w.entrance.active and w.home.frame is not None
        )
        if self.on_art:
            self.center = w.home.cicada_center()
            self.scale = w.home.unit
        elif w.entrance.active:
            if w.entrance.scene.position is not None:
                self.pose = w.entrance.scene.pose
                self.center = w.entrance.scene.position
                self.scale = w.entrance.scene.scale
            else:
                self.scale = min(self.width() * 0.16, self.height() * LENGTH) / 52
        self.bug = w.entrance.scene.bug if w.entrance.active else Cicada()
        w.closing = True
        w.entrance.timer.stop()
        w.home.pause_motion()
        w.root.setEnabled(False)
        self.show()
        self.raise_()
        self.clock.start()

    def step(self):
        self.progress = min(1.0, (perf_counter() - self.started) / 0.465)
        if self.progress >= 1.0:
            self.finish()
        else:
            self.update()

    def finish(self):
        self.clock.stop()
        self.done = True
        self.studio.close()
        self.frame = self.bug = None

    def paintEvent(self, e):
        if self.frame is None:
            return
        t = self.progress
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.black)
        opacity = 1 - ease(0, 0.61, t)
        if opacity:
            p.setOpacity(opacity)
            p.drawPixmap(0, 0, self.frame)
        p.setOpacity(1.0)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self.center)
        light = ease(0.03, 0.41, t) * (1 - ease(0.62, 0.85, t))
        if light > 0:
            s = self.scale * (1 - ease(0.36, 0.86, t))
            p.save()
            p.scale(s, s)
            self.bug.paint(p, t, *self.pose, 0.1, light, 0)
            p.restore()
        spark = ease(0.5, 0.76, t) * (1 - ease(0.77, 1, t))
        if spark:
            halo(p, 0, 0, 24, "#66ffbe", round(108 * spark))
            halo(p, 0, 0, 7, "#afffd6", round(180 * spark))
            halo(p, 0, 0, 2.4, "#ecfff7", round(255 * spark))
        p.end()
