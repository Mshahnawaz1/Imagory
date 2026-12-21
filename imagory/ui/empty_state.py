"""The centred messages shown where there are no photos (docs/ui-revamp.md §6.1): the empty
library, and filters that match nothing."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from imagory.ui import theme
from imagory.ui.dialogs import title_label
from imagory.ui.icons import app_icon, icon

LIBRARY_TEXT = (
    "Add a source to browse a folder where it is. Clean up Takeout to make an organized copy."
)
PRIVACY_LINE = (
    "Scanning and browsing leave your originals in place, and nothing leaves this computer."
)
NO_RESULTS = "No photos match these filters"
_PICTURE = 48


class EmptyState(QWidget):
    """A picture, a title, an optional line, one button and an optional footnote, centred.

    ``picture`` is a Lucide icon name, drawn in the theme's muted colour; without it the
    application icon shows.
    """

    def __init__(
        self,
        title: str,
        button: str,
        on_click: Callable[[], object],
        *,
        text: str = "",
        footnote: str = "",
        picture: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAutoFillBackground(True)  # hides what it covers
        self._picture_name = picture
        self.picture = QLabel()
        self.title = title_label(title)
        self.text = QLabel(text)
        self.button = QPushButton(button)
        self.button.setProperty("variant", "primary")
        self._on_click = on_click
        self.button.clicked.connect(lambda: self._on_click())
        self.footnote = QLabel(footnote)
        self.footnote.setObjectName("muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)
        for label in (self.picture, self.title, self.text):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addSpacing(8)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._action_row = QVBoxLayout()
        layout.addLayout(self._action_row)
        layout.addSpacing(16)
        self.footnote.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.footnote.setWordWrap(True)
        layout.addWidget(self.footnote)
        layout.addStretch(2)
        self.text.setVisible(bool(text))
        self.footnote.setVisible(bool(footnote))
        self._draw_picture()

    def add_secondary_action(self, label: str, on_click: Callable[[], object]) -> QPushButton:
        button = QPushButton(label)
        button.setProperty("variant", "secondary")
        button.clicked.connect(lambda: on_click())
        self._action_row.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        return button

    def set_message(
        self,
        title: str,
        text: str,
        button: str,
        on_click: Callable[[], object],
        *,
        picture: str,
    ) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.button.setText(button)
        self._on_click = on_click
        if self._picture_name != picture:
            self._picture_name = picture
            self._draw_picture()

    def cover(self, host: QWidget) -> None:
        """Lie over the whole of ``host`` and follow its size; starts hidden."""
        self.setParent(host)
        host.installEventFilter(self)
        self.setGeometry(host.rect())
        self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(watched, event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._draw_picture()

    def _draw_picture(self) -> None:
        if self._picture_name:
            drawn = icon(self._picture_name, theme.tokens().text_muted, _PICTURE)
        else:
            drawn = app_icon()
        pixmap: QPixmap = drawn.pixmap(_PICTURE, _PICTURE)
        self.picture.setPixmap(pixmap)


def empty_library(on_add: Callable[[], object], parent: QWidget | None = None) -> EmptyState:
    """The page of a library with no sources yet."""
    return EmptyState(
        "Welcome to Imagory",
        "Add source",
        on_add,
        text=LIBRARY_TEXT,
        footnote=PRIVACY_LINE,
        parent=parent,
    )


def no_results(on_clear: Callable[[], object]) -> EmptyState:
    """Shown over the grid when the filters match nothing."""
    return EmptyState(NO_RESULTS, "Clear filters", on_clear, picture="filter")
