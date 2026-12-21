"""Geometry of the photo grid (PRD §8.6, docs/ui-revamp.md §8), free of Qt so it is
unit-testable.

Items are addressed by a flat index in grid order: newest first, with photos that have no
date in a final "Unknown date" section. Coordinates are content coordinates in pixels:
y = 0 is the top of the first header. Lookups for a scroll offset or a point use ``bisect``.

``JustifiedLayout`` lays out justified rows of photos at their own aspect ratios, grouped by
day under month headers. It keeps prefix sums in an ``array`` for each day and finds each
row's end by bisecting that day's sums. A scan batch can reuse rows for days it did not change.
"""

from __future__ import annotations

from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import accumulate, chain, cycle, islice, repeat
from operator import add

MonthKey = tuple[int, int] | None  # (year, month), or None for "Unknown date"

UNKNOWN_LABEL = "Unknown date"
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def month_label(key: MonthKey) -> str:
    """Header text: "October 2026", or "Unknown date". English, like the rest of the UI."""
    if key is None:
        return UNKNOWN_LABEL
    year, month = key
    return f"{_MONTHS[month - 1]} {year}"


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Visible:
    """What intersects a vertical band: sections whose header or rows show, and items."""

    first_section: int
    end_section: int  # exclusive
    first_item: int
    end_item: int  # exclusive; may include a few items just outside the band horizontally

    @property
    def empty(self) -> bool:
        return self.first_item >= self.end_item and self.first_section >= self.end_section


DayKey = tuple[int, int, int] | None  # (year, month, day), or None for "Unknown date"

DEFAULT_ASPECT = 4 / 3  # for a photo whose size is not known
MIN_ASPECT, MAX_ASPECT = 0.5, 2.5  # so a panorama can't take a whole row
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@lru_cache(maxsize=16_384)
def day_key(taken_at_local: str | None) -> DayKey:
    """The day of an ISO 8601 local date such as ``2019-01-31T23:59:59``."""
    if not taken_at_local or len(taken_at_local) < 10:
        return None
    try:
        day = date.fromisoformat(taken_at_local[0:10])
    except ValueError:
        return None
    return (day.year, day.month, day.day)


def day_label(key: DayKey) -> str:
    """Day header text: "Saturday, 3 Dec". The month header above it gives the year."""
    if key is None:
        return UNKNOWN_LABEL
    year, month, day = key
    weekday = _WEEKDAYS[date(year, month, day).weekday()]
    return f"{weekday}, {day} {_MONTHS[month - 1][:3]}"


@dataclass(frozen=True, slots=True)
class Header:
    kind: str  # "month" or "day"
    label: str
    rect: Rect
    first_item: int
    end_item: int


@dataclass(frozen=True, slots=True)
class ItemAnchor:
    """A scroll position held on an item, so it survives a reflow or a new layout."""

    index: int  # first item of the row at (or just below) the scroll position
    offset: int  # pixels from that row's top; negative inside the headers above it


