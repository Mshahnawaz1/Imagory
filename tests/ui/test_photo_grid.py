"""Offscreen tests for the virtualized PhotoGrid widget."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPixmap, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from imagory.ui.grid_layout import month_label  # noqa: E402
from imagory.ui.photo_grid import (  # noqa: E402
    CHECK_INSET,
    CHECK_SIZE,
    DAY_HEADER_HEIGHT,
    MONTH_HEADER_HEIGHT,
    PADDING,
    THUMBNAIL_SIZES,
    TOP_MARGIN,
    PhotoGrid,
    PooledThumbnailProvider,
    ThumbnailProvider,
)

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
ASPECTS = (4 / 3, 3 / 4, 16 / 9, 1.0, None)


class ListSource:
    """``counts`` per day in grid order; ``known`` aspects (all by default)."""

    def __init__(self, counts, known=None):
        self.counts = counts
        self.total = sum(c for _, c in counts)
        self.known = self.total if known is None else known

    def day_counts(self):
        return self.counts

    def aspects(self):
        return [ASPECTS[i % len(ASPECTS)] for i in range(self.known)]

    def item(self, index):
        return f"item-{index}"

    def tooltip(self, index):
        return f"tip {index}"


class RecordingProvider(ThumbnailProvider):
    def __init__(self):
        super().__init__()
        self.requested: set[int] = set()
        self.pix = QPixmap(160, 120)
        self.pix.fill(QColor("teal"))
        self.cancels = 0
        self.heights = []

    def thumbnail(self, index, item):
        assert item == f"item-{index}"
        self.requested.add(index)
        return self.pix

    def cancel_pending(self):
        self.cancels += 1

    def set_height(self, height):
        self.heights.append(height)


@pytest.fixture
def grid(qtbot):
    widget = PhotoGrid()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def days(n_days, per_day, year=2020):
    """``n_days`` consecutive days, newest first, ending on 1 Jan of ``year``."""
    from datetime import date, timedelta

    first = date(year, 1, 1)
    out = []
    for i in range(n_days - 1, -1, -1):
        d = first + timedelta(days=i)
        out.append(((d.year, d.month, d.day), per_day))
    return out


def big_source(known=None):
    return ListSource([*days(2_400, 40, 2000), (None, 1000)], known)  # 97,000 photos


def paint(grid):
    grid.viewport().repaint()


def click(qtbot, grid, index, modifiers=NONE, double=False):
    grid.scroll_to(index)
    center = grid.visual_rect(index).center()
    action = qtbot.mouseDClick if double else qtbot.mouseClick
    action(grid.viewport(), Qt.MouseButton.LeftButton, modifiers, center)


def month_labels(grid):
    return [month_label(k) for k in grid.grid_layout.month_keys]


def test_only_visible_items_are_requested(grid):
    provider = RecordingProvider()
    grid.set_provider(provider)
    grid.set_data_source(big_source())
    assert grid.count() == 97_000
    paint(grid)
    first, end = grid.visible_range()
    assert first == 0 and 0 < end < 60
    assert provider.requested == set(range(first, end))

    provider.requested.clear()
    bar = grid.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    assert provider.cancels >= 1
    paint(grid)
    first, end = grid.visible_range()
    assert first > 40_000
    assert provider.requested == set(range(first, end))

    provider.requested.clear()
    bar.setValue(bar.maximum())
    paint(grid)
    assert max(provider.requested) == grid.count() - 1
    assert len(provider.requested) < 60


def test_headers_and_empty(grid):
    grid.set_data_source(None)
    paint(grid)
    assert grid.count() == 0 and grid.visible_range() == (0, 0)
    grid.set_data_source(ListSource([((2026, 10, 3), 2), ((2026, 10, 1), 1), (None, 2)]))
    assert month_labels(grid) == ["October 2026", "Unknown date"]
    paint(grid)
    assert grid.index_at(QPoint(40, 10)) is None  # on the month header
    assert grid.index_at(QPoint(40, MONTH_HEADER_HEIGHT + 10)) is None  # the day header
    first = grid.visual_rect(0)
    assert first.top() == grid.grid_layout.month_header_height + grid.grid_layout.day_header_height
    assert grid.index_at(first.center()) == 0


def test_rows_keep_aspect_ratios(grid):
    grid.set_data_source(ListSource([((2020, 1, 1), 3)]))  # 4:3, 3:4, 16:9: one row
    rects = [grid.visual_rect(i) for i in range(3)]
    assert len({r.top() for r in rects}) == 1 and rects[0].height() == 160
    assert rects[1].width() < rects[1].height() < rects[0].width()  # 3:4 next to 4:3


def test_click_ctrl_shift_and_select_all(qtbot, grid):
    seen = []
    grid.selection_changed.connect(lambda: seen.append(grid.selected_indexes()))
    grid.set_data_source(ListSource([((2020, 2, 1), 10), ((2020, 1, 1), 10)]))
    click(qtbot, grid, 3)  # a plain click only focuses
    assert grid.selected_indexes() == [] and grid.current_index() == 3
    click(qtbot, grid, 3, CTRL)
    click(qtbot, grid, 5, CTRL)
    assert grid.selected_indexes() == [3, 5] and grid.selection_mode
    click(qtbot, grid, 3)
    assert grid.selected_indexes() == [5] and grid.selection_mode
    click(qtbot, grid, 12, SHIFT)  # from the last clicked item, across a header
    assert grid.selected_indexes() == list(range(3, 13))
    click(qtbot, grid, 8, SHIFT)  # Shift again replaces the range from the same anchor
    assert grid.selected_indexes() == list(range(3, 9))
    click(qtbot, grid, 15, CTRL | SHIFT)  # Ctrl+Shift adds the range
    assert grid.selected_indexes() == list(range(3, 16))
    click(qtbot, grid, 1)
    assert grid.selected_indexes() == [1, *range(3, 16)] and grid.current_index() == 1
    qtbot.keyClick(grid, Qt.Key.Key_A, CTRL)
    assert grid.selected_count() == 20
    # Clicking the empty header area clears the selection.
    grid.verticalScrollBar().setValue(0)
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(40, 10))
    assert grid.selected_count() == 0
    assert seen[-1] == []


def test_date_checks_toggle_only_their_group(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 2, 2), 3), ((2020, 2, 1), 2), ((2020, 1, 1), 3)]))
    viewport = grid.viewport()
    month = QPoint(PADDING + CHECK_SIZE // 2, MONTH_HEADER_HEIGHT // 2)
    day = QPoint(month.x(), MONTH_HEADER_HEIGHT + DAY_HEADER_HEIGHT // 2)

    qtbot.mouseMove(viewport, day)
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=day)
    assert grid.selected_indexes() == [0, 1, 2]
    click(qtbot, grid, 6)  # an outside photo remains selected when the month changes
    grid.verticalScrollBar().setValue(0)
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=month)
    assert grid.selected_indexes() == [0, 1, 2, 3, 4, 6]
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=day)
    assert grid.selected_indexes() == [3, 4, 6]
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=month)
    qtbot.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=month)
    assert grid.selected_indexes() == [6]


def test_sticky_month_check_selects_photos_above_and_below_the_viewport(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 2, 1), 48), ((2020, 1, 31), 20)]))
    grid.verticalScrollBar().setValue(MONTH_HEADER_HEIGHT + DAY_HEADER_HEIGHT + 10)
    point = QPoint(PADDING + CHECK_SIZE // 2, MONTH_HEADER_HEIGHT // 2)
    qtbot.mouseMove(grid.viewport(), point)
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert grid.selected_indexes() == list(range(48))
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert grid.selected_indexes() == [] and not grid.selection_mode


def test_check_circle_starts_selection_mode(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 1, 1), 10)]))
    paint(grid)
    corner = grid.visual_rect(2).topLeft() + QPoint(CHECK_INSET + 12, CHECK_INSET + 12)
    qtbot.mouseMove(grid.viewport(), corner)
    paint(grid)  # the ◯ shows on the hovered photo
    qtbot.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=corner)
    assert grid.selection_mode and grid.selected_indexes() == [2]
    click(qtbot, grid, 5)  # a plain click toggles now
    assert grid.selected_indexes() == [2, 5]
    click(qtbot, grid, 2)
    assert grid.selected_indexes() == [5] and grid.selection_mode
    paint(grid)
    qtbot.keyClick(grid, Qt.Key.Key_Escape)
    assert grid.selected_count() == 0 and not grid.selection_mode
    click(qtbot, grid, 4)  # outside selection mode: focus only
    assert grid.selected_indexes() == [] and grid.current_index() == 4
    grid.ensure_selected(6)  # a right-click selects
    grid.ensure_selected(6)
    assert grid.selected_indexes() == [6] and not grid.selection_mode
    # Unselecting the last photo ends selection mode.
    qtbot.mouseClick(
        grid.viewport(),
        Qt.MouseButton.LeftButton,
        pos=grid.visual_rect(6).topLeft() + QPoint(CHECK_INSET + 12, CHECK_INSET + 12),
    )
    assert grid.selected_count() == 0 and not grid.selection_mode


def test_select_all_on_100k_is_fast(grid):
    grid.set_data_source(big_source())
    grid.select_all()
    assert grid.selected_count() == 97_000
    grid.click(10, NONE)
    grid.click(96_000, SHIFT)
    assert grid.selected_count() == 95_991


def test_activation_by_double_click_and_enter(qtbot, grid):
    activated = []
    grid.activated.connect(activated.append)
    grid.set_data_source(ListSource([((2020, 2, 1), 10), ((2020, 1, 1), 10)]))
    click(qtbot, grid, 4, double=True)
    assert activated == [4]
    click(qtbot, grid, 7)
    qtbot.keyClick(grid, Qt.Key.Key_Return)
    assert activated == [4, 7]


def test_arrow_keys_move_and_extend(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 2, 1), 30), ((2020, 1, 1), 10)]))
    qtbot.keyClick(grid, Qt.Key.Key_Right)
    assert grid.current_index() == 0 and grid.selected_indexes() == []
    qtbot.keyClick(grid, Qt.Key.Key_Right)
    assert grid.current_index() == 1
    below = grid.grid_layout.step(1, "down")
    assert below > 1
    qtbot.keyClick(grid, Qt.Key.Key_Down, SHIFT)
    assert grid.selected_indexes() == list(range(1, below + 1))
    qtbot.keyClick(grid, Qt.Key.Key_End)
    assert grid.current_index() == 39 and grid.selected_indexes() == list(range(1, below + 1))
    # The last item is scrolled into view.
    assert grid.visual_rect(39).bottom() <= grid.viewport().height()


def test_scroll_to_keeps_the_photo_clear_of_the_sticky_header(grid):
    grid.set_data_source(big_source())
    layout = grid.grid_layout
    for index in (5_000, 50_123):
        grid.scroll_to(index, at_top=True)
        assert grid.visual_rect(index).top() >= MONTH_HEADER_HEIGHT
        assert grid.visual_rect(index).bottom() <= grid.viewport().height()
    paint(grid)  # the sticky month header and the scrubber draw without error
    assert layout.month_top(layout.month_at_y(grid.scroll_y())) < grid.scroll_y()


def test_resize_reflows_once_and_keeps_scroll_anchor(grid):
    grid.set_data_source(big_source())
    target = 50_000
    grid.scroll_to(target, at_top=True)
    first_before = grid.visible_range()[0]
    assert first_before <= target
    rows_before = grid.grid_layout.rows
    reflows = []
    original = grid.grid_layout.reflow
    grid.grid_layout.reflow = lambda width: (reflows.append(width), original(width))
    for width in (900, 1100, 1300):
        grid.resize(width, 600)
    assert reflows == []  # not until the layout is next used
    first_after, end_after = grid.visible_range()
    assert len(reflows) == 1
    assert first_after <= target < end_after
    assert grid.grid_layout.rows < rows_before  # wider rows hold more photos
    paint(grid)
    assert len(reflows) == 1


def test_reload_keeps_top_item_and_clears_selection(grid):
    source = ListSource([((2020, 2, 1), 100), ((2020, 1, 1), 100)])
    grid.set_data_source(source)
    grid.select_all()
    grid.scroll_to(150, at_top=True)
    top = grid.visible_range()[0]
    grid.reload()
    assert grid.count() == 200 and grid.selected_count() == 0
    assert grid.visible_range()[0] == top


def test_estimated_layout_until_all_aspects_are_known(grid):
    source = big_source(known=500)
    grid.set_data_source(source)
    estimated = grid.grid_layout.height
    assert grid.count() == 97_000
    grid.scroll_to(60_000, at_top=True)
    source.known = source.total
    grid.items_inserted([])  # the rest arrived
    assert abs(grid.grid_layout.height - estimated) < 0.05 * estimated
    first, end = grid.visible_range()
    assert first <= 60_000 < end  # held on the same photo


def test_pooled_provider_loads_off_thread_and_fades_in(qtbot, grid):
    loaded = []

    def load(item):
        image = QImage(40, 30, QImage.Format.Format_RGB32)
        image.fill(QColor("orange"))
        loaded.append(item)
        if item == "item-2":
            raise OSError("corrupt")
        return image

    provider = PooledThumbnailProvider(load, key=lambda item: item)
    grid.set_provider(provider)
    grid.set_data_source(ListSource([((2020, 1, 1), 5)]))
    paint(grid)
    qtbot.waitUntil(lambda: len(provider._cache) == 4 and "item-2" in provider._failed)
    provider.wait()
    assert sorted(loaded) == [f"item-{i}" for i in range(5)]
    assert provider.thumbnail(0, "item-0") is not None
    assert provider.thumbnail(2, "item-2") is provider._broken
    assert grid._fades  # the new thumbnails fade in
    paint(grid)
    qtbot.waitUntil(lambda: not grid._fades, timeout=2_000)
    paint(grid)
    assert len(loaded) == 5  # cached: nothing loads twice


def test_thumbnail_sizes_keep_current_in_view(qtbot, grid):
    provider = RecordingProvider()
    grid.set_provider(provider)
    grid.set_data_source(big_source())
    seen = []
    grid.thumbnail_size_changed.connect(seen.append)
    assert grid.thumbnail_size == "medium"
    medium = grid.grid_layout.row_height
    grid.set_current_index(50_000)
    for size in ("large", "small", "medium"):
        grid.set_thumbnail_size(size)
        assert grid.thumbnail_size == size
        rect = grid.visual_rect(50_000)
        assert rect.top() >= 0 and rect.bottom() <= grid.viewport().height()
        paint(grid)
    assert seen == ["large", "small", "medium"]
    assert provider.heights[-1] == medium == THUMBNAIL_SIZES["medium"]
    grid.set_thumbnail_size("large")
    assert grid.grid_layout.row_height > medium
    with pytest.raises(ValueError):
        grid.set_thumbnail_size("huge")


def spin_wheel(grid, delta):
    here = QPointF(10, 10)
    event = QWheelEvent(
        here,
        here,
        QPoint(),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    grid.wheelEvent(event)


def test_the_wheel_glides_and_notches_add_up(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 1, 1), 500)]))
    bar = grid.verticalScrollBar()
    notch = QApplication.wheelScrollLines() * bar.singleStep()

    spin_wheel(grid, -120)
    spin_wheel(grid, -120)

    assert bar.value() < 2 * notch  # not there at once
    qtbot.waitUntil(lambda: bar.value() == 2 * notch)


def test_scrolling_another_way_ends_a_glide(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 1, 1), 500)]))
    bar = grid.verticalScrollBar()
    spin_wheel(grid, -1200)

    bar.setValue(7)

    qtbot.wait(300)
    assert bar.value() == 7


def test_ctrl_keys_and_ctrl_wheel_change_the_size(qtbot, grid):
    grid.set_data_source(ListSource([((2020, 1, 1), 50)]))
    qtbot.keyClick(grid, Qt.Key.Key_Equal, CTRL)
    assert grid.thumbnail_size == "large"
    qtbot.keyClick(grid, Qt.Key.Key_Plus, CTRL)
    assert grid.thumbnail_size == "large"  # as large as it goes
    qtbot.keyClick(grid, Qt.Key.Key_Minus, CTRL)
    qtbot.keyClick(grid, Qt.Key.Key_Minus, CTRL)
    assert grid.thumbnail_size == "small"
    qtbot.keyClick(grid, Qt.Key.Key_0, CTRL)
    assert grid.thumbnail_size == "medium"

    def wheel(delta, modifiers):
        pos = QPointF(100, 100)
        event = QWheelEvent(
            pos,
            grid.viewport().mapToGlobal(pos),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            modifiers,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(grid.viewport(), event)

    wheel(60, CTRL)
    assert grid.thumbnail_size == "medium"  # half a notch
    wheel(60, CTRL)
    assert grid.thumbnail_size == "large"
    wheel(-120, CTRL)
    assert grid.thumbnail_size == "medium"
    wheel(-120, NONE)  # a plain wheel scrolls
    assert grid.thumbnail_size == "medium"


def test_scrubber_jumps_to_a_year(qtbot, grid):
    grid.set_data_source(big_source())
    paint(grid)
    rect = grid._scrubber_rect()
    assert not rect.isNull()
    bar = grid.verticalScrollBar()
    bottom = QPoint(rect.center().x(), grid.viewport().height() - 1)
    qtbot.mouseMove(grid.viewport(), bottom)
    paint(grid)  # with its "Mon YYYY" bubble
    qtbot.mousePress(grid.viewport(), Qt.MouseButton.LeftButton, pos=bottom)
    assert bar.value() == bar.maximum()
    qtbot.mouseRelease(grid.viewport(), Qt.MouseButton.LeftButton, pos=bottom)
    assert grid.index_at(bottom) is None  # the scrubber is not a photo
    # It hides when the photos span less than two screens.
    grid.set_data_source(ListSource([((2020, 1, 1), 5)]))
    assert grid._scrubber_rect().isNull()


def test_top_widget_sits_above_the_photos_and_scrolls_with_them(grid):
    grid.set_data_source(big_source())
    plain = grid.visual_rect(0).top()

    class Banner(QWidget):
        tall = 100

        def sizeHint(self):
            return QSize(0, self.tall)

    banner = Banner()
    grid.set_top_widget(banner)
    banner.show()
    grid.fit_top_widget()
    space = TOP_MARGIN + 100
    assert banner.parentWidget() is grid.viewport() and banner.y() == TOP_MARGIN
    assert grid.visual_rect(0).top() == plain + space
    assert grid.index_at(grid.visual_rect(0).center()) == 0

    grid.verticalScrollBar().setValue(1000)
    assert banner.y() == TOP_MARGIN - 1000
    seen = grid.visible_range()
    banner.tall = 200  # grows out of view: the photos stay put
    grid.fit_top_widget()
    assert grid.scroll_y() == 1100 and grid.visible_range() == seen

    banner.hide()
    grid.fit_top_widget()
    grid.verticalScrollBar().setValue(0)
    assert grid.visual_rect(0).top() == plain
