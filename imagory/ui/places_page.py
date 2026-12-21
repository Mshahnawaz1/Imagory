"""Browse photos by their matched place using the same cover tiles as Albums."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from imagory.db import PlaceCollection
from imagory.ui.albums_page import MARGIN, RING, CoverTile, CoverTiles
from imagory.ui.fonts import role_font
from imagory.ui.photo_grid import ThumbnailProvider

EMPTY_PLACES = "No places yet\nPlaces shows photos near a location in the offline list."


class PlacesPage(QScrollArea):
    placeRequested = Signal(str)

    def __init__(self, thumbnails: ThumbnailProvider, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.thumbnails = thumbnails

        content = QWidget(self)
        column = QVBoxLayout(content)
        side = MARGIN - RING
        column.setContentsMargins(side, side, side, 2 * MARGIN)
        self.empty = QLabel(EMPTY_PLACES, content)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setFont(role_font(14, QFont.Weight.Medium))
        column.addWidget(self.empty, 1)
        self.grid = CoverTiles(content)
        thumbnails.ready.connect(self.grid.refresh_covers)
        column.addWidget(self.grid)
        column.addStretch(0)
        self.setWidget(content)

    def set_status(self, message: str) -> None:
        self.set_places([])
        self.empty.setText(message)

    def set_places(self, places: list[PlaceCollection]) -> None:
        focused = next((tile.name for tile in self.grid.tiles if tile.hasFocus()), None)
        tiles = []
        for place in places:
            tile = CoverTile(place.name, place.photo_count, place.cover, self.thumbnails, "map-pin")
            tile.activated.connect(lambda name=place.name: self.placeRequested.emit(name))
            tiles.append(tile)
        self.grid.set_tiles(tiles)
        self.grid.setVisible(bool(tiles))
        self.empty.setText(EMPTY_PLACES)
        self.empty.setVisible(not tiles)
        if focused is not None:
            self.focus_place(focused)

    def focus_place(self, name: str) -> None:
        tile = next((tile for tile in self.grid.tiles if tile.name == name), None)
        if tile is not None:
            self.ensureWidgetVisible(tile)
            tile.setFocus(Qt.FocusReason.BacktabFocusReason)
