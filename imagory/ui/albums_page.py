"""The Albums page (docs/ui-revamp.md §6.4): a 4:3 cover tile per album, with its name, photo
count and ⋯ (Rename…, Delete…), or an empty state that offers New album.

No database access: the window's controller passes in each album with its cover photo and
listens to the signals.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory.db import Album, GridPhoto
from imagory.ui import theme
from imagory.ui.albums import counted
from imagory.ui.fonts import role_font
from imagory.ui.icons import icon
from imagory.ui.photo_grid import ThumbnailProvider

COVER_MIN = 208  # the narrowest cover; covers stretch to fill the row
COLUMN_GAP, ROW_GAP = 16, 24
RING = 4  # room around a cover for its hover or focus outline
TEXT_HEIGHT = 8 + 20 + 16  # below the cover: a gap, the name and the count
MARGIN = 24

AlbumCover = tuple[Album, GridPhoto | None]


class NewAlbumButton(QPushButton):
    """The primary "New album" button, in the page header and in the empty state."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("New album", parent)
        self.setProperty("variant", "primary")
        self._tint()

    def _tint(self) -> None:
        self.setIcon(icon("plus", theme.tokens().on_accent, 16))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._tint()


class CoverTile(QWidget):
    """A keyboard-accessible collection tile with a thumbnail, name and photo count."""

    activated = Signal()

    def __init__(
        self,
        name: str,
        photo_count: int,
        cover: GridPhoto | None,
        thumbnails: ThumbnailProvider,
        placeholder: str,
    ) -> None:
        super().__init__()
        self.name = name
        self.count = counted(photo_count, "photo")
        self.cover = cover
        self.thumbnails = thumbnails
        self.placeholder = placeholder
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{name}\n{self.count}")
        self.setAccessibleName(f"{name}, {self.count}")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def cover_rect(self) -> QRect:
        width = self.width() - 2 * RING
        return QRect(RING, RING, width, width * 3 // 4)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.activated.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        tokens = theme.tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        cover = self.cover_rect()
        self._paint_cover(painter, cover, tokens)
        if self.hasFocus() or self.underMouse():
            ring = tokens.focus if self.hasFocus() else tokens.border_control
            painter.setPen(QPen(QColor(ring), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(cover).adjusted(-3, -3, 3, 3), 10, 10)
        top = cover.bottom() + 1 + 8
        for text, px, weight, colour, height in (
            (self.name, 13, QFont.Weight.Medium, tokens.text, 20),
            (self.count, 12, None, tokens.text_muted, 16),
        ):
            font = self.font()
            font.setPixelSize(px)
            font.setWeight(weight or QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(colour))
            line = QRect(cover.left(), top, cover.width(), height)
            elided = painter.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, line.width()
            )
            painter.drawText(line, Qt.AlignmentFlag.AlignVCenter, elided)
            top += height

    def _paint_cover(self, painter: QPainter, rect: QRect, tokens: theme.Tokens) -> None:
        """The newest photo cropped to 4:3, or a placeholder while there is none."""
        painter.save()
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), 8, 8)
        painter.setClipPath(path)
        pixmap = self.thumbnails.thumbnail(0, self.cover) if self.cover else None
        if pixmap is not None and not pixmap.isNull():
            width = min(pixmap.width(), pixmap.height() * 4 // 3)
            height = width * 3 // 4
            source = QRect(
                (pixmap.width() - width) // 2, (pixmap.height() - height) // 2, width, height
            )
            painter.drawPixmap(rect, pixmap, source)
        else:
            painter.fillRect(rect, QColor(tokens.surface_inset))
            placeholder = QRect(0, 0, 32, 32)
            placeholder.moveCenter(rect.center())
            icon(self.placeholder, tokens.text_muted, 32).paint(painter, placeholder)
            painter.setPen(QPen(QColor(tokens.border_subtle), 2))  # half of it is clipped
            painter.drawPath(path)
        painter.restore()


class AlbumTile(CoverTile):
    """One album. Click or Enter opens it; ⋯ (shown on hover and focus) or right-click
    edits it."""

    def __init__(self, page: AlbumsPage, album: Album, cover: GridPhoto | None) -> None:
        super().__init__(album.name, album.photo_count, cover, page.thumbnails, "book-image")
        self.page = page
        self.album = album
        self.activated.connect(lambda: self.page.albumRequested.emit(self.album))
        self.more_button = QToolButton(self)
        self.more_button.setObjectName("tile-menu")
        self.more_button.setFixedSize(32, 32)
        self.more_button.setToolTip("Rename or delete the album")
        self.more_button.setAccessibleName(f"More actions for {album.name}")
        self.more_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.more_button.clicked.connect(
            lambda: self._open_menu(
                self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())
            )
        )
        self.more_button.installEventFilter(self)
        self.more_button.hide()

    def eventFilter(self, watched, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusOut:  # ⋯ goes once the focus has left the tile
            self._show_more(self.hasFocus() or self.underMouse())
        return False

    def menu(self) -> QMenu:
        """The tile's edit menu; its actions are disabled while edits are locked."""
        menu = QMenu(self)
        for text, signal in (
            ("Rename…", self.page.renameRequested),
            (
                "Unpin from sidebar" if self.album.pinned else "Pin to sidebar",
                self.page.pinRequested,
            ),
            ("Delete…", self.page.deleteRequested),
        ):
            action = menu.addAction(text)
            action.setEnabled(self.page.editable)
            action.triggered.connect(lambda _checked=False, s=signal: s.emit(self.album))
        return menu

    def _open_menu(self, pos: QPoint) -> None:
        menu = self.menu()
        menu.exec(pos)
        menu.deleteLater()

    def _show_more(self, shown: bool) -> None:
        if shown:  # the same colour in both themes, so a theme change needs no re-tint
            self.more_button.setIcon(icon("ellipsis", theme.tokens().photo_overlay_text, 16))
        self.more_button.setVisible(shown)
        self.update()

    def enterEvent(self, event) -> None:
        self._show_more(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._show_more(self.hasFocus())
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self._show_more(True)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._show_more(self.underMouse() or self.more_button.hasFocus())
        super().focusOutEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        cover = self.cover_rect()
        self.more_button.move(cover.right() - self.more_button.width() - 7, cover.top() + 8)
        super().resizeEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._open_menu(event.globalPos())


class CoverTiles(QWidget):
    """Tiles in rows that fill the width, as many per row as fit."""

    column_gap = COLUMN_GAP - 2 * RING
    row_gap = ROW_GAP - 2 * RING

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.tiles: list[CoverTile] = []
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_tiles(self, tiles: Sequence[CoverTile]) -> None:
        for tile in self.tiles:
            tile.hide()
            tile.deleteLater()
        self.tiles = list(tiles)
        for tile in tiles:
            tile.setParent(self)
            tile.show()
        self._place()
        self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._place()
        super().resizeEvent(event)

    def refresh_covers(self, _index: int) -> None:
        for tile in self.tiles:
            tile.update()

    def minimumSizeHint(self) -> QSize:
        return QSize(COVER_MIN + 2 * RING, 0)

    def sizeHint(self) -> QSize:
        width = COVER_MIN + 2 * RING
        return QSize(width, self.heightForWidth(width))

    def heightForWidth(self, width: int) -> int:
        # Let the scroll area negotiate the scrollbar before resizing the tiles.
        columns, _, height = self._tile_geometry(width)
        rows = -(-len(self.tiles) // columns)
        return max(0, rows * (height + self.row_gap) - self.row_gap)

    def _tile_geometry(self, available_width: int) -> tuple[int, int, int]:
        columns = max(
            1,
            (available_width + self.column_gap) // (COVER_MIN + 2 * RING + self.column_gap),
        )
        width = (available_width - self.column_gap * (columns - 1)) // columns
        height = (width - 2 * RING) * 3 // 4 + 2 * RING + TEXT_HEIGHT
        return columns, width, height

    def _place(self) -> None:
        columns, width, height = self._tile_geometry(self.width())
        for i, tile in enumerate(self.tiles):
            row, column = divmod(i, columns)
            tile.setGeometry(
                column * (width + self.column_gap), row * (height + self.row_gap), width, height
            )


class AlbumsPage(QScrollArea):
    """Every album as a cover tile, in the order given."""

    albumRequested = Signal(object)  # Album
    renameRequested = Signal(object)  # Album
    pinRequested = Signal(object)  # Album
    deleteRequested = Signal(object)  # Album
    newRequested = Signal()

    def __init__(self, thumbnails: ThumbnailProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("albums-page")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Tab goes to the tiles
        self.thumbnails = thumbnails
        self.editable = True

        content = QWidget(self)
        column = QVBoxLayout(content)
        side = MARGIN - RING
        column.setContentsMargins(side, side, side, 2 * MARGIN)
        self.empty = QWidget(content)
        empty = QVBoxLayout(self.empty)
        empty.setSpacing(8)
        heading = QLabel("No albums yet", self.empty)
        heading.setFont(role_font(16, QFont.Weight.DemiBold))
        text = QLabel("Create an album, then select photos and use Add to album.", self.empty)
        text.setObjectName("muted")
        text.setWordWrap(True)
        self.empty_button = NewAlbumButton(self.empty)
        self.empty_button.clicked.connect(self.newRequested)
        empty.addStretch(1)
        for label in (heading, text):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.addWidget(label)
        empty.addSpacing(8)
        empty.addWidget(self.empty_button, 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addStretch(1)
        self.grid = CoverTiles(content)
        thumbnails.ready.connect(self.grid.refresh_covers)
        column.addWidget(self.empty, 1)
        column.addWidget(self.grid)
        column.addStretch(0)
        self.setWidget(content)

    def tiles(self) -> list[AlbumTile]:
        return cast(list[AlbumTile], self.grid.tiles)

    def set_albums(self, albums: Sequence[AlbumCover]) -> None:
        """``(album, cover photo)`` pairs. A focused tile stays focused."""
        focused = next(
            (t.album.id for t in self.tiles() if t.hasFocus() or t.more_button.hasFocus()), None
        )
        self.grid.set_tiles([AlbumTile(self, album, cover) for album, cover in albums])
        self.empty.setVisible(not albums)
        self.grid.setVisible(bool(albums))
        for tile in self.tiles():
            if tile.album.id == focused:
                tile.setFocus()

    def set_editable(self, editable: bool) -> None:
        """New, rename and delete are locked while a scan or a cleanup runs."""
        self.editable = editable
        self.empty_button.setEnabled(editable)
