"""The People page and a person's avatar for the page header (docs/ui-revamp.md §6.3). No
database access.

The page has the tabs People, Unnamed groups and Hidden. A person is a round cover with the
name and photo count under it: a face crop when the person has one, else their newest photo
cropped round, else their initial. The window passes people, covers and the groups page in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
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
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory import preferences
from imagory.db import FaceCrop, GridPhoto, Person
from imagory.ui import theme
from imagory.ui.fonts import role_font
from imagory.ui.icons import icon
from imagory.ui.photo_grid import ThumbnailProvider

if TYPE_CHECKING:
    from imagory.ui.face_groups_page import FaceGroupsPage

TILE_WIDTH, TILE_HEIGHT = 136, 178
AVATAR, HEADER_AVATAR = 120, 28
GAP = 16  # between tiles, across and down
MENU_SIZE = 28
PEOPLE_TAB, GROUPS_TAB, HIDDEN_TAB = range(3)
TAB_NAMES = ("People", "Unnamed groups", "Hidden")
NO_PEOPLE = "No people yet. Names come from Google Takeout, or select photos and use Add to person."

PersonCover = tuple[Person, FaceCrop | GridPhoto | None]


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


def cover_pixmap(
    photos: ThumbnailProvider, faces: ThumbnailProvider | None, cover: FaceCrop | GridPhoto | None
) -> QPixmap | None:
    """The cover's picture from the right provider, or None (initial) while it loads."""
    if isinstance(cover, FaceCrop):
        return None if faces is None else faces.thumbnail(0, cover)
    return None if cover is None else photos.thumbnail(0, cover)


class CoverTile(QWidget):
    """A tile with a round cover at its top and ⋯ on hover or focus. Subclasses give the menu
    (``open_menu``) and paint what is under the cover."""

    def __init__(self, width: int, menu_tip: str) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedWidth(width)
        self.menu_button = QToolButton(self)
        self.menu_button.setObjectName("tile-menu")
        self.menu_button.setIcon(icon("ellipsis", theme.tokens().photo_overlay_text, 16))
        self.menu_button.setToolTip(menu_tip)
        self.menu_button.setAccessibleName(menu_tip)
        self.menu_button.setFixedSize(MENU_SIZE, MENU_SIZE)
        self.menu_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.menu_button.move((width + AVATAR) // 2 - MENU_SIZE, 8)
        self.menu_button.clicked.connect(
            lambda: self.open_menu(
                self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())
            )
        )
        self.menu_button.installEventFilter(self)
        self.menu_button.hide()

    def eventFilter(self, watched, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FocusOut:  # ⋯ goes once the focus has left the tile
            self.menu_button.setVisible(self.hasFocus() or self.underMouse())
        return False

    def open_menu(self, pos: QPoint) -> None:
        raise NotImplementedError

    def cover_rect(self) -> QRect:
        return QRect((self.width() - AVATAR) // 2, 8, AVATAR, AVATAR)

    def paint_tile(
        self,
        painter: QPainter,
        cover: QPixmap | None,
        name: str,
        dim: bool,
        selected: bool = False,
    ) -> None:
        """The hover, selection and focus marks and the round cover; ``dim`` fades the cover
        and what is painted after it."""
        t = theme.tokens()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        frame = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if selected or self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.selected if selected else t.hover))
            painter.drawRoundedRect(frame, 8, 8)
        if selected or self.hasFocus():
            style = Qt.PenStyle.DashLine if self.hasFocus() else Qt.PenStyle.SolidLine
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(t.focus), 2, style))
            painter.drawRoundedRect(frame, 8, 8)
        if dim or not self.isEnabled():
            painter.setOpacity(0.5)
        draw_cover(painter, self.cover_rect(), cover, name, self.palette(), AVATAR / 2)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.open_menu(event.globalPos())

    def enterEvent(self, event: QEnterEvent) -> None:
        self.menu_button.show()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.menu_button.setVisible(self.hasFocus())
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self.menu_button.show()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.menu_button.setVisible(self.underMouse() or self.menu_button.hasFocus())
        super().focusOutEvent(event)


