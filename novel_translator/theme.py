from selection import RowDelegate
import panorama
from pathlib import Path

import qtawesome as qta
from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

INK = "#faf7f5"
MUTED = "#bbaea7"
ACC = "#f14a31"
MINT = "#8bdac8"
GOLD = "#ffc479"
RED = "#ff4c30"
CSS = """
QWidget{background:transparent;color:#f2eeeb;font-family:"Segoe UI";font-size:14px;}
QMainWindow,QDialog,QMessageBox{background:#0c0909}
QToolTip{background:#221210;color:#fffdf9;padding:6px;border:1px solid #68201b}
QLabel{border:none;}
QFrame#rail{background:#160b0a;border-right:1px solid #301918}
QFrame#panel{background:#170f0e;border:1px solid #40201b;border-radius:13px}
QFrame#rule{background:#391917;max-height:1px}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QTextBrowser{background:#0b0909;border:1px solid #4c2924;border-radius:7px;padding:7px 10px;selection-background-color:#83160f;}
QComboBox{padding-right:22px;}
QComboBox::drop-down{border:none;width:24px}
QComboBox::down-arrow{image:url(__ARROW__);width:13px;height:13px}
QComboBox QAbstractItemView{background:#251614;padding:6px;outline:none;border:1px solid #562c25;selection-background-color:#60120d;}
QComboBox QAbstractItemView::item{padding:7px;min-height:24px}
QLineEdit:focus,QComboBox:focus,QTextBrowser:focus{border:1px solid #b92517}
QPushButton{border:1px solid #562923;border-radius:8px;background:#261716;color:#f3eeea;padding:7px 13px;font-weight:600;min-height:20px}
QPushButton:hover{background:#3b1915;border-color:#9c4033}
QPushButton:pressed{background:#53120c}
QPushButton#primary{background:#9a0a05;color:#fffdf9;border:1px solid #cb2012}
QPushButton#primary:hover{background:#ffffff}
QPushButton#primary:pressed{background:#991608}
QPushButton#ghost,QPushButton#nav{background:transparent;border:1px solid transparent;color:#c9bfba;}
QPushButton#nav{text-align:left;padding:10px 11px;font-weight:500;font-size:14px;}
QPushButton#nav:hover,QPushButton#ghost:hover{background:#2d110e;color:white;}
QPushButton#nav:checked{background:#620e09;color:#fff9f3;border:1px solid #812119;font-weight:600;}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#ghost:disabled{background:#221817;color:#8b7b76;border-color:#40221e}
QCheckBox{spacing:9px;padding:4px 0}
QTableView#publishGrid::indicator,QCheckBox::indicator{width:17px;height:17px;border-radius:5px;border:1px solid #82534b;background:#180e0d}
QTableView#publishGrid::indicator:checked,QCheckBox::indicator:checked{background:#a61107;border-color:#a61107;image:url(__CHECK__)}
QTableView{background:#170f0e;alternate-background-color:#1a1110;outline:none;selection-background-color:#59110d;selection-color:white;border:0;border-radius:8px;gridline-color:#381816}
QTableView::item{padding:1px 8px;border-bottom:1px solid #31201d}
QTableView::item:hover{background:#301b17}
QTableView::item:selected{background:#59110d}
QHeaderView{background:#211413;border:0;}
QHeaderView::section{border:0;border-bottom:1px solid #431f1a;background:#211413;color:#bfb3af;padding:9px 8px;font-size:12px;font-weight:600}
QScrollBar:vertical{background:transparent;width:10px;margin:2px}
QScrollBar::handle:vertical{background:#69211b;border-radius:4px;min-height:30px}
QScrollBar:horizontal{background:transparent;height:10px}
QScrollBar::handle:horizontal{background:#69211b;border-radius:4px;min-width:30px}
QScrollBar::add-line,QScrollBar::sub-line{width:0;height:0}
QScrollBar::add-page,QScrollBar::sub-page{background:transparent}
QProgressBar{border:0;border-radius:3px;background:#3c1715;max-height:6px;min-height:6px}
QProgressBar::chunk{background:#d32412;border-radius:3px}
QTextBrowser{padding:12px;background:#140e0d}
QScrollArea{border:0}
QSplitter::handle{background:#411814;width:2px}
"""


def icon(name, color=MUTED):
    return qta.icon("ph." + name, color=color)


def style(app, path):
    css = CSS
    for placeholder, symbol, hue in [
        ("__ARROW__", "caret-down", MUTED),
        ("__CHECK__", "check", "#fffcf7"),
    ]:
        file = path / (symbol + ".png")
        icon(symbol, hue).pixmap(32, 32).save(str(file))
        css = css.replace(placeholder, file.as_posix())
    app.setStyleSheet(css)


def layout(horizontal, parent=None, gap=10, m=0):
    box = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    box.setSpacing(gap)
    box.setContentsMargins(*(m if isinstance(m, tuple) else (m,) * 4))
    return box


def row(*args, gap=10):
    box = layout(True, gap=gap)
    for x in args:
        if x is None:
            box.addStretch()
        elif isinstance(x, int):
            box.addSpacing(x)
        elif isinstance(x, QWidget):
            box.addWidget(x)
        else:
            box.addLayout(x)
    return box


def label(text="", size=14, color=INK, bold=False):
    w = QLabel(str(text))
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setStyleSheet(
        f"font-size:{size}px;color:{color};font-weight:{650 if bold else 400};"
    )
    return w


