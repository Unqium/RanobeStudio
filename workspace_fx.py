"""Small, interruptible workspace effects. Never intercept form input."""

from math import sin, pi
from pathlib import Path
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QWidget,
    QHBoxLayout,
    QGraphicsOpacityEffect,
    QStyle,
    QStyleOptionButton,
)
from PyQt6 import sip
from accents import smooth, timeline
from panorama import glow

E = QEvent.Type
CLEAR = Qt.GlobalColor.transparent
NO = Qt.PenStyle.NoPen


class Layer(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(NO)
        self.draw(p)
        p.end()


class Rail(Layer):
    def __init__(self, host, buttons):
        super().__init__(buttons[0].parentWidget())
        self.host = host
        self.buttons = buttons
        self.dest = None
        self.anim = timeline(self, 204, lambda _: self.update())
        self.lower()
        for b in buttons:
            b.toggled.connect(lambda checked, b=b: self.select(b) if checked else None)
            if b.isChecked():
                self.select(b)
        self.parentWidget().installEventFilter(self)
        self.show()

    def eventFilter(self, obj, e):
        if e.type() in (E.Show, E.Resize):
            self.setGeometry(obj.rect())
        return False

    def position(self):
        end = QRectF(self.dest.geometry())
        if not self.anim.state().value:
            return end, 0
        t = self.anim.currentValue() or 0
        end.moveTop(self.start + (end.y() - self.start) * smooth(t))
        return end, sin(pi * t)

    def select(self, b):
        animate = self.dest and self.isVisible() and self.host.motion
        if animate:
            self.start = self.position()[0].y()
        self.anim.stop()
        self.dest = b
        if animate:
            self.anim.start()
        self.update()

    def draw(self, p):
        if not self.dest:
            return
        r, k = self.position()
        r.adjust(0.6, 0.6, -0.6, -0.6)
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor("#650c08"))
        g.setColorAt(1, QColor("#310907"))
        p.setPen(QPen(QColor("#981c13"), 1))
        p.setBrush(g)
        p.drawRoundedRect(r, 8, 8)
        y = r.center().y()
        p.setPen(NO)
        glow(p, r.x(), y, 19, "#ff3212", 83)
        p.setBrush(QColor("#ff5430"))
        p.drawRoundedRect(QRectF(r.x() - 1, y - 10 - 8 * k, 2.4, 20 + 16 * k), 1.2, 1.2)


