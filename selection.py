"""A single band across the viewport, shared by cells and editor badges."""

from time import monotonic

from PyQt6.QtCore import QEvent, QRect, QTimer
from PyQt6.QtGui import QColor, QLinearGradient
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

SELECTED = QStyle.StateFlag.State_Selected
HOVER = QStyle.StateFlag.State_MouseOver


def paint_band(p, option, index):
    table = option.widget
    selected = option.state & SELECTED
    if not selected and not option.state & HOVER:
        return
    width = max(1, table.viewport().width())
    g = QLinearGradient(0, 0, width, 0)
    colors = (
        ("#79120c", "#52100a", "#2c0c09", "#160a09")
        if selected
        else ("#38110e", "#2e100e", "#1e0e0c", "#150c0b")
    )
    for pos, c in zip((0, 0.24, 0.63, 1), colors):
        g.setColorAt(pos, QColor(c))
    p.fillRect(option.rect, g)
    if selected:
        phase = getattr(table, "gleam", 1.0)
        if phase < 1 and index.row() == table.currentRow():
            x = width * (phase * 1.6 - 0.3)
            shine = QLinearGradient(x - 0.30 * width, 0, x + 0.30 * width, 0)
            for pos, alpha in ((0, 0), (0.5, 37), (1, 0)):
                shine.setColorAt(pos, QColor(255, 73, 28, alpha))
            p.fillRect(option.rect, shine)
        edge = QRect(0, option.rect.y() + 3, 3, option.rect.height() - 6).intersected(
            option.rect
        )
        p.fillRect(edge, QColor("#f33819"))


class RowDelegate(QStyledItemDelegate):
    def __init__(self, table):
        super().__init__(table)
        self.table = table
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.step)
        table.gleam = 1.0
        if hasattr(table, "currentCellChanged"):
            table.currentCellChanged.connect(self.start)
        else:
            table.selectionModel().currentRowChanged.connect(self.row_changed)
        table.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show and hasattr(self, "table"):
            QTimer.singleShot(0, self.replay)
        return super().eventFilter(obj, event)

    def row_changed(self, current, previous):
        self.start(current.row(), current.column(), previous.row(), previous.column())

    def replay(self):
        self.start(self.table.currentRow(), 0, -1, -1)

    def start(self, row, col, oldrow, oldcol):
        if row == oldrow or row < 0 or not self.table.isVisible():
            return
        self.begin = monotonic()
        self.step()

    def step(self):
        t = self.table
        row = t.currentRow()
        active = (
            row >= 0
            and t.isVisible()
            and t.window().isActiveWindow()
            and getattr(t.window(), "motion", False)
        )
        t.gleam = min(1.0, (monotonic() - self.begin) / 1.1) if active else 1.0
        if t.gleam >= 1:
            self.timer.stop()
        elif not self.timer.isActive():
            self.timer.start()
        if row >= 0:
            t.viewport().update(
                0, t.rowViewportPosition(row), t.viewport().width(), t.rowHeight(row)
            )

    def paint(self, p, option, index):
        if option.state & (SELECTED | HOVER):
            paint_band(p, option, index)
            option = QStyleOptionViewItem(option)
            option.state &= ~(SELECTED | HOVER | QStyle.StateFlag.State_HasFocus)
            option.features &= ~QStyleOptionViewItem.ViewItemFeature.Alternate
        super().paint(p, option, index)