class JustifiedLayout:
    """Justified rows of photos grouped by day, with a header per month and per day.

    ``days`` lists each day's key and photo count in grid order (newest first, ``None``
    last); ``aspects`` holds every photo's width / height in the same order. A missing
    aspect counts as 4:3, and all are clamped to 0.5-2.5.

    Each month starts with a header ``month_header_height`` high and each day with one
    ``day_header_height`` high ("Unknown date" has only its month-level header). A day's
    rows fill the width between ``gap`` margins, with ``gap`` between photos and below
    each row. A full row is scaled to the width, with or without its last photo,
    whichever keeps it nearer ``row_height``. A day's last row, if not full, keeps
    ``row_height`` and is left-aligned.
    """

    def __init__(
        self,
        days: Sequence[tuple[DayKey, int]],
        aspects: Iterable[float | None],
        width: int,
        row_height: int,
        gap: int = 4,
        month_header_height: int = 48,
        day_header_height: int = 32,
        square: bool = False,
    ) -> None:
        if row_height <= 0 or gap < 0 or month_header_height < 0 or day_header_height < 0:
            raise ValueError("row_height must be positive, other sizes >= 0")
        self.row_height = row_height
        self.gap = gap
        self.month_header_height = month_header_height
        self.day_header_height = day_header_height
        self.square = square
        self._estimated = False
        self._set_days(days)
        values = iter(aspects)
        self._prefixes = [self._day_prefix(islice(values, count)) for _, count in days]
        if any(
            len(prefix) != count + 1
            for prefix, (_, count) in zip(self._prefixes, days, strict=True)
        ):
            raise ValueError(f"too few aspects for {self.count} photos")
        if next(values, ...) is not ...:
            raise ValueError(f"too many aspects for {self.count} photos")
        self.reflow(width)

    def _day_prefix(self, aspects: Iterable[float | None]) -> array:
        # prefix[i] is the width of this day's photos 0..i-1 at row_height including
        # their gaps. Each day starts at zero so its rows remain valid after insertions
        # elsewhere. The clamp is inline to avoid a function call per photo.
        lo, hi = MIN_ASPECT, MAX_ASPECT
        target, gap = self.row_height, self.gap
        widths = (
            (DEFAULT_ASPECT if a is None else lo if a < lo else hi if a > hi else a) * target + gap
            for a in aspects
        )
        return array("d", accumulate(widths, initial=0.0))

    def _set_days(self, days: Sequence[tuple[DayKey, int]]) -> None:
        _check_day_order(days)
        self.day_keys: list[DayKey] = [key for key, _ in days]
        self._day_first = [0, *accumulate(count for _, count in days)]  # plus an end
        self.count = self._day_first[-1]
        self.month_keys: list[MonthKey] = []
        self._month_first_day: list[int] = []  # plus an end
        self._month_of_day: list[int] = []
        for d, key in enumerate(self.day_keys):
            month = None if key is None else (key[0], key[1])
            if not self.month_keys or self.month_keys[-1] != month:
                self.month_keys.append(month)
                self._month_first_day.append(d)
            self._month_of_day.append(len(self.month_keys) - 1)
        self._month_first_day.append(len(self.day_keys))

    @classmethod
    def estimated(
        cls,
        days: Sequence[tuple[DayKey, int]],
        first_aspects: Sequence[float | None],
        width: int,
        row_height: int,
        **sizes: int | bool,
    ) -> JustifiedLayout:
        """A layout for before all aspects have loaded: the first photos' known aspects,
        then the same mix repeated for the rest (4:3 if none are known). Replace it with the
        exact layout once the rest have loaded, holding the scroll position with
        :meth:`anchor`.

        Repeating the mix lands within a few percent of the exact height; one average
        aspect for every photo is up to 20% out, because uniform rows round the same way.
        """
        rest = sum(count for _, count in days) - len(first_aspects)
        repeated = islice(cycle(first_aspects or [None]), max(0, rest))
        layout = cls(days, chain(first_aspects, repeated), width, row_height, **sizes)
        layout._estimated = True
        return layout

    def insert_days(
        self, days: Sequence[tuple[DayKey, int]], aspects: Sequence[float | None]
    ) -> bool:
        """Refresh an exact layout after insertions, keeping rows for days whose count stayed
        the same. Return False when the old or new layout is estimated."""
        if self._estimated or len(aspects) != sum(count for _, count in days):
            return False
        old_days = {key: day for day, key in enumerate(self.day_keys)}
        old_prefixes = self._prefixes
        self._set_days(days)
        prefixes = []
        reuse = {}
        for day, (key, count) in enumerate(days):
            old_day = old_days.get(key)
            if old_day is not None and len(old_prefixes[old_day]) == count + 1:
                prefix = old_prefixes[old_day]
                reuse[day] = old_day
            else:
                start = self._day_first[day]
                prefix = self._day_prefix(aspects[start : start + count])
            prefixes.append(prefix)
        self._prefixes = prefixes
        self._reflow(self.width, reuse)
        return True

    def reflow(self, width: int) -> None:
        """Recompute rows and headers for a new viewport width: one ``bisect`` over the
        prefix sums per row, so O(rows log items) rather than a pass over every photo."""
        self._reflow(width, {})

    def _reflow(self, width: int, reuse: dict[int, int]) -> None:
        self.width = width
        self.left = gap = self.gap
        target = self.row_height
        room = max(1, width - 2 * gap)  # the width a full row spans
        reach = room + gap  # a full row's prefix-sum span: its photos and their gaps
        square = self.square
        if square:
            columns = max(1, round(reach / (target + gap)))
            square_size = max(1, reach // columns - gap)
            square_step = square_size + gap

        row_first: list[int] = []
        row_top: list[int] = []
        row_h: list[float] = []
        row_day: list[int] = []
        day_top: list[int] = []
        day_first_row: list[int] = []
        month_top: list[int] = []
        month_first_day = self._month_first_day
        y = 0
        for d, (key, prefix) in enumerate(zip(self.day_keys, self._prefixes, strict=True)):
            if month_first_day[len(month_top)] == d:
                month_top.append(y)
                y += self.month_header_height
            day_top.append(y)
            if key is not None:
                y += self.day_header_height
            day_first_row.append(len(row_first))
            first_item = self._day_first[d]
            old_day = reuse.get(d)
            if old_day is not None:
                first, end = self._day_first_row[old_day : old_day + 2]
                index_shift = first_item - self._row_first[first]
                top_shift = y - self._row_top[first]
                row_first.extend(map(add, self._row_first[first:end], repeat(index_shift)))
                row_top.extend(map(add, self._row_top[first:end], repeat(top_shift)))
                row_h.extend(self._row_h[first:end])
                row_day.extend(repeat(d, end - first))
                y = row_top[-1] + round(row_h[-1]) + gap
                continue
            end = len(prefix) - 1
            if square:
                rows = (end + columns - 1) // columns
                row_first.extend(range(first_item, first_item + end, columns))
                row_top.extend(range(y, y + rows * square_step, square_step))
                row_h.extend(repeat(square_size, rows))
                row_day.extend(repeat(d, rows))
                y += rows * square_step
                continue

            start = 0
            end_width = prefix[end]
            base = 0.0
            while (edge := base + reach) <= end_width:
                stop = bisect_left(prefix, edge, start + 1)
                gaps = (stop - start) * gap
                h = (reach - gaps) * target / (prefix[stop] - base - gaps)
                if stop > start + 1:
                    # Try leaving the last photo for the next row.
                    gaps -= gap
                    taller = (reach - gaps) * target / (prefix[stop - 1] - base - gaps)
                    if taller - target < target - h:
                        stop, h = stop - 1, taller
                row_first.append(first_item + start)
                row_top.append(y)
                row_h.append(h)
                row_day.append(d)
                y += round(h) + gap
                start = stop
                base = prefix[stop]
            if start < end:  # the day ends with an incomplete, left-aligned row
                row_first.append(first_item + start)
                row_top.append(y)
                row_h.append(target)
                row_day.append(d)
                y += target + gap
        row_first.append(self.count)
        day_first_row.append(len(row_top))
        self._row_first, self._row_top, self._row_h = row_first, row_top, row_h
        self._row_day = row_day
        self._day_top, self._day_first_row, self._month_top = day_top, day_first_row, month_top
        self.height = y

    # Rows --------------------------------------------------------------------------

    @property
    def rows(self) -> int:
        return len(self._row_top)

    def row_of(self, index: int) -> int:
        if not 0 <= index < self.count:
            raise IndexError(index)
        return bisect_right(self._row_first, index) - 1

    def _row_at_y(self, y: int) -> int:
        """The last row starting at or above ``y`` (clamped to the first)."""
        return max(0, bisect_right(self._row_top, y) - 1)

    def _row_bottom(self, row: int) -> int:
        return self._row_top[row] + round(self._row_h[row])

    def _cell(self, row: int, index: int) -> Rect:
        gap = self.gap
        start = self._row_first[row]
        h = self._row_h[row]
        if self.square:
            side = round(h)
            return Rect(self.left + (index - start) * (side + gap), self._row_top[row], side, side)
        scale = h / self.row_height
        before = index - start  # photos to the left, each followed by a gap
        day = self._row_day[row]
        prefix = self._prefixes[day]
        start -= self._day_first[day]
        index -= self._day_first[day]
        x = self.left + (prefix[index] - prefix[start] - before * gap) * scale + before * gap
        w = (prefix[index + 1] - prefix[index] - gap) * scale
        x0 = round(x)
        return Rect(x0, self._row_top[row], round(x + w) - x0, round(h))

    def _row_cells(self, row: int) -> Iterator[tuple[int, Rect]]:
        for index in range(self._row_first[row], self._row_first[row + 1]):
            yield index, self._cell(row, index)

    # Days and months ---------------------------------------------------------------

    def section_of(self, index: int) -> int:
        """The day (section) an item belongs to."""
        if not 0 <= index < self.count:
            raise IndexError(index)
        return bisect_right(self._day_first, index) - 1

    def month_at_y(self, y: int) -> int:
        """The month whose header or rows contain ``y`` (clamped), for the sticky header."""
        return max(0, bisect_right(self._month_top, y) - 1)

    def month_top(self, month: int) -> int:
        return self._month_top[month]

    def month_header(self, month: int, y: int) -> Header:
        first_day, end_day = self._month_first_day[month : month + 2]
        return Header(
            "month",
            month_label(self.month_keys[month]),
            Rect(0, y, self.width, self.month_header_height),
            self._day_first[first_day],
            self._day_first[end_day],
        )

    def year_marks(self) -> list[tuple[int, int]]:
        """``(year, y)`` at the top of each year's newest month, for the year scrubber."""
        marks: list[tuple[int, int]] = []
        for key, y in zip(self.month_keys, self._month_top, strict=True):
            if key is not None and (not marks or marks[-1][0] != key[0]):
                marks.append((key[0], y))
        return marks

    # Items -------------------------------------------------------------------------

    def item_rect(self, index: int) -> Rect:
        return self._cell(self.row_of(index), index)

    def item_top(self, index: int) -> int:
        """Where to scroll to put ``index`` at the top: its row's top, or the top of the
        headers above that row when it is the first of its day."""
        row, day = self.row_of(index), self.section_of(index)
        if row != self._day_first_row[day]:
            return self._row_top[row]
        month = self._month_of_day[day]
        if self._month_first_day[month] == day:
            return self._month_top[month]
        return self._day_top[day]

    def item_at(self, x: int, y: int) -> int | None:
        """Hit-test a content point. Headers, gaps and margins hit nothing."""
        if not self.count or y < 0:
            return None
        row = self._row_at_y(y)
        if not self._row_top[row] <= y < self._row_bottom(row):
            return None
        for index, r in self._row_cells(row):
            if r.x <= x < r.x + r.width:
                return index
        return None

    def _rows_in(self, top: int, bottom: int) -> range:
        """The rows whose photos intersect the band ``top <= y < bottom``."""
        first = self._row_at_y(top)
        if first < self.rows and self._row_bottom(first) <= top:
            first += 1
        return range(first, max(first, bisect_left(self._row_top, bottom)))

    def visible(self, top: int, bottom: int) -> Visible:
        """Days (as sections) and items intersecting the band ``top <= y < bottom``."""
        if not self.count or bottom <= top or bottom <= 0 or top >= self.height:
            return Visible(0, 0, 0, 0)
        rows = self._rows_in(top, bottom)
        first_day = max(0, bisect_right(self._day_top, top) - 1)
        end_day = bisect_left(self._day_top, bottom)
        return Visible(first_day, end_day, self._row_first[rows.start], self._row_first[rows.stop])

    def visible_cells(self, top: int, bottom: int) -> Iterator[tuple[int, Rect]]:
        """``(index, rect)`` for each photo intersecting the band, in grid order."""
        if not self.count or bottom <= top:
            return
        for row in self._rows_in(top, bottom):
            yield from self._row_cells(row)

    def visible_headers(self, top: int, bottom: int) -> Iterator[Header]:
        """The month and day headers intersecting the band, top to bottom."""
        if not self.count or bottom <= top:
            return
        month_h, day_h = self.month_header_height, self.day_header_height
        first_month = max(0, bisect_right(self._month_top, top) - 1)
        for m in range(first_month, bisect_left(self._month_top, bottom)):
            y = self._month_top[m]
            if month_h and y + month_h > top:
                yield self.month_header(m, y)
            first_day = max(self._month_first_day[m], bisect_right(self._day_top, top) - 1)
            for d in range(first_day, self._month_first_day[m + 1]):
                y = self._day_top[d]
                if y >= bottom:
                    return
                key = self.day_keys[d]
                if key is not None and day_h and y + day_h > top:
                    yield Header(
                        "day",
                        day_label(key),
                        Rect(0, y, self.width, day_h),
                        self._day_first[d],
                        self._day_first[d + 1],
                    )

    # Keyboard navigation -----------------------------------------------------------

    def step(self, index: int, direction: str) -> int:
        """The item reached from ``index`` by an arrow key ("left", "right", "up", "down").

        Up and down move to the photo in the row above or below whose centre is nearest
        this one's, crossing day and month boundaries.
        """
        if direction == "left":
            return max(0, index - 1)
        if direction == "right":
            return min(self.count - 1, index + 1)
        if direction not in ("up", "down"):
            raise ValueError(direction)
        row = self.row_of(index) + (-1 if direction == "up" else 1)
        if not 0 <= row < self.rows:
            return index
        r = self.item_rect(index)
        centre = r.x + r.width / 2
        cells = self._row_cells(row)
        return min(cells, key=lambda cell: abs(cell[1].x + cell[1].width / 2 - centre))[0]

    # Scroll anchoring --------------------------------------------------------------

    def anchor(self, y: int) -> ItemAnchor:
        """Describe scroll position ``y`` by an item, to restore after a reflow or after
        replacing this layout with another of the same photos (estimated by exact)."""
        if not self.count:
            return ItemAnchor(0, 0)
        row = self._row_at_y(y)
        if y >= self._row_bottom(row) + self.gap and row + 1 < self.rows:
            row += 1  # in the headers above the next row
        return ItemAnchor(self._row_first[row], y - self._row_top[row])

    def anchor_y(self, anchor: ItemAnchor) -> int:
        """The scroll position for ``anchor`` in this layout."""
        if not self.count:
            return 0
        row = self.row_of(min(anchor.index, self.count - 1))
        offset = min(anchor.offset, round(self._row_h[row]) + self.gap - 1)
        return max(0, self._row_top[row] + offset)


def _check_day_order(days: Sequence[tuple[DayKey, int]]) -> None:
    """Days must be in grid order, each once and not empty, so ``aspects`` lines up."""
    previous: DayKey = None
    for i, (key, count) in enumerate(days):
        if count <= 0:
            raise ValueError(f"day {key!r} has {count} photos")
        if i and (previous is None or (key is not None and key >= previous)):
            raise ValueError("days must be newest first, each once, with None last")
        previous = key
