"""Unit tests for the Qt-free justified grid layout (docs/ui-revamp.md §8)."""

import random
from collections import defaultdict
from datetime import date, timedelta

import pytest

from imagory.ui.grid_layout import (
    Header,
    ItemAnchor,
    JustifiedLayout,
    Rect,
    day_key,
    day_label,
    month_label,
)

ROW, GAP, MONTH, DAY = 100, 4, 40, 20
SIZES = dict(gap=GAP, month_header_height=MONTH, day_header_height=DAY)


def make(days, aspects, width=1000, row_height=ROW):
    return JustifiedLayout(days, aspects, width, row_height, **SIZES)


def random_library(photos=600, seed=7):
    """Days newest first over two years, 1 to 30 photos each, a few undated, mixed aspects."""
    rng = random.Random(seed)
    days = []
    day = date(2025, 12, 31)
    left = photos - 5
    while left > 0:
        count = min(left, rng.randint(1, 30))
        days.append(((day.year, day.month, day.day), count))
        left -= count
        day -= timedelta(days=rng.randint(1, 9))
    days.append((None, 5))
    aspects = rng.choices([4 / 3, 3 / 4, 16 / 9, 1.0, 3.5, 0.2, None], k=photos)
    return days, aspects


def all_cells(layout):
    return list(layout.visible_cells(0, layout.height))


def rows_of(layout):
    """``{y: [(index, rect), ...]}`` for every row, left to right."""
    rows = defaultdict(list)
    for index, r in all_cells(layout):
        rows[r.y].append((index, r))
    return rows


def test_day_key_and_label():
    assert day_key("2019-01-31T23:59:59") == (2019, 1, 31)
    assert day_key("2026-10-05") == (2026, 10, 5)
    assert day_key(None) is None
    assert day_key("2019-01") is None
    assert day_key("2019-02-30T00:00:00") is None
    assert day_label((2022, 12, 3)) == "Saturday, 3 Dec"
    assert day_label((2026, 1, 12)) == "Monday, 12 Jan"
    assert day_label(None) == "Unknown date"


def test_full_rows_span_the_width_and_last_rows_keep_the_target_height():
    days, aspects = random_library()
    for width in (500, 1000, 1777):
        layout = make(days, aspects, width)
        rows = rows_of(layout)
        assert len(rows) == layout.rows
        last_rows = {}  # day: the y of its last row
        for y, cells in rows.items():
            day = layout.section_of(cells[0][0])
            last_rows[day] = max(y, last_rows.get(day, y))
        for y, cells in rows.items():
            first, last = cells[0][1], cells[-1][1]
            assert first.x == GAP
            for (_, a), (_, b) in zip(cells, cells[1:], strict=False):
                assert abs(b.x - (a.x + a.width) - GAP) <= 1  # gaps within rounding
            right = last.x + last.width
            full = abs(right - (width - GAP)) <= 1
            if y in last_rows.values():
                assert full or (first.height == ROW and right < width - GAP)
            else:
                assert full


def test_last_row_of_a_day_is_not_stretched():
    # Three 4:3 photos are 3 * 133 + gaps wide: half of a 1000 px row.
    layout = make([((2024, 5, 1), 3)], [4 / 3] * 3)
    cells = all_cells(layout)
    assert [r.height for _, r in cells] == [ROW] * 3
    assert [r.x for _, r in cells] == [4, 141, 279]
    # A full row then the rest: the full one is scaled, the last keeps the target height.
    layout = make([((2024, 5, 1), 9)], [4 / 3] * 9)
    heights = [r.height for _, r in all_cells(layout)]
    assert heights[0] != ROW and heights[-1] == ROW


def test_aspects_are_clamped_and_none_is_four_by_three():
    layout = make([((2024, 5, 1), 4)], [10.0, 0.1, None, 1.0])
    assert [r.width for _, r in all_cells(layout)] == [250, 50, 133, 100]


def test_a_photo_wider_than_the_row_fills_it_alone():
    layout = make([((2024, 5, 1), 2)], [2.5, 2.5], width=208)  # 200 px room, 250 px photos
    assert [layout.item_rect(i) for i in range(2)] == [
        Rect(4, MONTH + DAY, 200, 80),
        Rect(4, MONTH + DAY + 84, 200, 80),
    ]


