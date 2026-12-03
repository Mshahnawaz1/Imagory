"""Geometry of the photo grid (PRD §8.6), free of Qt so it is unit-testable.

Items are addressed by a flat index in grid order: newest first, with photos that have no
date in a final "Unknown date" section. Coordinates are content coordinates in pixels:
y = 0 is the top of the first header. Lookups for a scroll offset or a point use ``bisect``.

- ``GridLayout``: today's grid of square cells in month sections. It is computed from
  per-month counts only, so it costs as much as its few hundred sections.
- ``JustifiedLayout`` (docs/ui-revamp.md §8), which replaces it: justified rows of photos at
  their own aspect ratios, grouped by day under month headers. It keeps one prefix sum per
  item in a flat ``array``, and finds each row's end by bisecting it, so a reflow costs
  one ``bisect`` per row rather than a step per photo.
"""

from __future__ import annotations

from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import accumulate, chain, cycle, islice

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


def month_key(taken_at_local: str | None) -> MonthKey:
    """The section of an ISO 8601 local date such as ``2019-01-31T23:59:59``."""
    if not taken_at_local or len(taken_at_local) < 7:
        return None
    try:
        year, month = int(taken_at_local[0:4]), int(taken_at_local[5:7])
    except ValueError:
        return None
    return (year, month) if 1 <= month <= 12 else None


def month_label(key: MonthKey) -> str:
    """Header text: "October 2026", or "Unknown date". English, like the rest of the UI."""
    if key is None:
        return UNKNOWN_LABEL
    year, month = key
    return f"{_MONTHS[month - 1]} {year}"


@dataclass(frozen=True, slots=True)
class Section:
    key: MonthKey
    label: str
    first: int  # flat index of the section's first item
    count: int


def build_sections(month_counts: Iterable[tuple[MonthKey, int]]) -> list[Section]:
    """Sections newest first with "Unknown date" last; empty months are dropped.

    Repeated keys are added together. The data source must order its items the same way.
    """
    totals: dict[MonthKey, int] = {}
    for key, count in month_counts:
        if count < 0:
            raise ValueError(f"negative count for {key!r}")
        totals[key] = totals.get(key, 0) + count
    unknown = totals.pop(None, 0)
    keys: list[MonthKey] = sorted((k for k in totals if totals[k]), reverse=True)
    if unknown:
        keys.append(None)
        totals[None] = unknown
    sections = []
    first = 0
    for key in keys:
        sections.append(Section(key, month_label(key), first, totals[key]))
        first += totals[key]
    return sections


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


@dataclass(frozen=True, slots=True)
class Anchor:
    """A scroll position expressed independently of the column count, for reflow."""

    section: int
    local_index: int | None  # item within the section whose row is at the top, or None
    offset: int  # pixels from that row's (or the section's) top to the scroll position