def box(name="panel"):
    f = QFrame()
    f.setObjectName(name)
    if name == "rule":
        f.setFixedHeight(1)
    return f


def btn(text, fn, symbol="", kind=""):
    w = QPushButton(("  " if symbol and text else "") + text)
    w.setObjectName(kind)
    if symbol:
        w.setIcon(icon(symbol, "#fffbf7" if kind == "primary" else "#dcd5ce"))
        w.setIconSize(QSize(18, 18))
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda _: fn())
    return w


def combo(items, value=None):
    c = QComboBox()
    c.addItems(items)
    if value in items:
        c.setCurrentText(value)
    return c


def field(placeholder="", text=""):
    f = QLineEdit(str(text))
    f.setPlaceholderText(placeholder)
    f.setClearButtonEnabled(True)
    return f



def table(labels, stretch, widths):
    t = QTableWidget(0, len(labels))
    t.setItemDelegate(RowDelegate(t))
    t.setHorizontalHeaderLabels(labels)
    t.verticalHeader().hide()
    t.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )
    t.verticalHeader().setDefaultSectionSize(43)
    t.setShowGrid(False)
    t.setWordWrap(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    for i, w in enumerate(widths):
        if i == stretch:
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        else:
            t.setColumnWidth(i, w)
    return t


def cell(t, r, c, value, color=INK, data=None):
    x = QTableWidgetItem(str(value))
    x.setForeground(QColor(color))
    x.setToolTip(str(value))
    if data is not None:
        x.setData(Qt.ItemDataRole.UserRole, data)
    t.setItem(r, c, x)
    return x


ASSETS = Path(__file__).parent
CSS += """
QPlainTextEdit {background:#0b0909;border:1px solid #4c2924;border-radius:8px;padding:12px;selection-background-color:#83160f;font-size:15px;}
QPlainTextEdit:focus,QLineEdit:focus{border-color:#b92517}
QPushButton#mini {background:transparent;color:#edded6;border:none;padding:6px 9px}
QPushButton#mini:hover {background:#620e09}
QPushButton#switch {background:#241514;color:#f1ece9;border:1px solid #551e17;padding:6px 10px}
QPushButton#switch:checked {background:#47100c;border-color:#96221c;color:#fffaf5}
QPushButton#primary{padding:9px 18px;font-size:15px}
QPushButton#nav:disabled{background:transparent;border-color:transparent;color:#8b7b76}
QCheckBox:disabled{color:#8c7c75}
"""


class ShortLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)

    def setText(self, s):
        self.full = s
        self.fit_text()

    def fit_text(self):
        super().setText(
            self.fontMetrics().elidedText(
                self.full, Qt.TextElideMode.ElideRight, self.width()
            )
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit_text()

    def clear(self):
        self.setText("")


def clip(text="", size=13, color=MUTED, bold=False):
    w = ShortLabel()
    w.setStyleSheet(
        f"font-size:{size}px;color:{color};font-weight:{650 if bold else 400};"
    )
    w.setText(text)
    w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    w.setMinimumHeight(w.fontMetrics().height())
    return w


def cap(text, color=ACC):
    w = label(text, 11, color, True)
    w.setStyleSheet(w.styleSheet() + "letter-spacing:1.55px;")
    return w


def glyph(symbol, color, bg, width=42):
    w = QLabel()
    w.setFixedSize(width, width)
    w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.setStyleSheet(f"background:{bg};border-radius:11px")
    w.setPixmap(icon(symbol, color).pixmap(23, 23))
    return w


class Landscape(panorama.Banner):
    def __init__(self, choose):
        super().__init__()
        v = layout(False, self, 10, (22, 10, 20, 10))
        self.name = clip("", 23, INK, True)
        self.sub = clip("", 14, "#e2dcd7")
        self.pick = btn("Выбрать EPUB", choose, "folder-open", "primary")
        self.hint = label("или перетащите файл сюда", 14, "#e2dcd7")
        v.addStretch()
        v.addWidget(self.name)
        v.addWidget(self.sub)
        v.addLayout(row(self.pick, self.hint, None, gap=15))
        v.addStretch()
        self.showBook(None)

    def showBook(self, book):
        self.name.setText(book.title if book else "Китайский оригинал")
        self.name.setToolTip(str(book.path) if book else "")
        self.hint.setVisible(not book)
        self.sub.setVisible(bool(book))
        self.pick.setText("  Сменить EPUB" if book else "  Выбрать EPUB")
        self.pick.setObjectName("" if book else "primary")
        self.pick.setIcon(icon("folder-open", "#dcd5ce" if book else "#fffbf7"))
        self.pick.style().unpolish(self.pick)
        self.pick.style().polish(self.pick)
        if book:
            count = len(book.files)
            meta = f"{count:,} {plural(count)}".replace(",", " ")
            self.sub.setText(meta + "   ·   " + book.path.name)
            self.sub.setToolTip(str(book.path))
        self.update()

    def resizeEvent(self, e):
        for w in (self.name, self.sub):
            w.setMaximumWidth(max(400, int(self.width() * 0.6)))
        super().resizeEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 15, 15)
        p.setClipPath(path)
        self.draw_scene(p, path)
        p.end()


def plural(n):
    return (
        "глава"
        if n % 10 == 1 and n % 100 != 11
        else "главы"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14
        else "глав"
    )
