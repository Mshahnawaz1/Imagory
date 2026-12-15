"""Qt accessibility interfaces for the gallery's painted tiles."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QAccessible, QAccessibleEvent, QAccessibleInterface
from PySide6.QtWidgets import QAccessibleWidget

if TYPE_CHECKING:
    from imagory.ui.photo_grid import PhotoGrid


class _AccessibleGrid(QAccessibleWidget):
    def __init__(self, grid: PhotoGrid) -> None:
        super().__init__(grid, QAccessible.Role.List)
        self._tiles: dict[int, _AccessibleTile] = {}
        grid.destroyed.connect(lambda: _release_tiles(self._tiles))

    def childCount(self) -> int:
        return self.object().count()

    def child(self, index: int) -> QAccessibleInterface | None:
        if not 0 <= index < self.childCount():
            return None
        if index not in self._tiles:
            self._tiles[index] = _AccessibleTile(self, index)
        return self._tiles[index]

    def indexOfChild(self, child: QAccessibleInterface) -> int:
        if isinstance(child, _AccessibleTile) and child.parent() is self and child.isValid():
            return child.index
        return -1

    def childAt(self, x: int, y: int) -> QAccessibleInterface | None:
        grid = self.object()
        viewport = grid.viewport()
        point = viewport.mapFromGlobal(QPoint(x, y))
        if not viewport.rect().contains(point):
            return None
        index = grid.index_at(point)
        return self.child(index) if index is not None else None

    def focusChild(self) -> QAccessibleInterface | None:
        grid = self.object()
        return self.child(grid.current_index()) if grid.hasFocus() else None

    def state(self) -> QAccessible.State:
        state = super().state()
        state.multiSelectable = True
        return state


class _AccessibleTile(QAccessibleInterface):
    def __init__(self, parent: _AccessibleGrid, index: int) -> None:
        super().__init__()
        self._parent = parent
        self.index = index

    def parent(self) -> QAccessibleInterface:
        return self._parent

    def object(self) -> None:
        return None  # The grid paints this tile without a corresponding QObject.

    def isValid(self) -> bool:
        return self._parent.isValid() and self.index < self._parent.childCount()

    def childCount(self) -> int:
        return 0

    def child(self, index: int) -> None:
        return None

    def childAt(self, x: int, y: int) -> None:
        return None

    def indexOfChild(self, child: QAccessibleInterface) -> int:
        return -1

    def role(self) -> QAccessible.Role:
        return QAccessible.Role.ListItem

    def rect(self) -> QRect:
        if not self.isValid():
            return QRect()
        grid = self._parent.object()
        viewport = grid.viewport()
        rect = grid.visual_rect(self.index).intersected(viewport.rect())
        return rect.translated(viewport.mapToGlobal(QPoint())) if not rect.isEmpty() else QRect()

    def state(self) -> QAccessible.State:
        state = QAccessible.State()
        if self.isValid():
            grid = self._parent.object()
            state.selectable = state.focusable = True
            state.selected = grid.is_selected(self.index)
            state.focused = grid.hasFocus() and grid.current_index() == self.index
            state.offscreen = self.rect().isEmpty()
            state.invisible = not grid.isVisible()
            state.disabled = not grid.isEnabled()
        else:
            state.invalid = True
        return state

    def text(self, kind: QAccessible.Text) -> str:
        if self.isValid() and kind == QAccessible.Text.Name:
            return self._parent.object().accessible_tile_name(self.index)
        return ""

    def setText(self, kind: QAccessible.Text, text: str) -> None:
        pass

    def window(self):
        return self._parent.window()


def _release_tiles(tiles: dict[int, _AccessibleTile]) -> None:
    # Qt removes the grid interface with its widget. Virtual children have no QObject
    # for Qt to watch, so explicitly release the accessibility IDs they may have acquired.
    for tile in tiles.values():
        QAccessible.deleteAccessibleInterface(QAccessible.uniqueId(tile))
    tiles.clear()


def _grid_factory(name: str, obj) -> _AccessibleGrid | None:
    if name == "PhotoGrid":
        from imagory.ui.photo_grid import PhotoGrid

        if isinstance(obj, PhotoGrid):
            return _AccessibleGrid(obj)
    return None


def notify_grid_accessibility(grid: PhotoGrid, event: QAccessible.Event) -> None:
    if not QAccessible.isActive():
        return
    interface = QAccessible.queryAccessibleInterface(grid)
    if event == QAccessible.Event.Focus and interface is not None:
        interface = interface.focusChild()
        if interface is None:
            return
        QAccessible.updateAccessibility(QAccessibleEvent(interface, event))
    else:
        QAccessible.updateAccessibility(QAccessibleEvent(grid, event))


QAccessible.installFactory(_grid_factory)
