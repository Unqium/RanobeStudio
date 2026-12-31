from selection import RowDelegate, paint_band
import panorama
import qtawesome as qta
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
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
    QStyledItemDelegate,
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
QCheckBox::indicator{width:17px;height:17px;border-radius:5px;border:1px solid #82534b;background:#180e0d}
QCheckBox::indicator:checked{background:#a61107;border-color:#a61107;image:url(__CHECK__)}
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


def value(t, r=0):
    return t.item(r, 0).data(Qt.ItemDataRole.UserRole)


def tone(s):
    if s in ("Совпадает", "Обновлено", "Завершено", "Название верно"):
        return MINT
    if s in ("Нет доступа", "Ошибка", "Проверить запись", "Прервано"):
        return RED
    if s in (
        "Другое название",
        "На проверку",
        "Пропуск",
        "Есть вопросы",
        "Ждёт отправки",
        "Ожидает отправки",
        "В реестре",
        "Остановлено",
    ):
        return GOLD
    if s in ("Из EPUB", "В очереди", "Не сверено"):
        return MUTED
    return ACC


class Badge(QStyledItemDelegate):
    def paint(self, p, o, i):
        p.save()
        s = i.data() or ""
        h = QColor(tone(s))
        paint_band(p,o,i)
        p.setPen(QColor("#31201d"))
        p.drawLine(o.rect.bottomLeft(), o.rect.bottomRight())
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(
            o.rect.x() + 7,
            o.rect.center().y() - 11,
            min(o.rect.width() - 10, p.fontMetrics().horizontalAdvance(s) + 29),
            24,
        )
        bg = QColor(h)
        bg.setAlpha(21)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 7, 7)
        p.setBrush(h)
        p.drawEllipse(QPointF(r.left() + 10, r.center().y()), 2.6, 2.6)
        p.setPen(h)
        p.drawText(
            r.adjusted(18, 0, -2, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            s,
        )
        p.restore()


def rounded(pic, w, h, r=8):
    result = QPixmap(w, h)
    result.fill(Qt.GlobalColor.transparent)
    if pic.isNull():
        return result
    p = QPainter(result)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), r, r)
    p.setClipPath(path)
    crop = pic.scaled(
        w,
        h,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    p.drawPixmap((w - crop.width()) // 2, (h - crop.height()) // 2, crop)
    p.end()
    return result


class Banner(panorama.Banner):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(128)
        self.cover = QPixmap()
        self.image = QLabel()
        self.image.setFixedSize(72, 98)
        self.title = label("Откройте книгу EPUB", 21, INK, True)
        self.title.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.meta = label("Выберите файл в настройках проекта", 13, "#e4d9d4")
        self.cap = label("ИСТОЧНИК   /   EPUB", 11, "#e3d9d0", True)
        self.cap.setStyleSheet(self.cap.styleSheet() + "letter-spacing:1.6px")
        b = layout(True, self, 17, (18, 14, 18, 14))
        b.addWidget(self.image)
        v = layout(False, gap=5)
        v.addStretch()
        v.addWidget(self.cap)
        v.addWidget(self.title)
        v.addWidget(self.meta)
        v.addStretch()
        b.addLayout(v, 1)

    def setbook(self, book):
        pic = QPixmap()
        if book is not None:
            pic.loadFromData(book.cover)
        self.cover = pic
        self.cap.setVisible(book is not None)
        self.image.setPixmap(
            rounded(pic, 72, 98, 6)
            if not pic.isNull()
            else icon("book-open", ACC).pixmap(62, 62)
        )
        if book is None:
            self.title.setText("Откройте книгу EPUB")
            self.meta.setText("Перетащите файл в окно или откройте проект")
        if book is not None:
            self.title.setText(book.title)
            self.title.setToolTip(str(book.path))
            self.meta.setText(
                f"{len(book):,} глав   ·   {sum(len(c.art) for c in book.values())} иллюстраций   ·   {book.path.stat().st_size / 1048576:.1f} МБ".replace(
                    ",", " "
                )
            )
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(path)
        if self.cover.isNull():
            self.draw_scene(p, path)
            p.end()
            return
        p.fillRect(self.rect(), QColor("#210a08"))
        if not self.cover.isNull():
            w = min(self.width(), 540)
            pic = self.cover.scaledToWidth(
                w, Qt.TransformationMode.SmoothTransformation
            )
            p.drawPixmap(
                self.width() - w, round(self.height() / 2 - pic.height() * 0.39), pic
            )
        g = QLinearGradient(0, 0, self.width(), 0)
        for t, h in [
            (0, "#210a08"),
            (0.38, "#320906"),
            (0.60, "#ed270a08"),
            (0.82, "#76250906"),
            (1, "#2d140705"),
        ]:
            g.setColorAt(t, QColor(h))
        p.fillRect(self.rect(), g)
        p.setPen(QPen(QColor("#621713"), 1))
        p.drawPath(path)
        p.end()
