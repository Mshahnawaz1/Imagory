"""The Unnamed groups page: one round tile per Face group, to name, hide or join to a person.
No database or file access: the window passes groups in and listens to the signals.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QContextMenuEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QCompleter,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory.db import FaceGroup
from imagory.ui.people_page import draw_cover
from imagory.ui.photo_grid import ThumbnailProvider

GroupTile = tuple[FaceGroup, tuple[int, str] | None]  # the group and its suggestion (id, name)

TILE_WIDTH, AVATAR, GAP = 168, 128, 8
# The menu button sits on the face crop, so it uses the same colours in both themes.
_MENU_STYLE = (
    "QToolButton { background: rgba(0, 0, 0, 140); color: white; border: 0;"
    " border-radius: 14px; font-size: 14pt; font-weight: bold; padding: 0; }"
    "QToolButton:hover { background: rgba(0, 0, 0, 200); }"
)


def _faces(n: int) -> str:
    return f"{n:,} face" if n == 1 else f"{n:,} faces"


class _GroupTile(QWidget):
    """A group's round cover, face count, name box, suggestion chip and menu."""

    def __init__(
        self, page: FaceGroupsPage, group: FaceGroup, suggestion: tuple[int, str] | None
    ) -> None:
        super().__init__()
        self.page = page
        self.group = group
        self.selected = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedWidth(TILE_WIDTH)
        self.setToolTip(f"{_faces(group.faces)} in {group.photos:,} photos")

        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(4)
        column.addSpacing(AVATAR)  # the cover is painted here
        count = QLabel(_faces(group.faces), self)
        count.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        count.setStyleSheet("color: palette(placeholder-text);")
        column.addWidget(count)

        self.name_box = QLineEdit(self)
        self.name_box.setPlaceholderText("Name")
        self.name_box.setClearButtonEnabled(True)
        completer = QCompleter(page.names_model, self.name_box)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.name_box.setCompleter(completer)
        self.name_box.returnPressed.connect(self._name_entered)
        self.name_box.setVisible(not group.hidden)
        column.addWidget(self.name_box)

        self.suggestion = None if group.hidden else suggestion
        self.chip = self._make_chip()
        column.addWidget(self.chip)
        self.setFixedHeight(self.sizeHint().height())

        self.hide_action = QAction("Unhide" if group.hidden else "Not a person / Hide", self)
        self.hide_action.triggered.connect(self._hide_or_unhide)
        self.menu_button = QToolButton(self)
        self.menu_button.setText("⋮")
        self.menu_button.setToolTip("Group actions")
        self.menu_button.setFixedSize(28, 28)
        self.menu_button.setStyleSheet(_MENU_STYLE)
        self.menu_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.menu_button.move(TILE_WIDTH - 28 - 12, 12)
        self.menu_button.clicked.connect(
            lambda: self._menu(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))
        )
        self.menu_button.hide()
        self.set_actions_enabled(page.actions_enabled)

    def _make_chip(self) -> QWidget:
        """ "Is this Ana?" with Yes and No. Hidden without a suggestion, but it keeps its space
        so every tile in a row has the same height."""
        chip = QWidget(self)
        policy = chip.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        chip.setSizePolicy(policy)
        column = QVBoxLayout(chip)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        label = QLabel(chip)
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        buttons = QHBoxLayout()
        buttons.setSpacing(4)
        self.yes = QPushButton("Yes", chip)
        self.no = QPushButton("No", chip)
        buttons.addWidget(self.yes)
        buttons.addWidget(self.no)
        column.addWidget(label)
        column.addLayout(buttons)
        chip.setVisible(self.suggestion is not None)
        if self.suggestion is not None:
            person_id, name = self.suggestion
            shown = label.fontMetrics().elidedText(
                name, Qt.TextElideMode.ElideRight, TILE_WIDTH - 90
            )
            label.setText(f"Is this <b>{escape(shown)}</b>?")
            answered = self.page.suggestionAnswered
            self.yes.clicked.connect(lambda: answered.emit(self.group.id, person_id, True))
            self.no.clicked.connect(lambda: answered.emit(self.group.id, person_id, False))
        return chip

    def set_actions_enabled(self, enabled: bool) -> None:
        for widget in (self.name_box, self.yes, self.no, self.menu_button):
            widget.setEnabled(enabled)

    def set_selected(self, selected: bool) -> None:
        # A hidden group is never selected, so Name these… can't name it by accident.
        self.selected = selected and not self.group.hidden
        self.update()

    def _name_entered(self) -> None:
        name = self.name_box.text().strip()
        if name:
            self.page.nameEntered.emit([self.group.id], name)

    def _hide_or_unhide(self) -> None:
        if self.group.hidden:
            self.page.unhideRequested.emit(self.group.id)
        else:
            self.page.hideRequested.emit(
                self.page.selected_ids() if self.selected else [self.group.id]
            )

    def _menu(self, pos: QPoint) -> None:
        if not self.page.actions_enabled:
            return
        menu = QMenu(self)
        menu.addAction(self.hide_action)
        menu.exec(pos)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._menu(event.globalPos())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            self.page.tile_clicked(self, event.modifiers())

    def enterEvent(self, event) -> None:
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

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        palette = self.palette()
        highlight = palette.color(QPalette.ColorRole.Highlight)
        frame = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.selected:
            painter.setOpacity(0.18)
            painter.setBrush(highlight)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(frame, 10, 10)
            painter.setOpacity(1)
        if self.selected or self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(highlight)
            painter.drawRoundedRect(frame, 10, 10)
        if self.group.hidden or not self.isEnabled():
            painter.setOpacity(0.5)
        rect = QRect((TILE_WIDTH - AVATAR) // 2, 8, AVATAR, AVATAR)
        pixmap = self.page.crops.thumbnail(0, self.group.cover)
        draw_cover(painter, rect, pixmap, "?", palette, AVATAR / 2)


class _Flow(QWidget):
    """Tiles of one size in rows that fill the width."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.tiles: list[_GroupTile] = []
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_tiles(self, tiles: list[_GroupTile]) -> None:
        for tile in self.tiles:
            tile.deleteLater()
        self.tiles = tiles
        for tile in tiles:
            tile.setParent(self)
            tile.show()
        self._place()
        self.updateGeometry()

    @staticmethod
    def _columns(width: int) -> int:
        return max(1, (width + GAP) // (TILE_WIDTH + GAP))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if not self.tiles:
            return 0
        rows = -(-len(self.tiles) // self._columns(width))
        return rows * self.tiles[0].height() + (rows - 1) * GAP

    def sizeHint(self) -> QSize:
        return QSize(TILE_WIDTH * 4, self.heightForWidth(TILE_WIDTH * 4))

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._place()
        super().resizeEvent(event)

    def _place(self) -> None:
        columns = self._columns(self.width())
        for i, tile in enumerate(self.tiles):
            row, column = divmod(i, columns)
            tile.move(column * (TILE_WIDTH + GAP), row * (tile.height() + GAP))


class _Section(QWidget):
    """A closed list under a header button that shows its count."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.title = title
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.toggle = QToolButton(self)
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._refresh)
        self.flow = _Flow(self)
        column.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self.flow)

    def set_tiles(self, tiles: list[_GroupTile]) -> None:
        self.flow.set_tiles(tiles)
        self.setVisible(bool(tiles))
        self._refresh(self.toggle.isChecked())

    def _refresh(self, shown: bool) -> None:
        self.flow.setVisible(shown)
        self.toggle.setText(f"{'▾' if shown else '▸'}  {self.title}   {len(self.flow.tiles):,}")


