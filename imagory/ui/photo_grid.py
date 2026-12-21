"""Custom virtualized photo grid: justified rows under day and month headers (PRD §8.6,
docs/ui-revamp.md §6.1).

``PhotoGrid`` paints only the headers and photos inside the viewport and asks for
thumbnails of visible items only. The sticky month header, the year scrubber, the hover
check circle and the selection and focus rings are painted too, with no widget per item.
It knows nothing about the database: items come from a ``GridDataSource`` and pixmaps from
a ``ThumbnailProvider``. The database-backed ones the app uses are in ``grid.py``.
"""

from __future__ import annotations

import contextlib
import time
from bisect import bisect_right
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Sequence
from typing import Protocol

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAccessible,
    QColor,
    QFont,
    QHelpEvent,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QToolTip, QWidget

from imagory.ui import theme
from imagory.ui.fonts import role_font
from imagory.ui.grid_accessibility import notify_grid_accessibility
from imagory.ui.grid_layout import DayKey, Header, ItemAnchor, JustifiedLayout, month_label
from imagory.ui.icons import icon

# Thumbnail sizes: name -> target row height in px (thumbnails on disk are 320 px).
THUMBNAIL_SIZES = {"small": 112, "medium": 160, "large": 240}
DEFAULT_THUMBNAILS = "medium"
ICON_SIZE = THUMBNAIL_SIZES[DEFAULT_THUMBNAILS]
GAP = 4  # between photos and rows (docs/ui-revamp.md §5)
MONTH_HEADER_HEIGHT = 48  # 16 above the 24 px line, 8 below
DAY_HEADER_HEIGHT = 40  # 12 above the 20 px line, 8 below
PADDING = 24  # content padding left of the photos
RIGHT_PADDING = 56  # right of the photos: room for the year scrubber
CORNER_RADIUS = 4
TOP_MARGIN = 16  # above the widget at the top of the photos
CHECK_SIZE, CHECK_INSET = 24, 6  # the ◯ in a photo's top-left corner
FADE_MS = 150  # a loaded thumbnail fades in over this long
GLIDE_MS = 180  # how long one mouse wheel scroll takes
SCRUBBER_WIDTH = 40
SCRUBBER_MARGIN = 12  # above and below the scrubber's track
CACHE_ITEMS = 1000  # about 140 KB each at 160 px rows


class GridDataSource(Protocol):
    """What the grid needs to know about its items.

    Items are addressed by a flat index in grid order, which must match the order of
    ``day_counts``: newest day first, items without a date last.
    """

    def day_counts(self) -> Sequence[tuple[DayKey, int]]:
        """Number of items per day, in grid order; ``None`` is "Unknown date"."""
        ...

    def aspects(self) -> Sequence[float | None]:
        """Width / height of the first items (all that are known so far; None for an
        unknown size). With fewer than all, the layout repeats their mix until the rest
        are known."""
        ...

    def item(self, index: int) -> object:
        """The item at ``index``, passed unchanged to the thumbnail provider."""
        ...

    def tooltip(self, index: int) -> str:
        """Tooltip text for the item at ``index`` (empty for none)."""
        ...


class ThumbnailProvider(QObject):
    """Supplies thumbnails without blocking. Subclass and override ``thumbnail``.

    ``thumbnail`` returns a ready pixmap, or None after queueing a load; when the load
    finishes the provider emits ``ready`` with the index it was asked for, and the grid
    repaints that cell if it is still visible.
    """

    ready = Signal(int)  # index

    def thumbnail(self, index: int, item: object) -> QPixmap | None:
        return None

    def is_video(self, item: object) -> bool:
        """Whether a tile has video playback in the preview."""
        return False

    def cancel_pending(self) -> None:
        """Drop queued loads; called when the visible area scrolls away."""

    def reset(self) -> None:
        """Forget cached and pending thumbnails, e.g. after the items changed."""

    def set_height(self, height: int) -> None:
        """The row height thumbnails are shown at, in logical pixels."""


class _LoadSignals(QObject):
    loaded = Signal(int, int, object, object)  # generation, index, key, result


class _LoadTask(QRunnable):
    def __init__(self, signals, generation, index, key, item, load) -> None:
        super().__init__()
        self.signals = signals
        self.generation = generation
        self.index = index
        self.key = key
        self.item = item
        self.load = load

    def run(self) -> None:
        try:
            image = self.load(self.item)
        except Exception:  # one bad thumbnail never breaks the grid
            image = QImage()
        with contextlib.suppress(RuntimeError):  # provider destroyed during shutdown
            self.signals.loaded.emit(self.generation, self.index, self.key, image)