class TileFlow(QWidget):
    """Tiles of one size in rows that fill the width, as many per row as fit."""

    def __init__(self, parent: QWidget | None = None) -> None:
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
        for tile in self.tiles:
            tile.setParent(self)
            tile.show()
        self._place()
        self.updateGeometry()

    def columns(self, width: int) -> int:
        return max(1, (width + GAP) // (self.tiles[0].width() + GAP)) if self.tiles else 1

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if not self.tiles:
            return 0
        rows = -(-len(self.tiles) // self.columns(width))
        return rows * self.tiles[0].height() + (rows - 1) * GAP

    def sizeHint(self) -> QSize:
        width = 4 * (TILE_WIDTH + GAP)
        return QSize(width, self.heightForWidth(width))

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._place()
        super().resizeEvent(event)

    def _place(self) -> None:
        columns = self.columns(self.width())
        for i, tile in enumerate(self.tiles):
            row, column = divmod(i, columns)
            tile.move(column * (tile.width() + GAP), row * (tile.height() + GAP))


class PersonTile(CoverTile):
    """One person: round cover, name and photo count. Click to open, right-click or ⋯ for
    edits."""

    def __init__(
        self, page: PeoplePage, person: Person, cover: FaceCrop | GridPhoto | None
    ) -> None:
        super().__init__(TILE_WIDTH, "Edit person")
        self.page = page
        self.person = person
        self.cover = cover
        self.setFixedHeight(TILE_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{person.name}\n{_plural(person.photo_count)}")
        self.setAccessibleName(f"{person.name}, {_plural(person.photo_count)}")

    def open_menu(self, pos: QPoint) -> None:
        self.page.menuRequested.emit(self.person.id, pos)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.page.personRequested.emit(self.person.id)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.page.personRequested.emit(self.person.id)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        pixmap = self.page.cover_pixmap(self.cover)
        self.paint_tile(painter, pixmap, self.person.name, self.person.hidden)
        t = theme.tokens()
        line = QRect(4, self.cover_rect().bottom() + 8, self.width() - 8, 20)
        painter.setFont(role_font(13, QFont.Weight.Medium))
        painter.setPen(QColor(t.text))
        name = painter.fontMetrics().elidedText(
            self.person.name, Qt.TextElideMode.ElideRight, line.width()
        )
        painter.drawText(line, Qt.AlignmentFlag.AlignCenter, name)
        painter.setFont(role_font(12))
        painter.setPen(QColor(t.text_muted))
        count = _plural(self.person.photo_count)
        painter.drawText(line.translated(0, 18), Qt.AlignmentFlag.AlignCenter, count)


class _PeopleList(QScrollArea):
    """A scrolling flow of person tiles, with a line to show while it has none."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Tab goes to the tiles
        content = QWidget(self)
        self.empty = QLabel(content)
        self.empty.setObjectName("muted")
        self.empty.setWordWrap(True)
        self.flow = TileFlow(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.addWidget(self.empty)
        layout.addWidget(self.flow)
        layout.addStretch(1)
        self.setWidget(content)

    def set_tiles(self, tiles: Sequence[PersonTile], empty_text: str) -> None:
        self.flow.set_tiles(tiles)
        self.empty.setText(empty_text)
        self.empty.setVisible(not tiles)


class PeoplePage(QWidget):
    """Tabs for the people (most photos first), the unnamed face groups and the hidden people.

    ``search_box`` filters the people by name; the window puts it in the page header.
    """

    personRequested = Signal(int)  # person id
    menuRequested = Signal(int, QPoint)  # person id, global position for the edit menu
    settingsRequested = Signal()  # the hint's link to Settings › Face recognition
    hintDismissed = Signal()

    def __init__(
        self,
        thumbnails: ThumbnailProvider,
        parent: QWidget | None = None,
        *,
        face_crops: ThumbnailProvider | None = None,
        groups: FaceGroupsPage | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("people-page")
        self.thumbnails = thumbnails
        self.face_crops = face_crops
        thumbnails.ready.connect(self._on_cover_ready)
        if face_crops is not None:
            face_crops.ready.connect(self._on_cover_ready)
        self._people: Sequence[PersonCover] = ()
        self._group_count = 0
        self._face_action: Callable[[], None] | None = None
        self._groups = groups

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search people")
        self.search_box.setAccessibleName("Search people")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setMaximumWidth(320)
        self.search_box.textChanged.connect(self._fill)

        self.hint = self._build_hint()
        self.face_status = QWidget(self)
        self.face_status_text = QLabel(self.face_status)
        self.face_status_text.setWordWrap(True)
        self.face_status_text.setObjectName("muted")
        self.face_action = QPushButton(self.face_status)
        self.face_action.setProperty("variant", "secondary")
        self.face_action.clicked.connect(self._run_face_action)
        status_row = QHBoxLayout(self.face_status)
        status_row.setContentsMargins(24, 12, 24, 0)
        status_row.addWidget(self.face_status_text, 1)
        status_row.addWidget(self.face_action)
        self.face_status.hide()
        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        for name in TAB_NAMES:
            self.tabs.addTab(name)
        shown, hidden = _PeopleList(self), _PeopleList(self)
        self._lists = shown, hidden
        self.shown, self.empty = shown.flow, shown.empty
        self.hidden, self.hidden_empty = hidden.flow, hidden.empty
        self.stack = QStackedWidget(self)
        self.stack.addWidget(shown)
        self.stack.addWidget(groups if groups is not None else QWidget())
        self.stack.addWidget(hidden)
        self.tabs.currentChanged.connect(self._on_tab)
        if groups is not None:
            groups.countChanged.connect(self._set_group_count)

        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(16, 8, 16, 0)
        tab_row.addWidget(self.tabs)
        tab_row.addStretch(1)
        line = QFrame(self)
        line.setObjectName("hairline")
        line.setFixedHeight(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.hint)
        layout.addLayout(tab_row)
        layout.addWidget(line)
        layout.addWidget(self.face_status)
        layout.addWidget(self.stack, 1)
        self._fill()

    def _build_hint(self) -> QWidget:
        holder = QWidget(self)
        card = QFrame(holder)
        card.setProperty("card", "true")
        text = QLabel(
            'To find faces, <a href="settings">set up the face recognition extension</a>. '
            "People can also come from Takeout or from tags you add to photos.",
            card,
        )
        text.setWordWrap(True)
        text.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        text.linkActivated.connect(lambda _link: self.settingsRequested.emit())
        self.dismiss_button = QToolButton(card)
        self.dismiss_button.setObjectName("header-icon")
        self.dismiss_button.setToolTip("Don't show this again")
        self.dismiss_button.setAccessibleName("Dismiss the face recognition hint")
        self.dismiss_button.setFixedSize(24, 24)
        self.dismiss_button.clicked.connect(self._dismiss_hint)
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 6, 6, 6)
        row.addWidget(text, 1)
        row.addWidget(self.dismiss_button)
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(24, 16, 24, 0)
        outer.addWidget(card)
        holder.hide()
        self._tint()
        return holder

    def _tint(self) -> None:
        self.dismiss_button.setIcon(icon("x", theme.tokens().text_secondary, 16))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "dismiss_button"):
            self._tint()

    # --- public API ----------------------------------------------------------------------

    def set_people(self, people: Sequence[PersonCover]) -> None:
        """``(person, cover)`` pairs, most photos first."""
        self._people = people
        self._fill()

    def people_count(self) -> int:
        """How many people are not hidden, whatever the search shows."""
        return sum(not person.hidden for person, _ in self._people)

    def group_count(self) -> int:
        return self._group_count

    def set_face_setup(self, ready: bool) -> None:
        """Without face recognition set up, the hint shows until it is dismissed for good."""
        self.hint.setVisible(not ready and not preferences.load().people_hint_dismissed)

    def set_face_status(
        self,
        text: str,
        action: str = "",
        callback: Callable[[], None] | None = None,
    ) -> None:
        self.face_status_text.setText(text)
        self._face_action = callback
        self.face_action.setText(action)
        if not action and self.face_action.hasFocus():
            self.tabs.setFocus()
        self.face_action.setVisible(bool(action))
        self.face_status.setVisible(bool(text))

    def review_groups(self) -> None:
        self.show_tab(GROUPS_TAB)
        if self._groups is not None:
            self._groups.focus_first_group()

    def _run_face_action(self) -> None:
        if self._face_action is not None:
            self._face_action()

    def show_tab(self, tab: int) -> None:
        """One of ``PEOPLE_TAB``, ``GROUPS_TAB`` and ``HIDDEN_TAB``."""
        self.tabs.setCurrentIndex(tab)

    def tiles(self) -> list[PersonTile]:
        return self.shown.tiles + self.hidden.tiles

    def reveal_tile(self, tile: PersonTile) -> None:
        self._lists[int(tile.person.hidden)].ensureWidgetVisible(tile)

    def cover_pixmap(self, cover: FaceCrop | GridPhoto | None) -> QPixmap | None:
        return cover_pixmap(self.thumbnails, self.face_crops, cover)

    # --- internals -----------------------------------------------------------------------

    def _fill(self) -> None:
        needle = self.search_box.text().strip().casefold()
        matches = [(p, c) for p, c in self._people if needle in p.name.casefold()]
        empty = (NO_PEOPLE, "No hidden people.")
        for people_list, hidden, text in zip(self._lists, (False, True), empty, strict=True):
            tiles = [PersonTile(self, p, c) for p, c in matches if p.hidden == hidden]
            people_list.set_tiles(tiles, "No people match your search." if needle else text)
        self._label_tabs()

    def _label_tabs(self) -> None:
        shown = self.people_count()
        counts = (shown, self._group_count, len(self._people) - shown)
        for tab, (name, count) in enumerate(zip(TAB_NAMES, counts, strict=True)):
            self.tabs.setTabText(tab, f"{name}  {count:,}")

    def _set_group_count(self, count: int) -> None:
        self._group_count = count
        self._label_tabs()

    def _on_tab(self, tab: int) -> None:
        self.stack.setCurrentIndex(tab)
        self.search_box.setEnabled(tab != GROUPS_TAB)  # groups have no names to search

    def _dismiss_hint(self) -> None:
        preferences.save(replace(preferences.load(), people_hint_dismissed=True))
        self.hint.hide()
        self.hintDismissed.emit()

    def _on_cover_ready(self, _index: int) -> None:
        for tile in self.tiles():
            tile.update()


class PersonAvatar(QWidget):
    """The small round cover in the page header while it shows one person."""

    def __init__(
        self,
        thumbnails: ThumbnailProvider,
        parent: QWidget | None = None,
        *,
        face_crops: ThumbnailProvider | None = None,
    ) -> None:
        super().__init__(parent)
        self.thumbnails = thumbnails
        self.face_crops = face_crops
        self.person: Person | None = None
        self.cover: FaceCrop | GridPhoto | None = None
        self.setFixedSize(HEADER_AVATAR, HEADER_AVATAR)
        thumbnails.ready.connect(self._on_cover_ready)
        if face_crops is not None:
            face_crops.ready.connect(self._on_cover_ready)

    def set_person(self, person: Person, cover: FaceCrop | GridPhoto | None) -> None:
        self.person, self.cover = person, cover
        self.update()

    def _on_cover_ready(self, _index: int) -> None:
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if self.person is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pixmap = cover_pixmap(self.thumbnails, self.face_crops, self.cover)
        draw_cover(
            painter, self.rect(), pixmap, self.person.name, self.palette(), HEADER_AVATAR / 2
        )