class FaceGroupsPage(QScrollArea):
    """Face groups as round tiles, largest first, to name, hide or join to a person."""

    nameEntered = Signal(list, str)  # group ids (one, or the selection), the name typed
    suggestionAnswered = Signal(int, int, bool)  # group id, person id, yes
    hideRequested = Signal(list)  # group ids: Not a person / Hide
    unhideRequested = Signal(int)  # group id

    def __init__(self, crops: ThumbnailProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("face-groups-page")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.crops = crops
        crops.ready.connect(self._on_crop_ready)
        self.names_model = QStringListModel(self)
        self.actions_enabled = True
        self._anchor: _GroupTile | None = None

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("Unnamed groups", content)
        title.setObjectName("page-title")
        self.name_these = QPushButton("Name these…", content)
        self.name_these.setToolTip("Give the selected groups one name")
        self.name_these.clicked.connect(self._name_selection)
        self.name_these.hide()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.name_these)
        self.empty = QLabel("No face groups yet. Find faces in Help > Face recognition…", content)
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        self.main = _Flow(content)
        self.other = _Section("Other faces", content)
        self.hidden = _Section("Hidden groups", content)
        layout.addLayout(header)
        layout.addWidget(self.empty)
        layout.addWidget(self.main)
        layout.addWidget(self.other)
        layout.addWidget(self.hidden)
        layout.addStretch(1)
        self.setWidget(content)

    def set_groups(self, tiles: Sequence[GroupTile]) -> None:
        """``(group, suggestion)`` pairs, largest first. The selection is cleared."""
        built = [_GroupTile(self, group, suggestion) for group, suggestion in tiles]
        shown = [t for t in built if not t.group.hidden]
        self._anchor = None
        self.main.set_tiles([t for t in shown if t.group.faces >= 3])
        self.other.set_tiles([t for t in shown if t.group.faces < 3])
        self.hidden.set_tiles([t for t in built if t.group.hidden])
        self.empty.setVisible(not built)
        self._update_button()

    def set_people_names(self, names: Sequence[str]) -> None:
        self.names_model.setStringList(list(names))

    def set_actions_enabled(self, enabled: bool) -> None:
        """Off while the results of a run are applied."""
        self.actions_enabled = enabled
        for tile in self.tiles():
            tile.set_actions_enabled(enabled)
        self.name_these.setEnabled(enabled)

    def tiles(self) -> list[_GroupTile]:
        return self.main.tiles + self.other.flow.tiles + self.hidden.flow.tiles

    def selected_ids(self) -> list[int]:
        return [t.group.id for t in self.tiles() if t.selected]

    def tile_clicked(self, tile: _GroupTile, modifiers: Qt.KeyboardModifier) -> None:
        """Click selects the tile, Ctrl-click toggles it, Shift-click extends from the last."""
        tiles = self.tiles()
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self._anchor in tiles:
            low, high = sorted((tiles.index(self._anchor), tiles.index(tile)))
            for i, other in enumerate(tiles):
                other.set_selected(low <= i <= high)
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            tile.set_selected(not tile.selected)
            self._anchor = tile
        else:
            for other in tiles:
                other.set_selected(other is tile)
            self._anchor = tile
        self._update_button()

    def _update_button(self) -> None:
        self.name_these.setVisible(len(self.selected_ids()) >= 2)

    def _name_selection(self) -> None:
        ids = self.selected_ids()
        name, ok = QInputDialog.getText(
            self, "Name these groups", f"One name for these {len(ids)} groups:"
        )
        if ok and name.strip():
            self.nameEntered.emit(ids, name.strip())

    def _on_crop_ready(self, _index: int) -> None:
        for tile in self.tiles():
            tile.update()