class Rim(Layer):
    def __init__(self, parent):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.step)
        self.point = self.goal = QPointF()
        self.strength = self.target = 0.0
        parent.setAttribute(Qt.WidgetAttribute.WA_Hover)
        parent.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() in (E.HoverMove, E.HoverEnter, E.HoverLeave):
            if not getattr(obj.window(), "motion", False):
                return False
            if e.type() == E.HoverLeave:
                self.target = 0
            else:
                self.goal = e.position()
                x, y = self.goal.x(), self.goal.y()
                self.target = smooth(
                    1 - min(x, y, obj.width() - x, obj.height() - y) / 104
                )
            if not self.timer.isActive() and (self.target or self.strength):
                if not self.strength:
                    self.point = self.goal
                self.show()
                self.raise_()
                self.timer.start()
        if e.type() in (E.Hide, E.WindowDeactivate):
            self.reset()
        return False

    def reset(self):
        self.timer.stop()
        self.target = self.strength = 0.0
        self.hide()

    def step(self):
        self.point += (self.goal - self.point) * 0.29
        self.strength += (self.target - self.strength) * 0.24
        c = self.point.toPoint()
        self.setGeometry(c.x() - 140, c.y() - 140, 280, 280)
        if (
            abs(self.target - self.strength) < 0.005
            and (self.goal - self.point).manhattanLength() < 0.2
        ):
            self.strength = self.target
            self.timer.stop()
            if not self.target:
                self.hide()
        self.update()

    def draw(self, p):
        p.translate(-self.pos())
        p.setOpacity(self.strength)
        r = QRectF(self.parentWidget().rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        for width, alpha in ((7, 39), (1.6, 230)):
            g = QRadialGradient(self.point, 136)
            g.setColorAt(0, QColor(255, 83, 39, alpha))
            g.setColorAt(1, QColor(244, 30, 4, 0))
            p.setPen(QPen(g, width))
            p.drawRoundedRect(r, 13, 13)


class Pulse(Layer):
    """One local overlay per animated control. Reuse for rapid input."""

    def __init__(self, w, kind):
        super().__init__(w)
        self.kind = kind
        self.anim = timeline(self, 156, self.step)
        self.anim.finished.connect(self.finish)
        self.pic = None
        self.t = 0.0
        self.value = 0.0
        self.start = self.end = 0.0

    def play(self, end=1):
        w = self.parentWidget()
        self.anim.stop()
        self.hide()
        self.setGeometry(w.rect())
        if self.kind in ("press", "popup", "dialog"):
            self.pic = w.grab()
        elif self.kind == "check":
            opt = QStyleOptionButton()
            opt.initFrom(w)
            self.setGeometry(
                w.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, w)
            )
        elif self.kind == "arrow":
            self.setGeometry(w.width() - 23, (w.height() - 16) // 2, 20, 16)
        self.start, self.end = self.value, end
        self.step(0)
        self.show()
        self.raise_()
        self.anim.start()

    def step(self, t):
        self.t = smooth(t)
        self.value = self.start + (self.end - self.start) * self.t
        self.update()

    def finish(self):
        self.pic = None
        if self.kind != "arrow" or not self.end:
            self.hide()
        if self.kind == "focus":
            self.value = 0

    def draw(self, p):
        r = QRectF(self.rect())
        if self.kind == "arrow":
            p.fillRect(r, QColor("#0b0909"))
            p.translate(r.center())
            p.rotate(180 * self.value)
            p.setPen(QPen(QColor("#e7c2b9"), 1.6))
            p.drawPolyline(QPointF(-4, -2), QPointF(0, 2), QPointF(4, -2))
        elif self.kind == "check":
            p.setBrush(QColor("#a61107"))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(
                QPen(
                    QColor("#fff6e8"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
                )
            )
            a = min(1, self.t * 2.7)
            b = max(0, (self.t * 2.7 - 1) / 1.7)
            p.drawLine(QPointF(4, 9), QPointF(4 + 4 * a, 9 + 4 * a))
            if b:
                p.drawLine(QPointF(8, 13), QPointF(8 + 7 * b, 13 - 7 * b))
        elif self.kind == "focus":
            p.setPen(QPen(QColor(76, 41, 36, round(255 * (1 - self.t))), 1.65))
            p.drawRoundedRect(r.adjusted(0.65, 0.65, -0.65, -0.65), 7, 7)
        elif self.pic:
            press = self.kind == "press"
            k = sin(pi * self.t) if press else (1 - self.t) ** 2
            if press:
                p.setBrush(QColor("#170c0a"))
                p.drawRoundedRect(r, 8, 8)
                dx, dy = min(2.4, r.width() * 0.017) * k, 1.15 * k
            else:
                p.fillRect(r, QColor("#170e0d"))
                p.setOpacity(1 - 0.48 * k)
                dx, dy = r.width() * 0.015 * k, r.height() * 0.015 * k
            p.drawPixmap(
                r.adjusted(dx, dy, -dx, -dy), self.pic, QRectF(self.pic.rect())
            )


def play(w, kind, end=1):
    if not w.isVisible() or w.width() < 5:
        return
    key = "_pulse_" + kind
    layer = getattr(w, key, None)
    if layer is None:
        layer = Pulse(w, kind)
        setattr(w, key, layer)
    layer.play(end)


class Shade(Layer):
    def __init__(self, w):
        super().__init__(w)
        self.setGeometry(w.rect())
        self.t = 0
        # Downsample once for each modal. Never recompute the blur on a tick.
        self.soft = w.grab().scaled(
            max(1, w.width() // 10),
            max(1, w.height() // 10),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.anim = timeline(self, 163, self.step)
        self.show()
        self.raise_()
        self.anim.start()

    def step(self, t):
        self.t = smooth(t)
        self.update()

    def draw(self, p):
        p.setOpacity(0.68 * self.t)
        p.drawPixmap(self.rect(), self.soft, self.soft.rect())
        p.setOpacity(1.0)
        p.fillRect(self.rect(), QColor(4, 1, 1, round(125 * self.t)))


class Toast(QFrame):
    def __init__(self, host):
        super().__init__(host.root)
        self.host = host
        self.setObjectName("toast")
        line = QHBoxLayout(self)
        line.setContentsMargins(15, 9, 10, 9)
        self.dot = QLabel()
        self.dot.setFixedSize(24, 24)
        self.dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.folder = QPushButton("Открыть папку")
        self.folder.clicked.connect(self.open_folder)
        close = QPushButton("×")
        close.setAccessibleName("Закрыть уведомление")
        close.setFixedWidth(30)
        close.clicked.connect(self.dismiss)
        for w in (self.dot, self.caption, self.folder, close):
            line.addWidget(w)
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.clock = QTimer(self)
        self.clock.setSingleShot(True)
        self.clock.timeout.connect(self.dismiss)
        self.anim = timeline(self, 170, self.step)
        self.anim.finished.connect(self.finish)
        self.hide()
        self.t = 0.0

    def open_folder(self):
        if self.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))
        self.dismiss()

    def present(self, text, kind, path):
        self.anim.stop()
        self.path = path
        self.folder.setVisible(bool(path))
        self.caption.setText(text)
        color = {"ok": "#81ebbc", "warn": "#ffc36d", "error": "#ff5136"}[kind]
        self.setStyleSheet(
            "QFrame#toast{background:#1b100f;border-radius:12px;border:1px solid "
            + "#70"
            + color[1:]
            + ";} QPushButton{padding:4px 6px;background:transparent;border:none;color:"
            + color
            + ";} QPushButton:hover{background:#47201a;}"
        )
        self.dot.setText({"ok": "✓", "warn": "!", "error": "×"}[kind])
        self.dot.setStyleSheet(
            f"color:{color};background:#29{color[1:]};border-radius:12px;font-size:16px;font-weight:600"
        )
        self.caption.setStyleSheet("font-weight:600;font-size:14px;color:#fff4ea")
        self.adjustSize()
        self.leaving = False
        self.step(0 if self.host.motion else 1)
        self.show()
        self.raise_()
        if self.host.motion:
            self.anim.start()
        self.clock.start(4200)

    def step(self, t):
        self.t = 1 - smooth(t) if self.leaving else smooth(t)
        self.effect.setOpacity(self.t)
        self.place()

    def place(self):
        self.move(
            self.host.width() - self.width() - 24,
            self.host.height() - self.height() - 87 + round(10 * (1 - self.t)),
        )

    def dismiss(self):
        self.clock.stop()
        self.anim.stop()
        self.leaving = True
        if self.host.motion and self.isVisible():
            self.anim.start()
        else:
            self.hide()

    def enterEvent(self, e):
        self.clock.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self.leaving:
            self.clock.start(2000)
        super().leaveEvent(e)

    def finish(self):
        if self.leaving:
            self.hide()


def notify(panel, text, kind="warn", path=None):
    host = panel.window()
    if hasattr(host, "fx") and not host.closing:
        host.fx.toast.present(text, kind, Path(path).parent if path else None)


class Drop(Layer):
    def __init__(self, parent):
        super().__init__(parent)
        self.anim = timeline(self, 240, self.step)
        self.anim.finished.connect(self.hide)

    def step(self, t):
        self.t = smooth(t)
        self.update()

    def begin(self, panel, name, zone=None):
        self.anim.stop()
        banner = zone or getattr(panel, "banner", None)
        self.setGeometry(self.parentWidget().rect())
        self.name = name
        if banner and banner.isVisible():
            self.target = QRectF(
                QPointF(banner.mapTo(self.parentWidget(), QPoint())),
                banner.size().toSizeF(),
            )
        else:
            self.target = QRectF(0, 0, min(self.width() - 80, 570), 124)
            self.target.moveCenter(QPointF(self.rect().center()))
        self.t = 0.0
        self.show()
        self.raise_()

    def land(self):
        if self.isVisible():
            if self.window().motion:
                self.anim.start()
            else:
                self.hide()

    def draw(self, p):
        t = self.t
        p.setOpacity(1 - smooth((t - 0.35) / 0.65))
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        path.addRoundedRect(self.target, 14, 14)
        p.fillPath(path, QColor(6, 1, 1, 148))
        r = QRectF(self.target)
        center = r.center()
        w = min(344.0, r.width()) + (r.width() - min(344.0, r.width())) * t
        h = 68 + (r.height() - 68) * t
        r.setSize(QRectF(0, 0, w, h).size())
        r.moveCenter(center)
        p.setPen(QPen(QColor("#fa4929"), 1.4))
        p.setBrush(QColor(48, 12, 7, round(244 * (1 - t))))
        p.drawRoundedRect(r, 12, 12)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.target, 14, 14)
        p.setOpacity(1 - t)
        x, y = r.left() + 23, center.y() - 15
        p.setPen(QPen(QColor("#ff6440"), 1.7))
        p.drawRoundedRect(QRectF(x, y, 24, 30), 3, 3)
        p.drawLine(QPointF(x + 6, y), QPointF(x + 6, y + 30))
        p.drawLine(QPointF(x + 11, y + 9), QPointF(x + 19, y + 9))
        p.setPen(QColor("#fff2df"))
        p.drawText(
            r.adjusted(61, 0, -12, 0),
            Qt.AlignmentFlag.AlignVCenter,
            p.fontMetrics().elidedText(
                self.name, Qt.TextElideMode.ElideMiddle, int(w - 80)
            ),
        )


class Effects(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.toast = Toast(host)
        host.brand.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        host.brand.customContextMenuRequested.connect(self.credits)
        host.brand.setToolTip("Правая кнопка мыши · Авторы фотографий")
        self.drop = Drop(host.root)
        self.shades = {}
        app = QApplication.instance()
        app.installEventFilter(self)
        app.aboutToQuit.connect(self.shutdown)

    def shutdown(self):
        QApplication.instance().removeEventFilter(self)
        for feedback in self.host.feedback.values():
            feedback.flight.stop()
        self.toast.clock.stop()
        for key in list(self.shades):
            self.close_shade(key)

    def credits(self):
        from PyQt6.QtWidgets import QTextBrowser, QVBoxLayout

        dialog = QDialog(self.host)
        dialog.setWindowTitle("Ranobe Studio · Авторы фотографий")
        dialog.resize(640, 490)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setMarkdown(
            Path(__file__).with_name("ART.md").read_text(encoding="utf-8-sig")
        )
        QVBoxLayout(dialog).addWidget(browser)
        dialog.exec()
        dialog.deleteLater()

    def bind(self, panel, index):
        panel.banner.scene = index
        buttons = panel.nav if index == 1 else panel.links if index == 5 else panel.tabs
        panel.indicator = Rail(self.host, buttons)
        panel.rims = [
            Rim(w) for w in [panel.banner, *panel.findChildren(QFrame, "panel")]
        ]
        panel.completed.connect(lambda: self.complete(panel, index))

    def complete(self, panel, i):
        path = (
            panel.result.path
            if i == 2 and panel.result
            else getattr(panel, "downloaded", None)
        )
        notify(
            panel,
            {
                1: "Книга скачана",
                2: "Книга собрана",
                3: "Операция завершена",
                5: "Главы отправлены",
            }[i],
            "ok",
            path,
        )

    def close_shade(self, key):
        shade = self.shades.pop(key, None)
        if shade and not sip.isdeleted(shade):
            shade.hide()
            shade.deleteLater()

    def eventFilter(self, w, e):
        k = e.type()
        if k not in (
            E.Show,
            E.Hide,
            E.MouseButtonPress,
            E.FocusIn,
            E.Resize,
            E.DragLeave,
            E.Drop,
        ):
            return False
        host = self.host
        if k == E.Resize:
            if w is host.root:
                self.toast.place()
                for shade in self.shades.values():
                    if not sip.isdeleted(shade):
                        shade.setGeometry(host.root.rect())
            return False
        if k == E.DragLeave:
            self.drop.hide()
        if k == E.Drop:
            self.drop.land()
        if not isinstance(w, QWidget):
            return False
        if k == E.Hide and id(w) in self.shades:
            self.close_shade(id(w))
        if not host.motion or host.closing:
            return False
        if k == E.Show and isinstance(w, QDialog) and not isinstance(w, QFileDialog):
            parent = w.parentWidget()
            if parent and (
                parent.window() is host or id(parent.window()) in self.shades
            ):
                key = id(w)
                if key not in self.shades:
                    self.shades[key] = Shade(host.root)
                    w.destroyed.connect(lambda _, key=key: self.close_shade(key))
                play(w, "dialog")
        elif (
            k in (E.Show, E.Hide)
            and w.windowType() == Qt.WindowType.Popup
            and isinstance(w.parentWidget(), QComboBox)
        ):
            play(w.parentWidget(), "arrow", int(k == E.Show))
            if k == E.Show:
                play(w, "popup")
        elif (
            k == E.FocusIn
            and isinstance(w, (QLineEdit, QComboBox, QPlainTextEdit))
            and not isinstance(w.parentWidget(), QComboBox)
        ):
            play(w, "focus")
        elif (
            k == E.MouseButtonPress
            and isinstance(w, QPushButton)
            and w.isEnabled()
            and w.objectName() != "nav"
            and not hasattr(w, "gesture")
        ):
            if e.button() == Qt.MouseButton.LeftButton and not self.toast.isAncestorOf(
                w
            ):
                play(w, "press")
        elif k == E.Show and isinstance(w, QCheckBox) and not hasattr(w, "_wired"):
            w._wired = True
            w.toggled.connect(lambda on, w=w: self.check(w, on))
        return False

    def check(self, w, on):
        if on and self.host.motion and w.isVisible():
            play(w, "check")
        elif hasattr(w, "_pulse_check"):
            w._pulse_check.hide()


def accept_drop(panel, event):
    event.acceptProposedAction()
    host = panel.window()
    if hasattr(host, "fx"):
        urls = event.mimeData().urls()
        if urls:
            paths = [Path(u.toLocalFile()) for u in urls]
            zone = None
            if hasattr(panel, "selects"):
                if any(
                    f.suffix.lower() not in (".epub", ".md", ".txt", ".json", ".tsv")
                    for f in paths
                ):
                    return
                if len(paths) == 1 and paths[0].suffix.lower() != ".epub":
                    zone = panel.selects[
                        panel.text_slot(paths[0], event.position().toPoint())
                    ].parentWidget()
            host.fx.drop.begin(
                panel,
                paths[0].name if len(paths) == 1 else f"Файлов — {len(paths)}",
                zone,
            )
