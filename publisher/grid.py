"""On-demand rows for publication and import. Chapter text stays in one place."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableView,
    QScrollBar,
    QStyle,
    QStyleOptionSlider,
)
from novel_translator.theme import INK, MUTED, RED, GOLD, MINT
from selection import RowDelegate

STATES = {
    "pending": ("Ожидает", MUTED),
    "sending": ("Отправка", GOLD),
    "failed": ("Ошибка", RED),
    "unknown": ("Сверить", GOLD),
    "done": ("Отправлено", MINT),
}
Role = Qt.ItemDataRole
CHECK = Role.CheckStateRole
FLAGS = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


class Rows(QAbstractTableModel):
    def __init__(self, parent, headers, on_check, preview):
        super().__init__(parent)
        self.rows = []
        self.page = 0
        self.headers = headers
        self.check = on_check
        self.preview = preview
        self.colors = {c: QColor(c) for c in (INK, MUTED, RED, GOLD, MINT)}

    def reset_rows(self, rows, page):
        self.beginResetModel()
        self.rows = rows
        self.page = page
        if not self.preview:
            self.headers[-1] = ("Состояние", "Дата отправки", "Результат")[page]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Role.DisplayRole):
        if role == Role.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return (
            FLAGS | Qt.ItemFlag.ItemIsUserCheckable
            if index.column() == 0 and self.page == 0
            else FLAGS
        )

    def data(self, index, role):
        if (
            role not in (Role.DisplayRole, Role.ForegroundRole, Role.ToolTipRole, CHECK)
            or not index.isValid()
        ):
            return
        i, j = index.row(), index.column()
        c = self.rows[i]
        if role == CHECK:
            if j == 0 and self.page == 0:
                return Qt.CheckState.Checked if c.selected else Qt.CheckState.Unchecked
            return
        if self.preview:
            if role == Role.ForegroundRole:
                return self.colors[MUTED if j in (1, 4, 5) else INK]
            return ("", str(i + 1), c.num, c.title, str(len(c.body)), c.source)[j]
        text, hue = STATES[c.status]
        if role == Role.ForegroundRole:
            return self.colors[hue if j == 4 else MUTED if j == 3 else INK]
        if role == Role.ToolTipRole:
            if j == 2:
                return c.title + "\n" + c.source
            if j == 4:
                return c.error or ("ID " + c.remote if c.remote else text)
        if j == 4:
            return (
                c.date.replace("T", " ")[:16] if c.status == "done" and c.date else text
            )
        return ("", c.num, c.title or "Без названия", str(len(c.body)))[j]

    def setData(self, index, value, role=Role.EditRole):
        if role != CHECK or index.column() != 0 or self.page or not index.isValid():
            return False
        state = Qt.CheckState(value) == Qt.CheckState.Checked
        if not self.check(index.row(), state):
            return False
        self.dataChanged.emit(index, index, [CHECK])
        return True

    def changed(self, i):
        self.dataChanged.emit(self.index(i, 0), self.index(i, len(self.headers) - 1))

    def marks(self):
        if self.rows:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self.rows) - 1, 0), [CHECK]
            )


class Scroll(QScrollBar):
    """Keep dragging from the original grab point, even far outside the track."""

    def __init__(self):
        super().__init__(Qt.Orientation.Vertical)
        self.grab_y = None
        self.setStyleSheet("""
            QScrollBar:vertical{background:#1b100f;width:18px;margin:0px}
            QScrollBar::handle:vertical{background:#993128;min-height:48px;border:3px solid #1b100f;border-radius:8px}
            QScrollBar::handle:vertical:hover,QScrollBar::handle:vertical:pressed{background:#e14730}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px}
        """)

    def mousePressEvent(self, event):
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        r = self.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            opt,
            QStyle.SubControl.SC_ScrollBarSlider,
            self,
        )
        if (
            event.button() == Qt.MouseButton.LeftButton
            and r.top() <= event.position().y() <= r.bottom()
        ):
            self.grab_y = event.position().y()
            self.origin = self.value()
            self.travel = max(1, self.height() - r.height())
            self.setSliderDown(True)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.grab_y is None:
            return super().mouseMoveEvent(event)
        dy = event.position().y() - self.grab_y
        self.setValue(
            round(self.origin + dy * (self.maximum() - self.minimum()) / self.travel)
        )
        event.accept()

    def mouseReleaseEvent(self, event):
        if self.grab_y is None:
            return super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.grab_y = None
            self.setSliderDown(False)
        event.accept()

    def hideEvent(self, event):
        self.grab_y = None
        self.setSliderDown(False)
        super().hideEvent(event)


class Grid(QTableView):
    def __init__(self, headers, stretch, widths, on_check, preview=False):
        super().__init__()
        self.setObjectName("publishGrid")
        self.rows = Rows(self, headers, on_check, preview)
        self.setModel(self.rows)
        self.setItemDelegate(RowDelegate(self))
        self.setVerticalScrollBar(Scroll())
        self.verticalHeader().hide()
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setDefaultSectionSize(35 if preview else 39)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.setWordWrap(False)
        self.setShowGrid(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        for i, width in enumerate(widths):
            if i == stretch:
                self.horizontalHeader().setSectionResizeMode(
                    i, QHeaderView.ResizeMode.Stretch
                )
            else:
                self.setColumnWidth(i, width)

    def currentRow(self):
        return self.currentIndex().row()

    def rowCount(self):
        return self.rows.rowCount()
