"""What dialogs share (docs/ui-revamp.md §6.7): the title, error and warning text, and the
confirmation for a destructive action. The button order (Cancel left of the primary button) is
set for every dialog by the theme's stylesheet."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)


class StateButton(QPushButton):
    """Reserve space for every label a button uses as its state changes."""

    def __init__(self, *labels: str, parent: QWidget | None = None) -> None:
        self._labels = labels
        super().__init__(labels[0], parent)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        return self._label_size()

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() in (QEvent.Type.Polish, QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.setFixedWidth(self._label_size().width())
        return handled

    def _label_size(self) -> QSize:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        size = QSize()
        for label in self._labels:
            option.text = label
            text_size = option.fontMetrics.size(Qt.TextFlag.TextShowMnemonic, label)
            size = size.expandedTo(
                self.style().sizeFromContents(
                    QStyle.ContentsType.CT_PushButton, option, text_size, self
                )
            )
        return size


def title_label(text: str) -> QLabel:
    """A dialog's or page's heading, as plain text."""
    label = QLabel(text)
    label.setObjectName("dialog-title")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def set_tone(label: QLabel, tone: str = "") -> None:
    """Colour ``label`` as an ``"error"`` or ``"warning"``; ``""`` is ordinary text. The text
    itself must say what is wrong, so colour is never the only sign."""
    label.setProperty("tone", tone)
    label.style().unpolish(label)
    label.style().polish(label)


class ResultPanel(QFrame):
    """A result heading and selectable details, shared by job reports and the wizard."""

    def __init__(
        self,
        heading: str = "",
        details: str = "",
        *,
        tone: str = "",
        counts: Sequence[tuple[str, str]] = (),
    ) -> None:
        super().__init__()
        self.setProperty("result", True)
        self.heading = title_label(heading)
        self.heading.setObjectName("result-heading")
        set_tone(self.heading, tone)
        self.details = QLabel(details)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.details.setVisible(bool(details))
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 12)
        column.setSpacing(6)
        column.addWidget(self.heading)
        column.addWidget(self.details)
        if counts:
            grid = QGridLayout()
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(4)
            for i, (label, value) in enumerate(counts):
                row, column_index = divmod(i, 2)
                caption = QLabel(label)
                caption.setTextFormat(Qt.TextFormat.PlainText)
                caption.setWordWrap(True)
                caption.setObjectName("muted")
                amount = QLabel(value)
                amount.setTextFormat(Qt.TextFormat.PlainText)
                amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                grid.addWidget(caption, row, column_index * 2)
                grid.addWidget(amount, row, column_index * 2 + 1)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(2, 1)
            column.addLayout(grid)


@dataclass(frozen=True)
class ResultSection:
    heading: str
    details: str
    counts: Sequence[tuple[str, str]] = ()


def open_result_dialog(
    parent: QWidget,
    title: str,
    message: str,
    sections: Sequence[ResultSection] = (),
    *,
    tone: str = "",
) -> QDialog:
    """Open a window-modal result with a fixed heading and footer around scrolling details."""
    dialog = QDialog(parent)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 18, 20, 14)
    layout.setSpacing(12)
    header = ResultPanel(title, message, tone=tone)
    layout.addWidget(header)
    body_height = 0
    if sections:
        scroll = QScrollArea()
        scroll.setObjectName("result-scroll")
        scroll.setAccessibleName("Result details")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setObjectName("result-scroll-body")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for section in sections:
            column.addWidget(ResultPanel(section.heading, section.details, counts=section.counts))
        column.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        body_height = min(content.sizeHint().height(), 340)
    footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    footer.rejected.connect(dialog.reject)
    layout.addWidget(footer)
    footer.button(QDialogButtonBox.StandardButton.Close).setDefault(True)
    margins = layout.contentsMargins()
    height = header.sizeHint().height() + body_height + footer.sizeHint().height()
    height += margins.top() + margins.bottom() + layout.spacing() * (layout.count() - 1)
    dialog.resize(560, height)
    dialog.open()
    return dialog


def confirm_destructive(parent: QWidget | None, title: str, text: str, action: str) -> bool:
    """Ask before something is removed: ``title`` asks the question, ``text`` names the effect
    and ``action`` labels the error-style button. Cancel is the default, so Enter and Esc keep
    everything. All strings are shown as plain text."""
    box = QMessageBox(parent)
    box.setProperty("confirm", True)  # theme: the text is styled as the dialog's title
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Imagory")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(title)
    box.setInformativeText(text)
    # The variants are set before the buttons join the box, which styles them as they do.
    go, cancel = QPushButton(action), QPushButton("Cancel")
    go.setProperty("variant", "destructive")
    cancel.setProperty("variant", "secondary")  # the default, but not painted as primary
    box.addButton(go, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(cancel, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    confirmed = box.clickedButton() is go
    box.deleteLater()
    return confirmed