class GridLayout:
    """Header and cell positions for one viewport width.

    Each section is a header ``header_height`` high followed by its rows. A row is
    ``cell_size + caption_height`` high with ``spacing`` below it; cells are ``cell_size``
    wide. Columns are centred horizontally.
    """

    def __init__(
        self,
        sections: list[Section],
        width: int,
        cell_size: int,
        spacing: int = 4,
        header_height: int = 40,
        caption_height: int = 0,
    ) -> None:
        if cell_size <= 0 or spacing < 0 or header_height < 0 or caption_height < 0:
            raise ValueError("cell_size must be positive, other sizes >= 0")
        self.sections = sections
        self.cell_size = cell_size
        self.spacing = spacing
        self.header_height = header_height
        self.caption_height = caption_height
        self.cell_height = cell_size + caption_height
        self.pitch = cell_size + spacing  # column pitch
        self.row_pitch = self.cell_height + spacing
        self.count = sections[-1].first + sections[-1].count if sections else 0
        self._firsts = [s.first for s in sections]
        self.reflow(width)

    def reflow(self, width: int) -> None:
        """Recompute positions for a new viewport width: O(sections)."""
        self.width = width
        self.columns = max(1, (width - self.spacing) // self.pitch)
        used = self.columns * self.pitch - self.spacing
        self.left = max(self.spacing, (width - used) // 2)
        tops = []
        rows = []
        y = 0
        for section in self.sections:
            tops.append(y)
            n = -(-section.count // self.columns)
            rows.append(n)
            y += self.header_height + n * self.row_pitch
        self._tops = tops
        self._rows = rows
        self.height = y + self.spacing if self.sections else 0

    # Sections ----------------------------------------------------------------------

    def section_top(self, section: int) -> int:
        return self._tops[section]

    def section_rows(self, section: int) -> int:
        return self._rows[section]

    def section_at_y(self, y: int) -> int:
        """The section whose header or rows contain ``y`` (clamped to the first and last)."""
        return max(0, bisect_right(self._tops, y) - 1)

    def section_of(self, index: int) -> int:
        if not 0 <= index < self.count:
            raise IndexError(index)
        return bisect_right(self._firsts, index) - 1

    def header_rect(self, section: int) -> Rect:
        return Rect(0, self._tops[section], self.width, self.header_height)

    # Items -------------------------------------------------------------------------

    def item_rect(self, index: int) -> Rect:
        s = self.section_of(index)
        row, col = divmod(index - self._firsts[s], self.columns)
        y = self._tops[s] + self.header_height + row * self.row_pitch
        return Rect(self.left + col * self.pitch, y, self.cell_size, self.cell_height)

    def item_at(self, x: int, y: int) -> int | None:
        """Hit-test a content point. Headers, gaps and margins hit nothing."""
        if not self.sections or y < 0 or y >= self.height:
            return None
        s = self.section_at_y(y)
        dy = y - self._tops[s] - self.header_height
        dx = x - self.left
        if dy < 0 or dx < 0:
            return None
        row, in_row = divmod(dy, self.row_pitch)
        col, in_col = divmod(dx, self.pitch)
        if in_row >= self.cell_height or in_col >= self.cell_size or col >= self.columns:
            return None
        local = row * self.columns + col
        section = self.sections[s]
        return section.first + local if local < section.count else None

    def visible(self, top: int, bottom: int) -> Visible:
        """Sections and items intersecting the band ``top <= y < bottom``."""
        if not self.sections or bottom <= top or bottom <= 0 or top >= self.height:
            return Visible(0, 0, 0, 0)
        s0 = self.section_at_y(top)
        s1 = self.section_at_y(bottom - 1) + 1
        first_item = self._first_item_from(s0, top)
        end_item = self._end_item_before(s1 - 1, bottom)
        return Visible(s0, s1, first_item, max(first_item, end_item))

    def _first_item_from(self, s: int, top: int) -> int:
        """First item whose cell reaches below ``top``, starting in section ``s``."""
        rows_top = self._tops[s] + self.header_height
        # Row r's cell spans [rows_top + r * row_pitch, ... + cell_height).
        row = max(0, (top - rows_top - self.cell_height) // self.row_pitch + 1)
        if row >= self._rows[s]:  # band starts below this section's rows
            return self.sections[s].first + self.sections[s].count
        return self.sections[s].first + row * self.columns

    def _end_item_before(self, s: int, bottom: int) -> int:
        """End (exclusive) of the items whose row starts above ``bottom``, in section ``s``."""
        section = self.sections[s]
        rows_top = self._tops[s] + self.header_height
        if bottom <= rows_top:
            return section.first
        rows = min(self._rows[s], -(-(bottom - rows_top) // self.row_pitch))
        return section.first + min(section.count, rows * self.columns)

    def visible_headers(self, top: int, bottom: int) -> Iterator[tuple[int, Rect]]:
        vis = self.visible(top, bottom)
        for s in range(vis.first_section, vis.end_section):
            y = self._tops[s]
            if y < bottom and y + self.header_height > top:
                yield s, Rect(0, y, self.width, self.header_height)

    def visible_cells(self, top: int, bottom: int) -> Iterator[tuple[int, Rect]]:
        """``(index, rect)`` for each cell intersecting the band, in grid order."""
        vis = self.visible(top, bottom)
        cols, pitch, left = self.columns, self.pitch, self.left
        rpitch, cw, ch = self.row_pitch, self.cell_size, self.cell_height
        for s in range(vis.first_section, vis.end_section):
            section = self.sections[s]
            start = max(vis.first_item, section.first)
            end = min(vis.end_item, section.first + section.count)
            rows_top = self._tops[s] + self.header_height
            for index in range(start, end):
                row, col = divmod(index - section.first, cols)
                yield index, Rect(left + col * pitch, rows_top + row * rpitch, cw, ch)

    # Keyboard navigation -----------------------------------------------------------

    def step(self, index: int, direction: str) -> int:
        """The item reached from ``index`` by an arrow key ("left", "right", "up", "down").

        Up and down keep the column where possible and cross section boundaries.
        """
        if direction == "left":
            return max(0, index - 1)
        if direction == "right":
            return min(self.count - 1, index + 1)
        s = self.section_of(index)
        section = self.sections[s]
        row, col = divmod(index - section.first, self.columns)
        if direction == "up":
            if row > 0:
                return index - self.columns
            if s == 0:
                return index
            prev = self.sections[s - 1]
            last_row = (prev.count - 1) // self.columns
            return prev.first + min(last_row * self.columns + col, prev.count - 1)
        if direction == "down":
            if row < self._rows[s] - 1:
                return min(index + self.columns, section.first + section.count - 1)
            if s == len(self.sections) - 1:
                return index
            nxt = self.sections[s + 1]
            return nxt.first + min(col, nxt.count - 1)
        raise ValueError(direction)

    # Scroll anchoring --------------------------------------------------------------

    def anchor(self, y: int) -> Anchor:
        """Describe scroll position ``y`` so it can be restored after a reflow."""
        if not self.sections:
            return Anchor(0, None, 0)
        s = self.section_at_y(y)
        rows_top = self._tops[s] + self.header_height
        if y < rows_top or self._rows[s] == 0:
            return Anchor(s, None, y - self._tops[s])
        row = min((y - rows_top) // self.row_pitch, self._rows[s] - 1)
        return Anchor(s, row * self.columns, y - rows_top - row * self.row_pitch)

    def anchor_y(self, anchor: Anchor) -> int:
        """The scroll position for ``anchor`` in this layout (same sections, any width)."""
        if not self.sections:
            return 0
        s = min(anchor.section, len(self.sections) - 1)
        if anchor.local_index is None:
            return self._tops[s] + min(anchor.offset, self.header_height)
        row = min(anchor.local_index, self.sections[s].count - 1) // self.columns
        offset = min(anchor.offset, self.row_pitch - 1)
        return self._tops[s] + self.header_height + row * self.row_pitch + offset


# Justified layout ----------------------------------------------------------------------

DayKey = tuple[int, int, int] | None  # (year, month, day), or None for "Unknown date"

DEFAULT_ASPECT = 4 / 3  # for a photo whose size is not known
MIN_ASPECT, MAX_ASPECT = 0.5, 2.5  # so a panorama can't take a whole row
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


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
    ) -> None:
        if row_height <= 0 or gap < 0 or month_header_height < 0 or day_header_height < 0:
            raise ValueError("row_height must be positive, other sizes >= 0")
        _check_day_order(days)
        self.row_height = row_height
        self.gap = gap
        self.month_header_height = month_header_height
        self.day_header_height = day_header_height
        self.day_keys: list[DayKey] = [key for key, _ in days]
        self._day_first = [0, *accumulate(count for _, count in days)]  # plus an end
        self.count = self._day_first[-1]
        # _prefix[i]: the width of photos 0..i-1 at row_height, each followed by a gap. A
        # flat array keeps 100,000 photos at 800 kB, and rows are found by bisecting it.
        # The clamp is inline: a function call per photo doubles the build time.
        lo, hi = MIN_ASPECT, MAX_ASPECT
        widths = (
            (DEFAULT_ASPECT if a is None else lo if a < lo else hi if a > hi else a) * row_height
            + gap
            for a in aspects
        )
        self._prefix = array("d", accumulate(widths, initial=0.0))
        if len(self._prefix) != self.count + 1:
            raise ValueError(f"{len(self._prefix) - 1} aspects for {self.count} photos")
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
        self.reflow(width)

    @classmethod
    def estimated(
        cls,
        days: Sequence[tuple[DayKey, int]],
        first_aspects: Sequence[float | None],
        width: int,
        row_height: int,
        **sizes: int,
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
        return cls(days, chain(first_aspects, repeated), width, row_height, **sizes)

    def reflow(self, width: int) -> None:
        """Recompute rows and headers for a new viewport width: one ``bisect`` over the
        prefix sums per row, so O(rows log items) rather than a pass over every photo."""
        self.width = width
        self.left = gap = self.gap
        target, prefix = self.row_height, self._prefix
        room = max(1, width - 2 * gap)  # the width a full row spans
        reach = room + gap  # a full row's prefix-sum span: its photos and their gaps

        def fit(n: int, span: float) -> float:
            """The height at which n photos spanning ``span`` of the prefix sums fill the
            row. Local names, because this runs once or twice per row on every resize."""
            return (reach - n * gap) * target / (span - n * gap)

        row_first: list[int] = []
        row_top: list[int] = []
        row_h: list[float] = []
        day_top: list[int] = []
        day_first_row: list[int] = []
        month_top: list[int] = []
        month_first_day = self._month_first_day
        y = 0
        for d, key in enumerate(self.day_keys):
            if month_first_day[len(month_top)] == d:
                month_top.append(y)
                y += self.month_header_height
            day_top.append(y)
            if key is not None:
                y += self.day_header_height
            day_first_row.append(len(row_first))
            start, end = self._day_first[d], self._day_first[d + 1]
            while start < end:
                base = prefix[start]
                stop = bisect_left(prefix, base + reach, start + 1, end + 1)
                if stop > end:  # the day's last row, not full
                    stop, h = end, float(target)
                else:
                    n = stop - start
                    h = fit(n, prefix[stop] - base)
                    if n > 1:
                        taller = fit(n - 1, prefix[stop - 1] - base)
                        if taller - target < target - h:
                            stop, h = stop - 1, taller
                row_first.append(start)
                row_top.append(y)
                row_h.append(h)
                y += round(h) + gap
                start = stop
        row_first.append(self.count)
        self._row_first, self._row_top, self._row_h = row_first, row_top, row_h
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
        gap, prefix = self.gap, self._prefix
        start = self._row_first[row]
        h = self._row_h[row]
        scale = h / self.row_height
        before = index - start  # photos to the left, each followed by a gap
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
                rect = Rect(0, y, self.width, month_h)
                yield Header("month", month_label(self.month_keys[m]), rect)
            first_day = max(self._month_first_day[m], bisect_right(self._day_top, top) - 1)
            for d in range(first_day, self._month_first_day[m + 1]):
                y = self._day_top[d]
                if y >= bottom:
                    return
                key = self.day_keys[d]
                if key is not None and day_h and y + day_h > top:
                    yield Header("day", day_label(key), Rect(0, y, self.width, day_h))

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