def test_header_positions_month_and_year_marks():
    days = [((2024, 5, 2), 3), ((2024, 5, 1), 2), ((2023, 4, 30), 1), (None, 2)]
    layout = make(days, [1.0] * 8)  # every day fits on one unstretched row
    row = ROW + GAP
    assert list(layout.visible_headers(0, layout.height)) == [
        Header("month", "May 2024", Rect(0, 0, 1000, MONTH), 0, 5),
        Header("day", "Thursday, 2 May", Rect(0, 40, 1000, DAY), 0, 3),
        Header("day", "Wednesday, 1 May", Rect(0, 60 + row, 1000, DAY), 3, 5),
        Header("month", "April 2023", Rect(0, 80 + 2 * row, 1000, MONTH), 5, 6),
        Header("day", "Sunday, 30 Apr", Rect(0, 120 + 2 * row, 1000, DAY), 5, 6),
        Header("month", "Unknown date", Rect(0, 140 + 3 * row, 1000, MONTH), 6, 8),
    ]
    assert layout.item_rect(7).y == 180 + 3 * row  # "Unknown date" has no day header
    assert layout.height == 180 + 4 * row
    assert layout.month_keys == [(2024, 5), (2023, 4), None]
    assert [layout.month_top(m) for m in range(3)] == [0, 80 + 2 * row, 140 + 3 * row]
    assert layout.month_at_y(0) == 0
    assert layout.month_at_y(80 + 2 * row - 1) == 0
    assert layout.month_at_y(80 + 2 * row) == 1
    assert layout.month_at_y(layout.height + 50) == 2
    assert layout.year_marks() == [(2024, 0), (2023, 80 + 2 * row)]
    # A band that cuts through: only what intersects it.
    band = list(layout.visible_headers(50, 60 + row + 1))
    assert [h.label for h in band] == ["Thursday, 2 May", "Wednesday, 1 May"]


