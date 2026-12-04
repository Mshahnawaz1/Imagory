"""The Photos page: the photo grid with the info panel on its right (docs/ui-revamp.md §6.1)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QWidget

from imagory import preferences
from imagory.ui.info_panel import InfoPanel, full_path, show_in_explorer
from imagory.ui.photo_grid import THUMBNAIL_SIZES, PhotoGrid

# The info panel closes on its own below this page width, so the grid keeps some room; it
# comes back when the page is wide again (docs/ui-revamp.md §3, narrow windows).
INFO_MIN_PAGE_WIDTH = 940


def size_for(pixels: int) -> str:
    """The thumbnail size nearest a saved row height (``Prefs.thumb_size``)."""
    return min(THUMBNAIL_SIZES, key=lambda size: abs(THUMBNAIL_SIZES[size] - pixels))


class GridPage(QWidget):
    """The photo grid with the info panel on its right.

    The panel shows with ⓘ or ``I`` (``info_action``, checked while it shows; it is
    :meth:`toggle_info`), and both it and the thumbnail
    size are remembered in ``ui.json``. In a narrow page the panel hides without forgetting
    that it was open. While it shows, ``info_requested`` asks for the current photo's
    details (an index, or -1); the window answers with ``info.set_info``.
    """

    info_requested = Signal(int)
    info_toggled = Signal(bool)  # shown or hidden

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        prefs = preferences.load()
        self.grid = PhotoGrid(self)
        self.grid.set_thumbnail_size(size_for(prefs.thumb_size))
        self.grid.thumbnail_size_changed.connect(self._save_thumbnail_size)
        self.grid.current_changed.connect(self._on_current_changed)
        self.info = InfoPanel(self)
        self.info.reveal_requested.connect(lambda loc: show_in_explorer(full_path(loc)))
        self._open = prefs.info_open
        self._narrow = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.grid, 1)
        row.addWidget(self.info)
        self.info.setVisible(False)
        self.info_action = QAction("Info", self)
        self.info_action.setToolTip("Info (I)")
        self.info_action.setProperty("icon_name", "info")
        self.info_action.setCheckable(True)
        self.info_action.setShortcut(QKeySequence("I"))
        self.info_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.info_action.triggered.connect(self.toggle_info)
        self.addAction(self.info_action)
        self._show_info()

    def info_shown(self) -> bool:
        return not self.info.isHidden()

    def toggle_info(self) -> None:
        """Show or hide the info panel and remember it. Showing it in a narrow page keeps
        it there until the page is next resized."""
        self._open = not self.info_shown()
        self._narrow = False
        preferences.save(replace(preferences.load(), info_open=self._open))
        self._show_info()

    def _show_info(self) -> None:
        shown = self._open and not self._narrow
        if shown == self.info_shown():
            return
        self.info.setVisible(shown)
        self.info_action.setChecked(shown)
        if shown:
            self.info_requested.emit(self.grid.current_index())
        self.info_toggled.emit(shown)

    def _on_current_changed(self, index: int) -> None:
        if self.info_shown():
            self.info_requested.emit(index)

    def _save_thumbnail_size(self, size: str) -> None:
        preferences.save(replace(preferences.load(), thumb_size=THUMBNAIL_SIZES[size]))

    def resizeEvent(self, event) -> None:
        narrow = self.width() < INFO_MIN_PAGE_WIDTH
        if narrow != self._narrow:
            self._narrow = narrow
            self._show_info()
        super().resizeEvent(event)