class PooledThumbnailProvider(ThumbnailProvider):
    """Loads thumbnails on a QThreadPool into a size-limited cache, like ui/images.py.

    ``load(item)`` runs on a pool thread and returns a QImage (null on failure);
    ``key(item)`` identifies the thumbnail in the cache (e.g. the photo id).
    """

    def __init__(
        self,
        load: Callable[[object], object],
        key: Callable[[object], Hashable],
        *,
        device_pixel_ratio: float = 1.0,
        cache_items: int = CACHE_ITEMS,
        cache_bytes: int | None = None,
        threads: int = 2,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._load = load
        self._key = key
        self.device_pixel_ratio = device_pixel_ratio
        self.cache_items = cache_items
        self.cache_bytes = cache_bytes
        self._cached_bytes = 0
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(threads)  # more threads add GIL contention with the UI
        self._cache: OrderedDict[Hashable, QPixmap] = OrderedDict()
        self._failed: set[Hashable] = set()
        self._pending: set[Hashable] = set()
        self._generation = 0
        self._broken = QPixmap(ICON_SIZE, ICON_SIZE)
        self._broken.fill(QColor(120, 120, 120, 80))
        self._signals = _LoadSignals()
        self._signals.loaded.connect(self._on_loaded)

    def thumbnail(self, index: int, item: object) -> QPixmap | None:
        key = self._key(item)
        pix = self._cache.get(key)
        if pix is not None:
            self._cache.move_to_end(key)
            return pix
        if key in self._failed:
            return self._broken
        if key not in self._pending:
            self._queue_load(index, key, item, self._load)
        return None

    def _queue_load(self, index, key, item, load) -> None:
        self._pending.add(key)
        self._pool.start(_LoadTask(self._signals, self._generation, index, key, item, load))

    def cancel_pending(self) -> None:
        self._pool.clear()
        self._pending.clear()

    def cached(self, key: Hashable) -> QPixmap | None:
        """The cached pixmap for ``key``, without loading it or refreshing its age."""
        return self._cache.get(key)

    def cached_count(self) -> int:
        return len(self._cache)

    def reset(self) -> None:
        self._generation += 1
        self._pool.clear()
        self._cache.clear()
        self._cached_bytes = 0
        self._failed.clear()
        self._pending.clear()

    def wait(self) -> None:
        self._pool.waitForDone()

    def _on_loaded(self, generation: int, index: int, key: Hashable, image: QImage) -> None:
        if generation != self._generation:
            return
        self._pending.discard(key)
        if image.isNull():
            self._failed.add(key)
        else:
            pix = QPixmap.fromImage(image)
            pix.setDevicePixelRatio(self.device_pixel_ratio)
            previous = self._cache.pop(key, None)
            if previous is not None:
                self._cached_bytes -= _pixmap_bytes(previous)
            self._cache[key] = pix
            self._cached_bytes += _pixmap_bytes(pix)
            while len(self._cache) > self.cache_items or (
                self.cache_bytes is not None and self._cached_bytes > self.cache_bytes
            ):
                _, removed = self._cache.popitem(last=False)
                self._cached_bytes -= _pixmap_bytes(removed)
        self.ready.emit(index)


def _pixmap_bytes(pixmap: QPixmap) -> int:
    return pixmap.width() * pixmap.height() * pixmap.depth() // 8


def _colour(hex_colour: str, alpha: float = 1.0) -> QColor:
    colour = QColor(hex_colour)
    colour.setAlphaF(alpha)
    return colour


# A scroll position to restore: an item anchor, and how far above the photos the view was.
_Anchor = tuple[ItemAnchor, int]


def _short_month(key) -> str:
    """ "Mar 2019" for the scrubber's bubble."""
    return month_label(key) if key is None else f"{month_label(key)[:3]} {key[0]}"


_ARROWS = {
    Qt.Key.Key_Left: "left",
    Qt.Key.Key_Right: "right",
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
}
_CTRL = Qt.KeyboardModifier.ControlModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier
_ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_ALIGN_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class PhotoGrid(QAbstractScrollArea):
    """Justified photo rows under day and month headers, painting and loading only what
    is visible.

    A widget set with ``set_top_widget`` sits above the first month and scrolls with the
    photos; the layout's coordinates start below it.

    Selection works like a file manager (click, Ctrl-click, Shift-click, Ctrl+A). Clicking
    The ◯ on a photo or date header starts selection mode, as does selecting multiple
    photos. A plain click toggles photos in this mode until the selection is empty.
    """

    activated = Signal(int)  # index; double-click or Enter
    current_changed = Signal(int)  # index, or -1
    selection_changed = Signal()
    thumbnail_size_changed = Signal(str)  # a THUMBNAIL_SIZES name

    def __init__(
        self, parent: QWidget | None = None, *, square: bool = False, select_on_click: bool = False
    ) -> None:
        super().__init__(parent)
        self._square = square
        self._select_on_click = select_on_click
        self._thumbnail_size = DEFAULT_THUMBNAILS
        self._source: GridDataSource | None = None
        self._provider: ThumbnailProvider | None = None
        self._layout = self._new_layout([], [])
        self._reflow_anchor: _Anchor | None = None  # set while a reflow is due
        self._top_widget: QWidget | None = None
        self._top = 0  # the height it takes above the photos
        self._selected = bytearray()
        self._selection_mode = False
        self._current = -1
        self._anchor = -1  # where Shift-selection starts
        self._hover = -1  # the photo under the mouse
        self._pointer: QPoint | None = None
        self._scrubber_hover: float | None = None  # mouse y over the scrubber
        self._scrubbing = False
        self._wheel_zoom = 0  # Ctrl+wheel angle not yet turned into a size step
        self._fades: dict[int, float] = {}  # index -> when its thumbnail arrived
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(16)
        self._fade_timer.timeout.connect(self._advance_fades)
        self._glide = QVariantAnimation(self)  # a mouse wheel scroll under way
        self._glide.setDuration(GLIDE_MS)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._glide_to)
        self._glide_at = 0  # where the glide last put the scroll bar
        self._empty_text = ""
        # Always on, so the width never changes with the content and reflows.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QAbstractScrollArea.Shape.NoFrame)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().setSingleStep(self.row_height // 4)
        self.selection_changed.connect(self._announce_selection)

    # Data ------------------------------------------------------------------------

    def set_provider(self, provider: ThumbnailProvider | None) -> None:
        if self._provider is not None:
            self._provider.ready.disconnect(self._on_thumbnail_ready)
        self._provider = provider
        if provider is not None:
            provider.set_height(self.row_height)
            provider.ready.connect(self._on_thumbnail_ready)
        self.viewport().update()

    def set_data_source(self, source: GridDataSource | None) -> None:
        """Show a new set of items from the top, with nothing selected."""
        self._source = source
        self._build_layout()
        self._reset_selection()
        self._set_current(-1)
        if self._provider is not None:
            self._provider.reset()
        self.verticalScrollBar().setValue(0)
        self.viewport().update()
        notify_grid_accessibility(self, QAccessible.Event.ObjectReorder)
        self.selection_changed.emit()

    def reload(self) -> None:
        """Re-read the counts after the items changed (e.g. a scan added photos).

        Keeps the item at the top of the viewport there; selection is cleared because the
        indexes may have shifted.
        """
        anchor = self._anchor_here()
        self._build_layout()
        self._reset_selection()
        self._set_current(min(self._current, self.count() - 1))
        if self._provider is not None:
            self._provider.reset()
        self._scroll_to_anchor(anchor)
        self.viewport().update()
        notify_grid_accessibility(self, QAccessible.Event.ObjectReorder)
        self.selection_changed.emit()

    def items_inserted(self, positions: Sequence[int]) -> None:
        """Items were inserted at ``positions`` (ascending indexes after the insertion).

        Re-reads the counts and keeps the selection, the current item, and the item at
        the top of the viewport (unless scrolled to the very top, which stays there).
        With no positions, only the counts (or the sizes of items) changed: indexes stay
        where they were.
        """
        shifted = [q - j for j, q in enumerate(positions)]  # old index each goes before

        def remap(old: int) -> int:
            return old + bisect_right(shifted, old) if old >= 0 else old

        layout = self.grid_layout
        top_y = self._offset()
        top_item, offset = -1, 0
        if top_y > 0 and self.count():
            top_item = layout.visible(top_y, top_y + 1).first_item
            if top_item < self.count():
                offset = top_y - layout.item_rect(top_item).y
            else:
                top_item = -1
        old = self._selected
        selected = bytearray()
        prev = 0
        for s in shifted:
            selected += old[prev:s]
            selected.append(0)
            prev = s
        selected += old[prev:]
        current, anchor = remap(self._current), remap(self._anchor)
        self._build_layout(reuse_days=bool(positions))
        n = self.count()
        self._selected = selected[:n] + bytearray(max(0, n - len(selected)))
        if self._selection_mode and 1 not in self._selected:
            self._selection_mode = False
        self._anchor = anchor if anchor < n else -1
        self._set_current(current if current < n else -1)
        if top_item >= 0:
            top_item = min(remap(top_item), n - 1)
            if top_item >= 0:
                y = self._layout.item_rect(top_item).y + offset
                self.verticalScrollBar().setValue(y + self._top)
        self._fades.clear()
        self.viewport().update()
        notify_grid_accessibility(self, QAccessible.Event.ObjectReorder)
        if self._selected != old:
            self.selection_changed.emit()

    def count(self) -> int:
        return self._layout.count

    @property
    def thumbnail_size(self) -> str:
        """Current size: "small", "medium" (default) or "large"."""
        return self._thumbnail_size

    @property
    def row_height(self) -> int:
        """The height rows aim for, in px."""
        return THUMBNAIL_SIZES[self._thumbnail_size]

    def set_thumbnail_size(self, size: str) -> None:
        """Change the row height to a size in ``THUMBNAIL_SIZES``, keeping the photo at
        the top of the viewport (or the current one) in view."""
        if size not in THUMBNAIL_SIZES:
            raise ValueError(f"unknown thumbnail size {size!r}")
        if size == self._thumbnail_size:
            return
        anchor = self._anchor_here()
        self._thumbnail_size = size
        self._build_layout()
        self.verticalScrollBar().setSingleStep(self.row_height // 4)
        self._scroll_to_anchor(anchor)
        if self._current >= 0:
            self.scroll_to(self._current)
        if self._provider is not None:
            self._provider.set_height(self.row_height)
        self._fades.clear()
        self.viewport().update()
        self.thumbnail_size_changed.emit(size)

    def step_thumbnail_size(self, step: int) -> None:
        """Larger (1) or smaller (-1) thumbnails, as far as the sizes go; 0 for the default."""
        if step == 0:
            self.set_thumbnail_size(DEFAULT_THUMBNAILS)
            return
        sizes = list(THUMBNAIL_SIZES)
        index = sizes.index(self._thumbnail_size) + step
        self.set_thumbnail_size(sizes[max(0, min(index, len(sizes) - 1))])

    def set_empty_text(self, text: str) -> None:
        """Shown in the middle of the grid while it has no items."""
        self._empty_text = text
        self.viewport().update()

    def _layout_width(self) -> int:
        """The width the layout fills: the viewport less the padding (the layout keeps a
        ``GAP`` margin of its own on each side)."""
        right_padding = PADDING if self._square else RIGHT_PADDING
        return max(1, self.viewport().width() - PADDING - right_padding + 2 * GAP)

    def _new_layout(self, days, aspects) -> JustifiedLayout:
        sizes = dict(
            gap=GAP,
            month_header_height=0 if self._square else MONTH_HEADER_HEIGHT,
            day_header_height=0 if self._square else DAY_HEADER_HEIGHT,
            square=self._square,
        )
        width, height = self._layout_width(), THUMBNAIL_SIZES[self._thumbnail_size]
        total = sum(n for _, n in days)
        if len(aspects) < total:  # the rest are still loading
            return JustifiedLayout.estimated(days, aspects, width, height, **sizes)
        if len(aspects) > total:
            aspects = aspects[:total]
        return JustifiedLayout(days, aspects, width, height, **sizes)

    def _build_layout(self, *, reuse_days: bool = False) -> None:
        source = self._source
        days = list(source.day_counts()) if source is not None else []
        aspects = source.aspects() if source is not None else []
        if not (reuse_days and self._layout.insert_days(days, aspects)):
            self._layout = self._new_layout(days, aspects)
        self._reflow_anchor = None
        self._update_scrollbar()

    def _update_scrollbar(self) -> None:
        bar = self.verticalScrollBar()
        page = self.viewport().height()
        bar.setRange(0, max(0, self._layout.height + self._top - page))
        bar.setPageStep(page)

    @property
    def grid_layout(self) -> JustifiedLayout:
        """The layout, reflowed first if the width changed since it was last used."""
        if self._reflow_anchor is not None:
            anchor, self._reflow_anchor = self._reflow_anchor, None
            self._layout.reflow(self._layout_width())
            self._update_scrollbar()
            self._scroll_to_anchor(anchor)
        return self._layout

    # The widget at the top -------------------------------------------------------

    def set_top_widget(self, widget: QWidget) -> None:
        """Show ``widget`` above the photos, across their width, while it is not hidden."""
        widget.setParent(self.viewport())
        widget.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)  # not a click on photos
        self._top_widget = widget
        self.fit_top_widget()

    def fit_top_widget(self) -> None:
        """Make room for the top widget after it was shown, hidden or changed height. Once it
        has scrolled away, the photos in view stay where they are."""
        widget = self._top_widget
        if widget is None:
            return
        height = 0
        if not widget.isHidden():
            width = max(1, self.viewport().width() - PADDING - RIGHT_PADDING)
            wanted = (
                widget.heightForWidth(width)
                if widget.hasHeightForWidth()
                else widget.sizeHint().height()
            )
            widget.resize(width, wanted)
            height = TOP_MARGIN + wanted
        old, self._top = self._top, height
        if height != old:
            value = self.scroll_y()
            self._update_scrollbar()
            if value > old:
                self.verticalScrollBar().setValue(value + height - old)
            self.viewport().update()
        self._place_top_widget()

    def _place_top_widget(self) -> None:
        if self._top_widget is not None:
            self._top_widget.move(PADDING, TOP_MARGIN - self.scroll_y())

    # Geometry --------------------------------------------------------------------

    def scroll_y(self) -> int:
        return self.verticalScrollBar().value()

    def _offset(self) -> int:
        """The layout's y at the top of the viewport (negative while the top widget shows)."""
        return self.scroll_y() - self._top

    def _anchor_here(self) -> _Anchor:
        y = self._offset()
        return self.grid_layout.anchor(max(0, y)), min(0, y)

    def _scroll_to_anchor(self, anchor: _Anchor) -> None:
        item, above = anchor
        self.verticalScrollBar().setValue(self._layout.anchor_y(item) + self._top + above)

    def visible_range(self) -> tuple[int, int]:
        """``(first, end)`` indexes of the items showing in the viewport, which are those
        below the month header at its top (the sticky one, or the month's own)."""
        layout = self.grid_layout
        top = self._offset()
        vis = layout.visible(top + layout.month_header_height, top + self.viewport().height())
        return vis.first_item, vis.end_item

    def index_at(self, pos) -> int | None:
        """The item under a viewport point, or None for headers, gaps and the scrubber."""
        x, y = int(pos.x()), int(pos.y())
        if self._scrubber_rect().contains(x, y):
            return None
        sticky = self._sticky_header()
        if sticky is not None and self._header_rect(sticky).contains(x, y):
            return None
        return self.grid_layout.item_at(x - PADDING + GAP, y + self._offset())

    def visual_rect(self, index: int) -> QRect:
        r = self.grid_layout.item_rect(index)
        return QRect(r.x + PADDING - GAP, r.y - self._offset(), r.width, r.height)

    def scroll_to(self, index: int, at_top: bool = False) -> None:
        """Scroll the least amount that makes ``index`` fully visible below the sticky
        month header, or put its row at the top (with the day and month headers above it
        when it is the first row of its day)."""
        layout = self.grid_layout
        r = layout.item_rect(index)
        bar = self.verticalScrollBar()
        top, height = bar.value(), self.viewport().height()
        want_top = layout.item_top(index)
        if layout.month_top(layout.month_at_y(want_top)) != want_top:
            want_top -= layout.month_header_height  # room for the sticky month header
        want_top = want_top + self._top if want_top > 0 else 0  # the first row shows the top
        bottom = r.y + r.height + self._top
        if at_top or want_top < top:
            bar.setValue(want_top)
        elif bottom > top + height:
            bar.setValue(bottom - height + GAP)

    def resizeEvent(self, event: QResizeEvent) -> None:
        # Reflow once, when the layout is next used (painting, at the latest), however
        # many resizes arrive before then.
        if self._reflow_anchor is None and self._layout.width != self._layout_width():
            y = self._offset()
            self._reflow_anchor = self._layout.anchor(max(0, y)), min(0, y)
        if self._reflow_anchor is None:
            self._update_scrollbar()
        super().resizeEvent(event)
        self.fit_top_widget()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        if self._provider is not None:
            self._provider.cancel_pending()
        self._place_top_widget()
        self.viewport().update()

    # Year scrubber ---------------------------------------------------------------

    def _scrubber_shown(self) -> bool:
        """Only when the photos span at least two screens."""
        return not self._square and self._layout.height >= 2 * self.viewport().height() > 0

    def _scrubber_rect(self) -> QRect:
        if not self._scrubber_shown():
            return QRect()
        vp = self.viewport().rect()
        return QRect(vp.right() + 1 - SCRUBBER_WIDTH, 0, SCRUBBER_WIDTH, vp.height())

    def _track(self) -> tuple[float, float]:
        """Top and height of the scrubber's track, in viewport pixels."""
        height = self.viewport().height() - 2 * SCRUBBER_MARGIN
        return SCRUBBER_MARGIN, max(1, height)

    def _scroll_for(self, y: float) -> int:
        """The scroll position a point on the scrubber's track stands for."""
        top, height = self._track()
        fraction = min(1.0, max(0.0, (y - top) / height))
        return round(fraction * self.verticalScrollBar().maximum())

    def _track_y(self, scroll: int) -> float:
        top, height = self._track()
        return top + height * min(1.0, scroll / max(1, self.verticalScrollBar().maximum()))

    def _paint_scrubber(self, painter: QPainter, t: theme.Tokens) -> None:
        rect = self._scrubber_rect()
        if rect.isNull():
            return
        # Year marks only: the scroll bar beside them shows where the viewport is.
        layout = self._layout
        painter.setFont(role_font(11))
        painter.setPen(QColor(t.text_muted))
        last = -1e9
        for year, y in layout.year_marks():
            mark = self._track_y(y + self._top)
            if mark - last < 16:
                continue  # too close to the year above
            last = mark
            label = QRectF(rect.left(), mark - 8, rect.width() - 4, 16)
            painter.drawText(label, _ALIGN_RIGHT, str(year))
        if self._scrubber_hover is None:
            return
        scroll = self._scroll_for(self._scrubber_hover) - self._top
        text = _short_month(layout.month_keys[layout.month_at_y(scroll)]) if layout.count else ""
        font = role_font(12)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 16
        bubble = QRectF(rect.left() - width - 4, self._scrubber_hover - 12, width, 24)
        painter.setPen(QPen(QColor(t.border_subtle), 1))
        painter.setBrush(QColor(t.surface_raised))
        painter.drawRoundedRect(bubble, 6, 6)
        painter.setPen(QColor(t.text))
        painter.drawText(bubble, Qt.AlignmentFlag.AlignCenter, text)

    # Painting --------------------------------------------------------------------

    def _sticky_header(self) -> Header | None:
        layout = self.grid_layout
        height = layout.month_header_height
        top = self._offset()
        if height and layout.count:
            month = layout.month_at_y(top)
            if layout.month_top(month) < top:
                if month + 1 < len(layout.month_keys):
                    top = min(top, layout.month_top(month + 1) - height)
                return layout.month_header(month, top)
        return None

    def _header_rect(self, header: Header) -> QRect:
        return QRect(
            PADDING,
            header.rect.y - self._offset(),
            self.viewport().width() - PADDING - RIGHT_PADDING,
            header.rect.height,
        )

    def _header_check_rect(self, header: Header) -> QRect:
        row = self._header_rect(header)
        return QRect(
            row.left(), row.top() + (row.height() - CHECK_SIZE) // 2, CHECK_SIZE, CHECK_SIZE
        )

    def _header_at(self, point: QPoint | None) -> Header | None:
        if point is None or not PADDING <= point.x() < self.viewport().width() - RIGHT_PADDING:
            return None
        sticky = self._sticky_header()
        if sticky is not None and self._header_rect(sticky).contains(point):
            return sticky
        y = self._offset() + point.y()
        return next(self.grid_layout.visible_headers(y, y + 1), None)

    def paintEvent(self, event: QPaintEvent) -> None:
        layout = self.grid_layout  # reflowed first, which may scroll
        t = theme.tokens()
        painter = QPainter(self.viewport())
        clip = event.rect()
        painter.fillRect(clip, QColor(t.canvas))
        dy = self._offset()
        top, bottom = dy + clip.top(), dy + clip.bottom() + 1
        dx = PADDING - GAP
        if not layout.count and self._empty_text:
            painter.setPen(QColor(t.text_muted))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self._empty_text)
        hovered_header = self._header_at(self._pointer)
        selecting = 1 in self._selected
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for header in layout.visible_headers(top, bottom):
            self._paint_header(painter, t, header, selecting, header == hovered_header)
        # Photos under the month header at the top never show.
        month_height = layout.month_header_height
        cells = layout.visible_cells(max(top, dy + month_height), bottom)
        self._paint_cells(painter, t, cells, dx, dy)
        # The sticky month header: the month at the top, pushed up by the next one.
        if clip.top() < month_height and (sticky := self._sticky_header()) is not None:
            y = sticky.rect.y - dy
            painter.fillRect(QRectF(0, y, self.viewport().width(), month_height), QColor(t.canvas))
            self._paint_header(painter, t, sticky, selecting, sticky == hovered_header)
        self._paint_scrubber(painter, t)
        painter.end()

    def _paint_header(
        self, painter: QPainter, t: theme.Tokens, header: Header, selecting: bool, hovered: bool
    ) -> None:
        row = self._header_rect(header)
        if header.kind == "month":
            painter.setFont(role_font(18, QFont.Weight.DemiBold))
            painter.setPen(QColor(t.text))
        else:
            painter.setFont(role_font(13, QFont.Weight.Medium))
            painter.setPen(QColor(t.text_secondary))
        text = row.adjusted(CHECK_SIZE + GAP * 2, 0, 0, 0)
        label = painter.fontMetrics().elidedText(
            header.label, Qt.TextElideMode.ElideRight, text.width()
        )
        painter.drawText(text, _ALIGN_LEFT, label)
        if not (selecting or hovered):
            return
        check = QRectF(self._header_check_rect(header)).adjusted(2, 2, -2, -2)
        count = self._selected.count(1, header.first_item, header.end_item)
        if count:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.accent))
            painter.drawEllipse(check)
            center = check.center()
            if count == header.end_item - header.first_item:
                tick = icon("check", t.on_accent, 16).pixmap(16, 16)
                painter.drawPixmap(center - QPointF(8, 8), tick)
            else:
                painter.setPen(QPen(QColor(t.on_accent), 2))
                painter.drawLine(center - QPointF(4, 0), center + QPointF(4, 0))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(t.accent if hovered else t.text_secondary), 2))
            painter.drawEllipse(check)

    def _paint_cells(self, painter: QPainter, t: theme.Tokens, cells, dx: int, dy: int) -> None:
        source, provider, selected = self._source, self._provider, self._selected
        placeholder = QColor(t.surface_inset)
        accent, canvas = QColor(t.accent), QColor(t.canvas)
        ring = QColor(t.photo_overlay_text)
        ring_fill = _colour(t.photo_overlay, 0.35)
        tick = icon("check", t.on_accent, 16).pixmap(16, 16)
        now = time.monotonic() * 1000
        focused = self._current if self.hasFocus() else -1
        for index, r in cells:
            rect = QRectF(r.x + dx, r.y - dy, r.width, r.height)
            pix = None
            is_video = False
            if provider is not None and source is not None:
                item = source.item(index)
                pix = provider.thumbnail(index, item)
                is_video = provider.is_video(item)
            path = QPainterPath()
            path.addRoundedRect(rect, CORNER_RADIUS, CORNER_RADIUS)
            opacity = 1.0
            if index in self._fades:
                opacity = min(1.0, (now - self._fades[index]) / FADE_MS)
            if pix is None or opacity < 1:
                painter.fillPath(path, placeholder)
            if pix is not None:
                painter.save()
                painter.setClipPath(path)
                painter.setOpacity(opacity)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawPixmap(rect, pix, _cover(pix, rect))
                painter.restore()
            if is_video:
                _paint_play_badge(painter, rect, t, placeholder=pix is None)
            is_selected = selected[index]
            if is_selected:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(accent, 2))
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), CORNER_RADIUS, CORNER_RADIUS)
                painter.setPen(QPen(canvas, 1))
                painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 2, 2)
            if is_selected or index == self._hover or self._selection_mode:
                check = _check_rect(rect)
                if is_selected:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(accent)
                    painter.drawEllipse(check)
                    painter.drawPixmap(
                        QPointF(check.center().x() - 8, check.center().y() - 8), tick
                    )
                else:
                    painter.setPen(QPen(ring, 2))
                    painter.setBrush(ring_fill)
                    painter.drawEllipse(check.adjusted(1, 1, -1, -1))
            if index == focused:
                painter.setPen(QPen(QColor(t.focus), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 6, 6)

    def _on_thumbnail_ready(self, index: int) -> None:
        first, end = self.visible_range()
        if first <= index < end:
            self._fades[index] = time.monotonic() * 1000
            if not self._fade_timer.isActive():
                self._fade_timer.start()
            self._update_item(index)

    def _advance_fades(self) -> None:
        now = time.monotonic() * 1000
        for index, started in list(self._fades.items()):
            if now - started >= FADE_MS:
                del self._fades[index]
            self._update_item(index)
        if not self._fades:
            self._fade_timer.stop()

    def _update_item(self, index: int) -> None:
        """Repaint one photo, with room for its focus ring."""
        if 0 <= index < self.count():
            self.viewport().update(self.visual_rect(index).adjusted(-4, -4, 4, 4))

    # Selection -------------------------------------------------------------------

    def current_index(self) -> int:
        return self._current

    def set_current_index(self, index: int) -> None:
        """Focus ``index`` and scroll it into view. The selection is kept."""
        if not 0 <= index < self.count():
            return
        if index != self._current:
            self._anchor = index
            self._set_current(index)
        self.scroll_to(index)

    def is_selected(self, index: int) -> bool:
        return 0 <= index < len(self._selected) and bool(self._selected[index])

    def accessible_tile_name(self, index: int) -> str:
        source = self._source
        if source is not None:
            name = getattr(source, "accessible_name", source.tooltip)(index)
            if name:
                return name
        return f"Item {index + 1:,}"

    def _announce_selection(self) -> None:
        notify_grid_accessibility(self, QAccessible.Event.SelectionWithin)

    def selected_count(self) -> int:
        return self._selected.count(1)

    def selected_indexes(self) -> list[int]:
        return [i for i, v in enumerate(self._selected) if v]

    @property
    def selection_mode(self) -> bool:
        """Whether a plain click toggles a photo (started from its ◯)."""
        return self._selection_mode

    def select_all(self) -> None:
        n = self.count()
        if n:
            self._selected = bytearray(b"\x01") * n
            self._selection_mode = True
            self.viewport().update()
            self.selection_changed.emit()

    def select_indexes(self, indexes: Iterable[int]) -> None:
        """Replace the selection with the supplied rows."""
        self._reset_selection()
        for index in indexes:
            self._selected[index] = 1
        self._selection_mode = self.selected_count() >= 2
        self.viewport().update()
        self.selection_changed.emit()

    def _toggle_header(self, header: Header) -> None:
        first, end = header.first_item, header.end_item
        full = self._selected.count(1, first, end) == end - first
        self._selected[first:end] = (b"\x00" if full else b"\x01") * (end - first)
        self._selection_mode = 1 in self._selected
        self._anchor = first if self._selection_mode else -1
        self.viewport().update()
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        self._reset_selection()
        self.viewport().update()
        self.selection_changed.emit()

    def _reset_selection(self) -> None:
        self._selected = bytearray(self.count())
        self._selection_mode = False
        self._anchor = -1

    def _set_current(self, index: int) -> None:
        if index != self._current:
            old, self._current = self._current, index
            self._update_item(old)
            self._update_item(index)
            self.current_changed.emit(index)
            if self.hasFocus():
                notify_grid_accessibility(self, QAccessible.Event.Focus)

    def _select_range(self, a: int, b: int, keep: bool) -> None:
        lo, hi = min(a, b), max(a, b)
        if not keep:
            self._selected = bytearray(self.count())
        self._selected[lo : hi + 1] = b"\x01" * (hi - lo + 1)

    def click(self, index: int | None, modifiers: Qt.KeyboardModifier) -> None:
        """Apply tile selection. A plain click toggles a photo while in selection mode."""
        if index is None:
            if not modifiers & (_CTRL | _SHIFT):
                self.clear_selection()
            return
        if modifiers & _SHIFT and self._anchor >= 0:
            self._select_range(self._anchor, index, keep=bool(modifiers & _CTRL))
        elif modifiers & _CTRL or self._selection_mode:
            self._selected[index] ^= 1
            self._anchor = index
        else:
            self._reset_selection()
            if self._select_on_click:
                self._selected[index] = 1
            self._anchor = index
        count = self.selected_count()
        self._selection_mode = count >= 2 or (count == 1 and self._selection_mode)
        self._set_current(index)
        self.viewport().update()
        self.selection_changed.emit()

    def toggle(self, index: int) -> None:
        """The ◯ of a photo: select or unselect it and start selection mode."""
        self._selection_mode = True
        self.click(index, _CTRL)

    def ensure_selected(self, index: int) -> None:
        """Select ``index`` for an action on it (right-click). A selected photo keeps the
        selection; otherwise it replaces it, or joins it in selection mode."""
        if self.is_selected(index):
            return
        if not self._selection_mode:
            self._reset_selection()
        self.click(index, _CTRL)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if event.button() == Qt.MouseButton.LeftButton:
            if self._scrubber_rect().contains(pos.toPoint()):
                self._scrubbing = True
                self.verticalScrollBar().setValue(self._scroll_for(pos.y()))
                return
            header = self._header_at(pos.toPoint())
            if header is not None and self._header_check_rect(header).contains(pos.toPoint()):
                self._toggle_header(header)
                return
            index = self.index_at(pos)
            on_check = index is not None and _check_rect(self.visual_rect(index)).contains(pos)
            if on_check and not event.modifiers() & (_CTRL | _SHIFT):
                self.toggle(index)
            else:
                self.click(index, event.modifiers())
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        old_header = self._header_at(self._pointer)
        self._pointer = pos.toPoint()
        header = self._header_at(self._pointer)
        if header != old_header:
            for changed in (old_header, header):
                if changed is not None:
                    self.viewport().update(self._header_rect(changed))
        if self._scrubbing:
            self.verticalScrollBar().setValue(self._scroll_for(pos.y()))
        scrubber = self._scrubber_rect()
        over = self._scrubbing or scrubber.contains(pos.toPoint())
        hover_y = pos.y() if over else None
        if hover_y != self._scrubber_hover:
            self._scrubber_hover = hover_y
            self.viewport().update(scrubber.adjusted(-160, 0, 0, 0))
        self._set_hover(-1 if over else self.index_at(pos))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._scrubbing = False
        super().mouseReleaseEvent(event)

    def _set_hover(self, index: int | None) -> None:
        index = -1 if index is None else index
        if index != self._hover:
            old, self._hover = self._hover, index
            self._update_item(old)
            self._update_item(index)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        index = self.index_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and index is not None:
            self.activated.emit(index)
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not event.modifiers() & _CTRL:
            # A touchpad sends pixels and is smooth already; a wheel jumps in notches.
            if event.pixelDelta().isNull() and event.angleDelta().y():
                self._scroll_wheel(event.angleDelta().y())
                event.accept()
            else:
                super().wheelEvent(event)
            return
        self._wheel_zoom += event.angleDelta().y()
        while abs(self._wheel_zoom) >= 120:  # one notch of a mouse wheel
            step = 1 if self._wheel_zoom > 0 else -1
            self._wheel_zoom -= 120 * step
            self.step_thumbnail_size(step)
        event.accept()

    def _scroll_wheel(self, delta: int) -> None:
        """Glide as far as Qt would jump for ``delta``, adding to a glide under way."""
        bar = self.verticalScrollBar()
        gliding = self._glide.state() == QVariantAnimation.State.Running
        start = self._glide.endValue() if gliding else bar.value()
        step = delta / 120 * QApplication.wheelScrollLines() * bar.singleStep()
        end = min(bar.maximum(), max(bar.minimum(), round(start - step)))
        self._glide.stop()
        self._glide_at = bar.value()
        self._glide.setStartValue(bar.value())
        self._glide.setEndValue(end)
        self._glide.start()

    def _glide_to(self, value: int) -> None:
        bar = self.verticalScrollBar()
        if bar.value() != self._glide_at:  # something else scrolled: it wins
            self._glide.stop()
            return
        bar.setValue(value)
        self._glide_at = bar.value()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key, mods = event.key(), event.modifiers()
        if event.matches(QKeySequence.StandardKey.SelectAll):
            shortcut = QKeySequence(QKeySequence.StandardKey.SelectAll)
            if not any(action.shortcut() == shortcut for action in self.actions()):
                self.select_all()
            return
        if mods & _CTRL and key in (Qt.Key.Key_Equal, Qt.Key.Key_Plus):
            self.step_thumbnail_size(1)
            return
        if mods & _CTRL and key in (Qt.Key.Key_Minus, Qt.Key.Key_0):
            self.step_thumbnail_size(-1 if key == Qt.Key.Key_Minus else 0)
            return
        if key == Qt.Key.Key_Escape and (self._selection_mode or self.selected_count()):
            self.clear_selection()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._current >= 0:
            self.activated.emit(self._current)
            return
        if self.count() and key in (*_ARROWS, Qt.Key.Key_Home, Qt.Key.Key_End):
            if self._current < 0 or key == Qt.Key.Key_Home:
                target = 0
            elif key == Qt.Key.Key_End:
                target = self.count() - 1
            else:
                target = self.grid_layout.step(self._current, _ARROWS[key])
            if not mods & _SHIFT and (mods & _CTRL or self._selection_mode):
                self._set_current(target)
            else:
                if self._anchor < 0:
                    self._anchor = max(self._current, 0)
                self.click(target, mods & _SHIFT)
            self.scroll_to(target)
            return
        if key == Qt.Key.Key_Space and mods & _CTRL and self._current >= 0:
            self.click(self._current, _CTRL)
            return
        super().keyPressEvent(event)

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self.fit_top_widget()
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            index = self.index_at(event.pos())
            text = self._source.tooltip(index) if index is not None and self._source else ""
            header = self._header_at(event.pos())
            if header is not None and self._header_check_rect(header).contains(event.pos()):
                full = self._selected.count(1, header.first_item, header.end_item) == (
                    header.end_item - header.first_item
                )
                action = "Deselect" if full else "Select"
                text = f"{action} all for {header.label}"
            if text:
                QToolTip.showText(event.globalPos(), text, self.viewport())
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        if event.type() == QEvent.Type.Leave:
            self._set_hover(-1)
            header = self._header_at(self._pointer)
            self._pointer = None
            if header is not None:
                self.viewport().update(self._header_rect(header))
            if self._scrubber_hover is not None and not self._scrubbing:
                self._scrubber_hover = None
                self.viewport().update()
        return super().viewportEvent(event)

    def focusInEvent(self, event) -> None:
        tabbed = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        if event.reason() in tabbed and self._current < 0 and self.count():
            self._set_current(self.visible_range()[0])  # so the focus ring has a photo
        self._update_item(self._current)
        super().focusInEvent(event)
        notify_grid_accessibility(self, QAccessible.Event.Focus)

    def focusOutEvent(self, event) -> None:
        self._update_item(self._current)
        super().focusOutEvent(event)


def _check_rect(cell: QRectF | QRect) -> QRectF:
    """Where a photo's ◯ goes: its top-left corner."""
    return QRectF(cell.x() + CHECK_INSET, cell.y() + CHECK_INSET, CHECK_SIZE, CHECK_SIZE)


def _paint_play_badge(
    painter: QPainter, tile: QRectF, t: theme.Tokens, *, placeholder: bool
) -> None:
    badge = QRectF(tile.left() + 8, tile.bottom() - 32, 30, 24)
    if placeholder:
        badge.moveCenter(tile.center())
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_colour(t.photo_overlay, 0.88))
    painter.drawRoundedRect(badge, 6, 6)
    x, y = badge.center().x(), badge.center().y()
    triangle = QPainterPath(QPointF(x - 3, y - 5))
    triangle.lineTo(x + 5, y)
    triangle.lineTo(x - 3, y + 5)
    triangle.closeSubpath()
    painter.fillPath(triangle, QColor(t.photo_overlay_text))
    painter.restore()


def _cover(pix: QPixmap, target: QRectF) -> QRectF:
    """The part of ``pix`` that fills ``target`` at the same aspect ratio, centred."""
    w, h = pix.width(), pix.height()
    if not w or not h or not target.height():
        return QRectF(pix.rect())
    want = target.width() / target.height()
    if w / h > want:
        crop = h * want
        return QRectF((w - crop) / 2, 0, crop, h)
    crop = w / want
    return QRectF(0, (h - crop) / 2, w, crop)
