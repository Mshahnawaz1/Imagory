"""Shared list rows for dropdown choices and autocomplete suggestions."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QListView,
    QProxyStyle,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)


class _PopupRows(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width(), max(size.height(), option.fontMetrics.height() + 10, 30))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        row = QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        row.state &= ~QStyle.StateFlag.State_HasFocus
        row.rect = row.rect.adjusted(8, 0, -8, 0)
        if row.state & QStyle.StateFlag.State_Selected:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(row.palette.highlight())
            painter.drawRoundedRect(QRectF(option.rect).adjusted(0, 1, 0, -1), 4, 4)
            painter.restore()
            row.state &= ~QStyle.StateFlag.State_Selected
            row.palette.setColor(QPalette.ColorRole.Text, row.palette.highlightedText().color())
        style = row.widget.style() if row.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, row, painter, row.widget)


def style_completion_popup(view: QListView) -> None:
    view.setObjectName("completion-popup")
    view.setItemDelegate(_PopupRows(view))


class PopupStyle(QProxyStyle):
    """Use scrollable choice lists below fields, including the pickers in Qt dialogs."""

    def __init__(self) -> None:
        super().__init__("Fusion")

    def styleHint(self, hint, option=None, widget=None, returnData=None) -> int:
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint, option, widget, returnData)

    def polish(self, target):
        result = super().polish(target)
        if isinstance(target, QComboBox):
            _style_choice(target)
        return result


def _style_choice(choice: QComboBox) -> None:
    view = choice.view()
    if not isinstance(view.itemDelegate(), _PopupRows):
        view.setObjectName("choice-popup")
        view.setItemDelegate(_PopupRows(view))
        choice.setMaxVisibleItems(8)


class ChoiceBox(QComboBox):
    """An app choice field with the same selection rows as autocomplete."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setView(QListView())
        _style_choice(self)
