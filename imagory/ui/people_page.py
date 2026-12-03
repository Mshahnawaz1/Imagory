"""The People page and the person bar (PRD §8.9). No database access.

The page shows a round avatar with the name under it for each person, and the bar sits above
the grid while it shows one person. A cover is a face crop when the person has one, else their
newest photo cropped round, else their initial. The window passes people, covers and actions in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from html import escape

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QContextMenuEvent,
    QEnterEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory.db import FaceCrop, GridPhoto, Person
from imagory.ui.photo_grid import ThumbnailProvider

TILE_MIN, TILE_MAX, GAP, LABEL = 130, 180, 8, 44
AVATAR = 40
# A menu button sitting on a picture uses the same colours in both themes (also face groups).
MENU_STYLE = (
    "QToolButton { background: rgba(0, 0, 0, 140); color: white; border: 0;"
    " border-radius: 14px; font-size: 14pt; font-weight: bold; padding: 0; }"
    "QToolButton:hover { background: rgba(0, 0, 0, 200); }"
)

PersonCover = tuple[Person, FaceCrop | GridPhoto | None]
PersonAction = tuple[str, Callable[[], None]]


def _plural(n: int) -> str:
    return f"{n:,} photo" if n == 1 else f"{n:,} photos"


def draw_cover(
    painter: QPainter,
    rect: QRect,
    cover: QPixmap | None,
    name: str,
    palette: QPalette,
    radius: float,
) -> None:
    """A person's cover in ``rect``: the picture cropped to a square, or their initial.
    ``radius`` is half the side for a round avatar."""
    painter.save()
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), radius, radius)
    painter.setClipPath(path)
    if cover is not None and not cover.isNull():
        side = min(cover.width(), cover.height())
        # Faces sit high in most portraits, so a tall photo keeps more of its top.
        source = QRect((cover.width() - side) // 2, (cover.height() - side) // 4, side, side)
        painter.drawPixmap(rect, cover, source)
    else:
        painter.fillRect(rect, palette.color(QPalette.ColorRole.AlternateBase))
        font = painter.font()
        font.setPixelSize(max(rect.height() // 2, 8))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name[:1].upper())
    painter.restore()


class PersonTile(QWidget):
    """One person: round avatar, name and photo count. Click to open, right-click or ⋮ for edits."""

    def __init__(
        self, page: PeoplePage, person: Person, cover: FaceCrop | GridPhoto | None
    ) -> None:
        super().__init__()
        self.page = page
        self.person = person
        self.cover = cover
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{person.name}\n{_plural(person.photo_count)}")
        self.menu_button = QToolButton(self)
        self.menu_button.setText("⋮")
        self.menu_button.setToolTip("Edit person")
        self.menu_button.setFixedSize(28, 28)
        self.menu_button.setStyleSheet(MENU_STYLE)
        self.menu_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.menu_button.clicked.connect(
            lambda: self._menu(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))
        )
        self.menu_button.hide()

    def _menu(self, pos: QPoint) -> None:
        self.page.menuRequested.emit(self.person.id, pos)

    def enterEvent(self, event: QEnterEvent) -> None:
        self.menu_button.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.menu_button.setVisible(self.hasFocus())
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self.menu_button.show()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.menu_button.setVisible(self.underMouse())
        super().focusOutEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        avatar = self._avatar_rect()
        self.menu_button.move(avatar.right() - self.menu_button.width() - 2, avatar.top() + 2)
        super().resizeEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.page.personRequested.emit(self.person.id)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._menu(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.page.personRequested.emit(self.person.id)
        else:
            super().keyPressEvent(event)

    def _avatar_rect(self) -> QRect:
        side = min(self.width(), self.height() - LABEL)
        return QRect((self.width() - side) // 2, 0, side, side)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.person.hidden or not self.isEnabled():
            painter.setOpacity(0.5)
        avatar = self._avatar_rect()
        draw_cover(
            painter,
            avatar,
            self.page.cover_pixmap(self.cover),
            self.person.name,
            self.palette(),
            avatar.width() / 2,
        )
        palette = self.palette()
        painter.setPen(palette.color(QPalette.ColorRole.WindowText))
        font = self.font()
        font.setBold(True)
        painter.setFont(font)
        below = QRect(4, avatar.bottom() + 6, self.width() - 8, LABEL - 6)
        name = painter.fontMetrics().elidedText(
            self.person.name, Qt.TextElideMode.ElideRight, below.width()
        )
        painter.drawText(below, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, name)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() - 1)
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(
            below,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            _plural(self.person.photo_count),
        )
        if self.hasFocus():
            painter.setOpacity(1)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 2))
            painter.drawEllipse(QRectF(avatar).adjusted(1, 1, -1, -1))


class _TileFlow(QWidget):
    """Avatar tiles in rows that fill the width, as many per row as fit."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.tiles: list[PersonTile] = []
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_tiles(self, tiles: list[PersonTile]) -> None:
        for tile in self.tiles:
            tile.deleteLater()
        self.tiles = tiles
        for tile in tiles:
            tile.setParent(self)
            tile.show()
        self._place()
        self.updateGeometry()

    @staticmethod
    def _columns(width: int) -> tuple[int, int]:
        """How many tiles fit in a row of ``width``, and their side."""
        columns = max(1, (width + GAP) // (TILE_MIN + GAP))
        return columns, min(TILE_MAX, (width - GAP * (columns - 1)) // columns)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if not self.tiles:
            return 0
        columns, side = self._columns(width)
        rows = -(-len(self.tiles) // columns)
        return rows * (side + LABEL) + (rows - 1) * GAP

    def sizeHint(self) -> QSize:
        return QSize(TILE_MAX * 4, self.heightForWidth(TILE_MAX * 4))

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._place()
        super().resizeEvent(event)

    def _place(self) -> None:
        columns, side = self._columns(self.width())
        for i, tile in enumerate(self.tiles):
            row, column = divmod(i, columns)
            tile.setGeometry(column * (side + GAP), row * (side + LABEL + GAP), side, side + LABEL)


def cover_pixmap(
    photos: ThumbnailProvider, faces: ThumbnailProvider | None, cover: FaceCrop | GridPhoto | None
) -> QPixmap | None:
    """The cover's picture from the right provider, or None (initial) while it loads."""
    if isinstance(cover, FaceCrop):
        return None if faces is None else faces.thumbnail(0, cover)
    return None if cover is None else photos.thumbnail(0, cover)


class PeoplePage(QScrollArea):
    """Every person as a tile, most photos first; hidden people in a closed list below."""

    personRequested = Signal(int)  # person id
    menuRequested = Signal(int, QPoint)  # person id, global position for the edit menu

    def __init__(
        self,
        thumbnails: ThumbnailProvider,
        parent: QWidget | None = None,
        *,
        face_crops: ThumbnailProvider | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("people-page")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.thumbnails = thumbnails
        self.face_crops = face_crops
        thumbnails.ready.connect(self._on_cover_ready)
        if face_crops is not None:
            face_crops.ready.connect(self._on_cover_ready)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        self.title = QLabel("People", content)
        self.title.setObjectName("page-title")
        self.empty = QLabel(
            "No people yet. Names come from Google Takeout, or select photos and use "
            "People > Add to person.",
            content,
        )
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        self.shown = _TileFlow(content)
        self.hidden_toggle = QToolButton(content)
        self.hidden_toggle.setCheckable(True)
        self.hidden_toggle.toggled.connect(self._show_hidden)
        self.hidden = _TileFlow(content)
        self.hidden.setVisible(False)
        layout.addWidget(self.title)
        layout.addWidget(self.empty)
        layout.addWidget(self.shown)
        layout.addWidget(self.hidden_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.hidden)
        layout.addStretch(1)
        self.setWidget(content)

    def set_people(self, people: Sequence[PersonCover]) -> None:
        """``(person, cover)`` pairs, most photos first."""
        self.shown.set_tiles([PersonTile(self, p, c) for p, c in people if not p.hidden])
        hidden = [PersonTile(self, p, c) for p, c in people if p.hidden]
        self.hidden.set_tiles(hidden)
        self.empty.setVisible(not people)
        self.hidden_toggle.setVisible(bool(hidden))
        self._show_hidden(self.hidden_toggle.isChecked())

    def tiles(self) -> list[PersonTile]:
        return self.shown.tiles + self.hidden.tiles

    def cover_pixmap(self, cover: FaceCrop | GridPhoto | None) -> QPixmap | None:
        return cover_pixmap(self.thumbnails, self.face_crops, cover)

    def _show_hidden(self, shown: bool) -> None:
        self.hidden.setVisible(shown and bool(self.hidden.tiles))
        count = len(self.hidden.tiles)
        self.hidden_toggle.setText(f"{'▾' if shown else '▸'}  Hidden people   {count:,}")

    def _on_cover_ready(self, _index: int) -> None:
        for tile in self.tiles():
            tile.update()


class _Avatar(QWidget):
    def __init__(self, bar: PersonBar) -> None:
        super().__init__(bar)
        self.bar = bar
        self.setFixedSize(AVATAR, AVATAR)

    def paintEvent(self, _event: QPaintEvent) -> None:
        person, cover = self.bar.person, self.bar.cover
        if person is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pixmap = cover_pixmap(self.bar.thumbnails, self.bar.face_crops, cover)
        draw_cover(painter, self.rect(), pixmap, person.name, self.palette(), AVATAR / 2)


class PersonBar(QWidget):
    """Above the grid while it shows one person: back to People, cover, name, and edits."""

    backRequested = Signal()

    def __init__(
        self,
        thumbnails: ThumbnailProvider,
        parent: QWidget | None = None,
        *,
        face_crops: ThumbnailProvider | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("person-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.thumbnails = thumbnails
        self.face_crops = face_crops
        self.person: Person | None = None
        self.cover: FaceCrop | GridPhoto | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        back = QPushButton("‹ People", self)
        back.setToolTip("Show all people")
        back.clicked.connect(self.backRequested)
        self.avatar = _Avatar(self)
        self.name = QLabel(self)
        self.actions_row = QHBoxLayout()
        row.addWidget(back)
        row.addSpacing(8)
        row.addWidget(self.avatar)
        row.addWidget(self.name, 1)
        row.addLayout(self.actions_row)
        self.buttons: list[QPushButton] = []
        self._actions_enabled = True
        thumbnails.ready.connect(lambda _i: self.avatar.update())
        if face_crops is not None:
            face_crops.ready.connect(lambda _i: self.avatar.update())

    def set_person(
        self,
        person: Person,
        cover: FaceCrop | GridPhoto | None,
        actions: Sequence[PersonAction],
    ) -> None:
        self.person, self.cover = person, cover
        self.name.setText(
            f"<b style='font-size: 13pt'>{escape(person.name)}</b>"
            f"&nbsp;&nbsp;<span style='color: palette(placeholder-text)'>"
            f"{_plural(person.photo_count)}{' · hidden' if person.hidden else ''}</span>"
        )
        for button in self.buttons:
            button.deleteLater()
        self.buttons = []
        for text, slot in actions:
            button = QPushButton(text, self)
            button.clicked.connect(slot)
            button.setEnabled(self._actions_enabled)
            self.actions_row.addWidget(button)
            self.buttons.append(button)
        self.avatar.update()

    def set_actions_enabled(self, enabled: bool) -> None:
        """Edits are locked while a scan or a cleanup runs."""
        self._actions_enabled = enabled
        for button in self.buttons:
            button.setEnabled(enabled)
