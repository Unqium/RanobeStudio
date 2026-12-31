"""Short transitions for the launcher, workspaces and panel navigation."""

from functools import wraps
from time import perf_counter

from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

MENU_SECONDS = 0.305
FADE_SECONDS = 0.160
BACKGROUND = QColor("#0c0909")


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


class Transition(QWidget):
    """One mouse-transparent overlay per window, with no animation queue."""

    def __init__(self, host):
        super().__init__(host)
        self.hide()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.host = host
        self.clock = QTimer(self)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock.setSingleShot(True)
        self.clock.timeout.connect(self.advance)
        self.before = self.after = None
        self.progress = 0.0
        self.direction = 0
        self.host.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Hide,
            QEvent.Type.WindowStateChange,
            QEvent.Type.DevicePixelRatioChange,
            QEvent.Type.WindowDeactivate,
        ):
            self.stop()
        return False

    def stop(self):
        if self.before is None:
            return
        self.clock.stop()
        self.hide()
        self.before = self.after = None
        if self.direction == -1 and self.host.isVisible():
            self.host.home.motion_state()

    def capture(self, widget, direction=0, inset=0):
        """Freeze only the region which is about to change."""
        if (
            not getattr(self.host, "motion", False)
            or not widget.isVisible()
            or self.host.isMinimized()
            or not self.host.isActiveWindow()
            or self.host.closing
        ):
            return None
        area = QRect(widget.mapTo(self.host, QPoint()), widget.size())
        area.adjust(inset, 0, 0, 0)
        if area.isEmpty():
            return None
        # A second click starts with the image actually on screen. If a
        # launcher transition was in flight, finish fading the whole window.
        if self.before is not None:
            area = area.united(self.geometry())
        if self.before is not None and area == self.geometry() and self.progress == 0:
            previous = self.before
            # A synchronous child-page selection belongs to the same entry.
            if not direction and self.direction == 1:
                direction = 1
        else:
            previous = self.host.grab(area)
        self.stop()
        return area, previous, direction

    def play(self, shot):
        if not shot:
            return
        area, previous, direction = shot
        if previous.isNull() or not self.host.isVisible() or self.host.isMinimized():
            return
        self.stop()
        self.setGeometry(area)
        self.direction = direction
        self.before = previous
        # Keep the outgoing page visible while Qt processes deferred
        # Show/Resize/LayoutRequest events from the navigation handler.
        self.before.setDevicePixelRatio(1.0)
        self.duration = MENU_SECONDS if direction else FADE_SECONDS
        self.progress = 0.0
        self.show()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.raise_()
        if direction == -1:
            self.host.home.pause_motion()
        self.clock.start(0)

    def prepare(self):
        self.clock.stop()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        if self.before is None:
            return
        # Grab the finished layout without recursively including this overlay.
        # Neither hide nor show flushes to the screen before this call returns.
        self.hide()
        incoming = self.host.grab(self.geometry())
        if self.before is None:
            return
        if incoming.isNull() or incoming.size() != self.before.size():
            self.stop()
            return
        incoming.setDevicePixelRatio(1.0)
        self.after = incoming
        self.show()
        self.raise_()
        self.start = perf_counter()
        self.period = 1 / min(120.0, max(30.0, self.screen().refreshRate() or 60.0))
        self.frame_number = 0
        self.schedule(0.0)

    def schedule(self, elapsed):
        # Early timer delivery must not cause two repaints for one refresh.
        self.frame_number = max(self.frame_number + 1, int(elapsed / self.period) + 1)
        deadline = self.frame_number * self.period
        self.clock.start(max(1, round((deadline - elapsed) * 1000)))

    def advance(self):
        if self.after is None:
            self.prepare()
            return
        elapsed = perf_counter() - self.start
        if elapsed >= self.duration:
            self.stop()
            return
        self.progress = min(
            1.0, max(elapsed, self.frame_number * self.period) / self.duration
        )
        self.update()
        self.schedule(elapsed)

    def paintEvent(self, e):
        if self.before is None:
            return
        p = QPainter(self)
        t = self.progress
        # Work in native pixels. Fractional Windows scale factors otherwise
        # route every full-window blend through Qt's slower resampling path.
        dpr = self.devicePixelRatioF()
        p.scale(1.0 / dpr, 1.0 / dpr)
        outgoing = incoming = 0
        width, height = self.before.width(), self.before.height()
        if self.direction:
            distance = min(38.0, max(25.0, self.width() * 0.025)) * self.direction * dpr
            outgoing = -round(distance * 0.62 * t * (0.6 + 0.4 * t))
            incoming = round(distance * (1 - t) ** 2.4)
            if outgoing > 0:
                p.fillRect(0, 0, outgoing, height, BACKGROUND)
            elif outgoing < 0:
                p.fillRect(width + outgoing, 0, -outgoing, height, BACKGROUND)
        p.drawPixmap(outgoing, 0, self.before)
        if self.after is not None:
            if self.direction:
                mix = smooth(t / 0.92)
            else:
                mix = t * t * t * (10 + t * (6 * t - 15))
            p.setOpacity(mix)
            p.drawPixmap(incoming, 0, self.after)
            if incoming:
                p.fillRect(
                    0 if incoming > 0 else width + incoming,
                    0,
                    abs(incoming),
                    height,
                    BACKGROUND,
                )
            if self.direction:
                # A shallow dip in luminance softens overlapping text and art.
                p.setOpacity(0.22 * 4 * mix * (1 - mix))
                p.fillRect(0, 0, width, height, BACKGROUND)
        p.end()


def fade_page(index_name):
    """Include logical pages that reuse one table or change a filter in place."""

    def wrap(fn):
        @wraps(fn)
        def change(panel, index, *args, **kwargs):
            layer = getattr(panel.window(), "transitions", None)
            current = getattr(panel, index_name, None)
            if index_name == "stack":
                current = current.currentIndex()
            shot = None
            if (
                layer
                and current != index
                and panel.isVisible()
                and not (index_name == "stack" and panel.job)
            ):
                rail = getattr(panel, "indicator", None)
                shot = layer.capture(
                    panel, inset=rail.width() if rail and rail.isVisible() else 0
                )
            result = fn(panel, index, *args, **kwargs)
            if shot is not None and panel.isVisible():
                layer.play(shot)
            return result

        return change

    return wrap


def dialog_tabs(dialog, tabs):
    """Fade between the content pages of the two tabbed tool dialogs."""
    owner = dialog.parentWidget()
    if owner is None:
        return
    studio = owner.window()
    if not hasattr(studio, "transitions"):
        return
    effect = Transition(dialog)
    previous = tabs.currentWidget()

    def changed(index):
        nonlocal previous
        old, previous = previous, tabs.currentWidget()
        if (
            not studio.motion
            or not dialog.isVisible()
            or not old
            or not previous
            or old is previous
            or not dialog.isActiveWindow()
        ):
            return
        area = QRect(previous.mapTo(dialog, QPoint()), previous.size())
        if effect.before is not None:
            snap = dialog.grab(area)
        else:
            pic = old.grab()
            snap = QPixmap(pic.size())
            snap.setDevicePixelRatio(pic.devicePixelRatio())
            snap.fill(QColor("#1c1110"))
            p = QPainter(snap)
            p.drawPixmap(0, 0, pic)
            p.end()
        effect.play((area, snap, 0))

    tabs.currentChanged.connect(changed)
