"""Tab order that follows the screen (docs/ui-revamp.md §7): sidebar, header, content, info
panel. Qt's own order follows widget creation, which pages that rebuild their tiles and cards
upset, so the window chains the widgets again before it moves the focus."""

from __future__ import annotations

from collections.abc import Iterator

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLayout, QWidget


def chain(*regions: QWidget) -> None:
    """Give the widgets in ``regions`` one Tab order: region by region, each in layout order."""
    widgets = [w for region in regions for w in _focusable(region)]
    for first, second in zip(widgets, widgets[1:], strict=False):
        QWidget.setTabOrder(first, second)


def _focusable(widget: QWidget) -> Iterator[QWidget]:
    """``widget`` and its descendants that take the focus by Tab, if they are showing."""
    if widget.isHidden() or widget.isWindow() and widget.parentWidget() is not None:
        return
    if widget.focusPolicy() & Qt.FocusPolicy.TabFocus and widget.focusProxy() is None:
        yield widget
    for child in _children(widget):
        yield from _focusable(child)


def _children(widget: QWidget) -> list[QWidget]:
    """The child widgets in layout order, then those placed by hand, in creation order."""
    laid_out = list(_laid_out(widget.layout())) if widget.layout() is not None else []
    rest = [c for c in widget.children() if isinstance(c, QWidget) and c not in laid_out]
    return laid_out + rest


def _laid_out(layout: QLayout) -> Iterator[QWidget]:
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is not None:
            yield item.widget()
        elif item.layout() is not None:
            yield from _laid_out(item.layout())