def test_item_at_and_item_rect_round_trip():
    days, aspects = random_library()
    layout = make(days, aspects, 1111)
    for index in range(layout.count):
        r = layout.item_rect(index)
        assert layout.item_at(r.x, r.y) == index
        assert layout.item_at(r.x + r.width - 1, r.y + r.height - 1) == index
        assert layout.item_at(r.x + r.width // 2, r.y + r.height // 2) == index
    assert layout.item_at(1, 100) is None  # left margin
    assert layout.item_at(500, 5) is None  # month header
    assert layout.item_at(500, -1) is None
    assert layout.item_at(500, layout.height + 10) is None
    assert [i for i, _ in all_cells(layout)] == list(range(layout.count))
    with pytest.raises(IndexError):
        layout.item_rect(layout.count)


def test_visible_matches_brute_force():
    days, aspects = random_library()
    layout = make(days, aspects, 900)
    rects = [layout.item_rect(i) for i in range(layout.count)]
    rng = random.Random(3)
    for _ in range(300):
        top = rng.randrange(-50, layout.height)
        bottom = top + rng.randrange(1, 700)
        hit = [i for i, r in enumerate(rects) if r.y < bottom and r.y + r.height > top]
        vis = layout.visible(top, bottom)
        if hit:
            assert (vis.first_item, vis.end_item) == (hit[0], hit[-1] + 1)
        else:
            assert vis.first_item == vis.end_item
        assert [i for i, _ in layout.visible_cells(top, bottom)] == hit
        days_hit = {layout.section_of(i) for i in hit}
        assert days_hit <= set(range(vis.first_section, vis.end_section))


def test_anchor_round_trip_and_restore_after_a_width_change():
    days, aspects = random_library()
    wide = make(days, aspects, 1400)
    narrow = make(days, aspects, 700)
    for y in range(0, wide.height, 7):
        anchor = wide.anchor(y)
        assert wide.anchor_y(anchor) == y
        # The anchored photo keeps its distance from the top of the viewport, except that
        # an offset into a row's gap is held inside the (shorter) row it moves to.
        rect = narrow.item_rect(anchor.index)
        offset = min(anchor.offset, rect.height + GAP - 1)
        assert narrow.anchor_y(anchor) - rect.y == offset
    assert narrow.anchor_y(ItemAnchor(10**9, 5)) <= narrow.height  # clamped


def test_reflow_matches_a_fresh_layout():
    days, aspects = random_library()
    layout = make(days, aspects, 1400)
    layout.reflow(800)
    fresh = make(days, aspects, 800)
    assert layout.height == fresh.height and all_cells(layout) == all_cells(fresh)


def test_scan_insertions_reuse_unchanged_days_and_match_a_fresh_layout(monkeypatch):
    days = [((2025, 5, 2), 8), ((2025, 5, 1), 7), ((2025, 4, 30), 3), (None, 6)]
    aspects = [4 / 3, 3 / 4, 1] * 8
    layout = make(days, aspects, 525)
    updated_days = [((2025, 6, 1), 1), (days[0][0], 9), *days[1:]]
    updated_aspects = [2.5, *aspects[:6], 0.75, *aspects[6:]]
    fresh = make(updated_days, updated_aspects, 525)
    rebuilt = []
    prefix = layout._day_prefix

    def record(values):
        rebuilt.append(len(values))
        return prefix(values)

    monkeypatch.setattr(layout, "_day_prefix", record)
    assert layout.insert_days(updated_days, updated_aspects)
    assert rebuilt == [1, 9]
    assert layout.height == fresh.height and all_cells(layout) == all_cells(fresh)
    assert list(layout.visible_headers(0, layout.height)) == list(
        fresh.visible_headers(0, fresh.height)
    )
    layout.reflow(625)
    assert all_cells(layout) == all_cells(make(updated_days, updated_aspects, 625))


def test_estimated_height_is_close_to_the_exact_one():
    days, _ = random_library(3000)
    uniform = [1.5] * 3000
    exact = make(days, uniform)
    assert JustifiedLayout.estimated(days, [1.5] * 50, 1000, ROW, **SIZES).height == exact.height
    unknown = JustifiedLayout.estimated(days, [], 1000, ROW, **SIZES)
    assert unknown.height == make(days, [None] * 3000).height
    rng = random.Random(11)
    mixed = rng.choices([4 / 3, 3 / 4, 16 / 9, 1.0, None], [45, 25, 10, 10, 5], k=3000)
    for width in (640, 1000, 1920):
        exact = make(days, mixed, width)
        estimate = JustifiedLayout.estimated(days, mixed[:200], width, ROW, **SIZES)
        assert abs(estimate.height - exact.height) / exact.height < 0.05
        assert all_cells(estimate)[:20] == all_cells(exact)[:20]  # the first screen holds


def test_step_moves_by_row_to_the_nearest_centre():
    # Day 1: 4 photos on one row; day 2: 2 photos on the next row.
    layout = make([((2024, 5, 2), 4), ((2024, 5, 1), 2)], [1.0] * 6, width=1000)
    assert layout.step(0, "left") == 0 and layout.step(5, "right") == 5
    assert layout.step(1, "right") == 2 and layout.step(2, "left") == 1
    assert layout.step(0, "down") == 4  # x 4..104 is above photo 4
    assert layout.step(3, "down") == 5  # nearest centre in the shorter row
    assert layout.step(5, "up") == 1
    assert layout.step(2, "up") == 2 and layout.step(4, "down") == 4
    with pytest.raises(ValueError):
        layout.step(0, "sideways")


def test_item_top_includes_the_headers_of_a_first_row():
    days = [((2024, 5, 2), 12), ((2024, 5, 1), 2)]
    layout = make(days, [1.0] * 14, width=500)  # 4 or 5 photos per row
    assert layout.row_of(11) > 0
    assert layout.item_top(0) == 0  # first row of the month: from its month header
    assert layout.item_top(11) == layout.item_rect(11).y  # a later row: the row itself
    assert layout.item_top(12) == layout.item_rect(12).y - DAY  # from its day header


def test_empty_layout():
    layout = make([], [])
    assert layout.count == 0 and layout.height == 0 and layout.rows == 0
    assert layout.visible(0, 500).empty
    assert list(layout.visible_cells(0, 500)) == []
    assert list(layout.visible_headers(0, 500)) == []
    assert layout.item_at(50, 50) is None
    assert layout.anchor(0) == ItemAnchor(0, 0) and layout.anchor_y(ItemAnchor(3, 5)) == 0
    assert layout.year_marks() == []


def test_bad_input_is_refused():
    with pytest.raises(ValueError):
        make([((2024, 5, 1), 1), ((2024, 5, 2), 1)], [1.0, 1.0])  # oldest first
    with pytest.raises(ValueError):
        make([((2024, 5, 1), 1), ((2024, 5, 1), 1)], [1.0, 1.0])  # a day twice
    with pytest.raises(ValueError):
        make([(None, 1), ((2024, 5, 1), 1)], [1.0, 1.0])  # undated not last
    with pytest.raises(ValueError):
        make([((2024, 5, 1), 0)], [])
    with pytest.raises(ValueError):
        make([((2024, 5, 1), 2)], [1.0])  # too few aspects
    with pytest.raises(ValueError):
        make([((2024, 5, 1), 1)], [1.0], row_height=0)


def test_month_label():
    assert month_label((2026, 10)) == "October 2026"
    assert month_label((1999, 1)) == "January 1999"
    assert month_label(None) == "Unknown date"
