"""What dialogs share (docs/ui-revamp.md §6.7): the title, error and warning text, and the
confirmation for a destructive action. The button order (Cancel left of the primary button) is
set for every dialog by the theme's stylesheet."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton, QStyle, QStyleOptionButton, QWidget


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
