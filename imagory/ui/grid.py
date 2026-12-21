"""The database side of the photo grid (PRD §8.6): rows, day counts, and thumbnails.

``PhotoGrid`` (``photo_grid.py``) knows nothing about the database. This module gives it:

- ``PhotoDataSource``, a ``GridDataSource`` over grid rows. The first screen is queried
  directly for a plain library, the rest on a background read-only connection
  (``grid_query.py``). Large filtered views run entirely on that connection. Photos a scan
  commits are inserted in grid order. Rows and day counts come from injected callables,
  so a filtered or album view can reuse it.
- ``PhotoThumbnails``, a thumbnail provider with a size-limited memory cache that loads
  cached thumbnails off the UI thread and regenerates missing ones (they are disposable).
"""

from __future__ import annotations

import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cmp_to_key
from pathlib import Path
from typing import overload

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap

from imagory import db, thumbs
from imagory.db import GridPhoto, Source
from imagory.media import VIDEO_FORMAT
from imagory.ui.grid_layout import DayKey, day_key
from imagory.ui.grid_query import GridQuery
from imagory.ui.photo_grid import CACHE_ITEMS, ICON_SIZE
from imagory.ui.poster_thumbnails import PosterThumbnails
from imagory.ui.video_posters import VideoPoster, VideoPosters

# Rows loaded synchronously: more than a 4K screen of thumbnails holds.
FIRST_PAGE = 500
log = logging.getLogger(__name__)

RowsQuery = Callable[[sqlite3.Connection, int | None, int], list[GridPhoto]]
CountsQuery = Callable[[sqlite3.Connection], list[tuple[str | None, int]]]


@dataclass
class _LoadedView:
    photos: list[GridPhoto]
    ids: set[int]
    day_counts: dict[str | None, int]
    video_count: int
    summary: dict[db.PhotoFilter, db.MediaCounts]


def all_rows(conn: sqlite3.Connection, limit: int | None, offset: int) -> list[GridPhoto]:
    """Default rows: every visible photo (``db.grid_photos``)."""
    return db.grid_photos(conn, limit=limit, offset=offset)


def photo_matches(f: db.PhotoFilter, photo: GridPhoto) -> bool:
    """Whether a photo a scan just added belongs in the view of ``f``.

    Mirrors the text, date, source and folder filters of ``db.filtered_grid_photos`` on the
    row itself. Filters that need the database (duplicates, missing, album) reject the row;
    the reload after the scan settles it (people are linked by the scan thread, so a person
    filter rejects rows too).
    """
    if (
        f.missing
        or f.has_duplicates
        or f.album_id is not None
        or f.person_ids
        or f.favorites_only
        or f.place is not None
        or f.place_names
        or f.added_since
    ):
        return False
    if f.videos_only and photo.format != VIDEO_FORMAT:
        return False
    if f.source_ids and photo.source_id not in f.source_ids:
        return False
    if f.folder is not None:
        source_id, prefix = f.folder
        prefix = prefix.replace("\\", "/").strip("/")
        if photo.source_id != source_id:
            return False
        if prefix and not photo.relative_path.lower().startswith(prefix.lower() + "/"):
            return False
    path = photo.relative_path.lower()
    if any(word.lower() not in path for word in f.text.split()):
        return False
    if f.date_from or f.date_to:
        day = photo.taken_at_local[:10] if photo.taken_at_local else None
        if day is None or (f.date_from and day < f.date_from) or (f.date_to and day > f.date_to):
            return False
    return True


def view_queries(
    f: db.PhotoFilter,
) -> tuple[RowsQuery, CountsQuery, Callable[[GridPhoto], bool] | None]:
    """The rows query, day counts query and scan-row ``accepts`` for the filter ``f``.
    The empty filter uses the plain, faster queries."""
    if f.is_empty:
        return all_rows, db.day_counts, None
    return (
        lambda conn, limit, offset: db.filtered_grid_photos(conn, f, limit, offset),
        lambda conn: db.filtered_day_counts(conn, f),
        lambda photo: photo_matches(f, photo),
    )


def display_name(photo: GridPhoto) -> str:
    return photo.relative_path.rsplit("/", 1)[-1]


def format_date(taken_at_local: str | None) -> str:
    """Date and time to the second; the milliseconds kept for sorting are not shown."""
    return taken_at_local[:19].replace("T", " ") if taken_at_local else "Unknown date"


def sorts_before(a: GridPhoto, b: GridPhoto) -> bool:
    """Grid order by the view's date, newest first and undated last, then by path and source."""
    a_date, b_date = a.grid_date, b.grid_date
    if a_date != b_date:
        if a_date is None:
            return False
        if b_date is None:
            return True
        return a_date > b_date
    # NOCASE in SQLite folds ASCII only; lower() can differ for other letters, and the
    # full reload after the scan settles any difference.
    a_path, b_path = a.relative_path.lower(), b.relative_path.lower()
    if a_path != b_path:
        return a_path < b_path
    return a.source_id < b.source_id


def insertion_index(photos: list[GridPhoto], photo: GridPhoto, lo: int = 0) -> int:
    """Where ``photo`` goes in the grid-ordered ``photos`` (after equal entries), searching
    from ``lo`` on."""
    hi = len(photos)
    while lo < hi:
        mid = (lo + hi) // 2
        if sorts_before(photo, photos[mid]):
            hi = mid
        else:
            lo = mid + 1
    return lo


_grid_order = cmp_to_key(lambda a, b: -1 if sorts_before(a, b) else int(sorts_before(b, a)))


def _day(taken_at_local: str | None) -> str | None:
    """The day a photo is counted under: ``"YYYY-MM-DD"``, or None for no date."""
    return taken_at_local[:10] if taken_at_local else None


def day_counts_of(photos: Iterable[GridPhoto]) -> dict[str | None, int]:
    """Photos per day, counted from the rows themselves."""
    return dict(Counter(_day(p.grid_date) for p in photos))


def aspect(photo: GridPhoto) -> float | None:
    """Width over height as stored (EXIF orientation applied), or None if not known."""
    return photo.width / photo.height if photo.width and photo.height else None


class _PhotoAspects(Sequence[float | None]):
    """Compute aspect ratios only for the range of photos the layout needs."""

    def __init__(self, photos: list[GridPhoto]) -> None:
        self._photos = photos

    def __len__(self) -> int:
        return len(self._photos)

    def __iter__(self) -> Iterator[float | None]:
        return map(aspect, self._photos)

    @overload
    def __getitem__(self, key: int) -> float | None: ...

    @overload
    def __getitem__(self, key: slice) -> list[float | None]: ...

    def __getitem__(self, key: int | slice) -> float | None | list[float | None]:
        if isinstance(key, slice):
            return [aspect(photo) for photo in self._photos[key]]
        return aspect(self._photos[key])


class PhotoDataSource(QObject):
    """Grid rows from the database, for ``PhotoGrid``.

    ``photos`` holds the loaded rows in grid order and is only ever changed in place, so
    the viewer can keep a reference; grid index ``i`` is ``photos[i]`` once loaded.
    Until the background query finishes, items past the first page are unknown (None)
    and the day counts come from ``counts``; afterwards they are counted from the rows.

    ``rows(conn, limit, offset)`` and ``counts(conn)`` must give the same set of photos in
    ``db.grid_photos`` order. ``rows`` also runs on a pool thread with its own read-only
    connection, so it must not touch shared state. ``accepts`` decides whether a photo a
    scan just added belongs in this view (all do by default).
    """

    # The rest of the rows arrived; the day counts may have changed. Carries the indexes
    # of photos a scan added meanwhile that were held back (for PhotoGrid.items_inserted).
    completed = Signal(list)

    def __init__(
        self,
        conn: sqlite3.Connection,
        db_file: Path,
        *,
        rows: RowsQuery = all_rows,
        counts: CountsQuery = db.day_counts,
        accepts: Callable[[GridPhoto], bool] | None = None,
        first_page: int | None = None,
        sources: Mapping[int, Source] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._conn = conn
        self.rows_query = rows
        self.counts_query = counts
        self.accepts = accepts
        self.first_page = first_page
        self.sources = sources
        self.photos: list[GridPhoto] = []
        self._ids: set[int] = set()
        self._index: dict[int, int] | None = {}  # grid key -> index; None until rebuilt
        self._counts: dict[str | None, int] = {}  # "YYYY-MM-DD" (or None) -> photos
        self._pending: dict[int, GridPhoto] = {}  # scan rows past the loaded rows
        self._recount = False
        self._complete = True
        self.loading = False  # waiting for even the first rows of a filtered view
        self.load_failed = False
        self.summary: dict[db.PhotoFilter, db.MediaCounts] = {}
        self._video_count = 0
        self._token = 0
        self._query = GridQuery(db_file, self)
        self._query.loaded.connect(self._on_query_loaded)

    # Loading -----------------------------------------------------------------------

    def load(self) -> None:
        """(Re)read from the database: the first page now, the rest in the background."""
        self.clear()
        page = self.first_page if self.first_page is not None else FIRST_PAGE
        try:
            with db.read_snapshot(self._conn):
                first = self.rows_query(self._conn, page, 0)
                complete = len(first) < page
                counts = None if complete else self.counts_query(self._conn)
        except sqlite3.Error:
            log.exception("Could not load the first page of the photo grid")
            self.load_failed = True
            return
        self._replace(first)
        self._complete = complete
        self._counts = day_counts_of(first) if counts is None else dict(counts)
        if not complete:
            offset, token, query = len(first), self._token, self.rows_query
            self._query.start(lambda conn: query(conn, None, offset), token)

    def load_in_background(self, summary_views: Iterable[db.PhotoFilter]) -> None:
        """Load the rows and filter totals together on the background connection."""
        self.clear()
        self._complete = False
        self.loading = True
        rows_query = self.rows_query
        views = tuple(summary_views)

        def fetch(conn: sqlite3.Connection) -> _LoadedView:
            photos = rows_query(conn, None, 0)
            return _LoadedView(
                photos,
                {p.grid_key for p in photos},
                day_counts_of(photos),
                sum(p.format == VIDEO_FORMAT for p in photos),
                {view: db.grid_media_counts(conn, view) for view in views},
            )

        self._query.start(fetch, self._token)

    def clear(self) -> None:
        """Show nothing, e.g. while a source is removed."""
        self._token += 1
        self._query.cancel()
        self._replace([])
        self._pending.clear()
        self._counts = {}
        self._complete = True
        self._recount = False
        self.loading = False
        self.load_failed = False
        self.summary = {}

    @property
    def complete(self) -> bool:
        return self._complete

    def wait(self) -> None:
        """Block until a background query has finished (shutdown)."""
        self._query.cancel()
        self._query.wait()

    def _replace(self, photos: list[GridPhoto]) -> None:
        # A new list rather than in place: the viewer is rebound once its photo is found.
        self.photos = photos
        self._ids = {p.grid_key for p in photos}
        self._index = None
        self._video_count = sum(p.format == VIDEO_FORMAT for p in photos)

    def _on_query_loaded(self, token: int, result: list[GridPhoto] | _LoadedView | None) -> None:
        if token != self._token:
            return
        self.load_failed = result is None
        if self.loading:
            self.loading = False
            if isinstance(result, _LoadedView):
                self.photos = result.photos
                self._ids = result.ids
                self._index = None
                self._counts = result.day_counts
                self._video_count = result.video_count
                self.summary = result.summary
            self._recount = bool(self._pending)
            self._on_rest(token, [])
        else:
            self._on_rest(token, result if isinstance(result, list) else [])

    def _on_rest(self, token: int, rest: list) -> None:
        if token != self._token:
            return  # reloaded in the meantime
        # A scan may have shown some already, or committed between the two snapshots.
        ids = self._ids
        rest = [p for p in rest if p.grid_key not in ids]
        start = len(self.photos)
        self.photos.extend(rest)  # in place: the viewer may hold this list
        self._ids.update(p.grid_key for p in rest)
        self._video_count += sum(p.format == VIDEO_FORMAT for p in rest)
        if self._index is not None:
            self._index.update((p.grid_key, start + i) for i, p in enumerate(rest))
        pending = sorted(
            (p for p in self._pending.values() if p.grid_key not in self._ids), key=_grid_order
        )
        self._pending.clear()
        self._complete = True
        positions = self._insert_sorted(pending, count=False)
        if self._recount or sum(self._counts.values()) != len(self.photos):
            self._counts = day_counts_of(self.photos)
        self._recount = False
        self.completed.emit(positions)

    # Photos a scan adds ------------------------------------------------------------

    def insert(self, photos: Sequence[GridPhoto]) -> list[int]:
        """Add photos a running scan committed, each at its place in grid order.

        Returns the indexes they now have (ascending, after all insertions), for
        ``PhotoGrid.items_inserted``. Photos already shown are ignored. Before the rest
        of the rows has loaded, photos that sort after the loaded rows wait until it has.
        """
        new = [
            p
            for p in photos
            if p.grid_key not in self._ids
            and p.grid_key not in self._pending
            and (self.accepts is None or self.accepts(p))
        ]
        if not new:
            return []
        if self.loading:
            self._pending.update((p.grid_key, p) for p in new)
            return []
        new.sort(key=_grid_order)
        if not self._complete:
            self._recount = True
            loaded = []
            for p in new:
                if insertion_index(self.photos, p) >= len(self.photos):
                    self._pending[p.grid_key] = p  # its place is not loaded yet
                else:
                    loaded.append(p)
                key = _day(p.grid_date)
                self._counts[key] = self._counts.get(key, 0) + 1
            return self._insert_sorted(loaded, count=False)
        return self._insert_sorted(new)

    def _insert_sorted(self, photos: list[GridPhoto], count: bool = True) -> list[int]:
        """Insert grid-ordered ``photos``; ascending insertion makes each index final."""
        positions = []
        lo = 0
        for p in photos:
            row = insertion_index(self.photos, p, lo)
            self.photos.insert(row, p)  # in place: the viewer holds this list
            self._ids.add(p.grid_key)
            self._video_count += p.format == VIDEO_FORMAT
            positions.append(row)
            lo = row + 1
            if count:
                key = _day(p.grid_date)
                self._counts[key] = self._counts.get(key, 0) + 1
        if positions:
            self._index = None  # indexes after each insertion point moved
        return positions

    # GridDataSource ----------------------------------------------------------------

    def day_counts(self) -> list[tuple[DayKey, int]]:
        dated = sorted((day for day, n in self._counts.items() if day and n), reverse=True)
        counts = [(day_key(day), self._counts[day]) for day in dated]
        if self._counts.get(None):
            counts.append((None, self._counts[None]))
        return counts

    def aspects(self) -> Sequence[float | None]:
        return _PhotoAspects(self.photos)

    def count(self) -> int:
        return sum(self._counts.values())

    def media_counts(self) -> db.MediaCounts | None:
        if not self.complete:
            return None
        return db.MediaCounts(len(self.photos), self._video_count)

    def item(self, index: int) -> GridPhoto | None:
        return self.photos[index] if 0 <= index < len(self.photos) else None

    def tooltip(self, index: int) -> str:
        photo = self.item(index)
        if photo is None:
            return ""
        location = photo.relative_path
        if photo.file_id is not None and self.sources is not None:
            source = self.sources.get(photo.source_id)
            if source is not None:
                location = f"{source.label}\n{Path(source.root_path) / location}"
        kind = "Video\n" if photo.format == VIDEO_FORMAT else ""
        return f"{kind}{location}\n{format_date(photo.taken_at_local)}"

    def accessible_name(self, index: int) -> str:
        photo = self.item(index)
        if photo is None:
            return ""
        kind = "Video" if photo.format == VIDEO_FORMAT else "Photo"
        return f"{kind}, {Path(photo.relative_path).name}"

    def index_of(self, grid_key: int) -> int | None:
        if self._index is None:
            self._index = {p.grid_key: i for i, p in enumerate(self.photos)}
        return self._index.get(grid_key)


def thumbnail_file(thumbs_root: Path, source: Source, photo: GridPhoto) -> Path | None:
    """The cached thumbnail of ``photo``, regenerated from its file if it is missing.

    The grid's only thumbnail lookup, so a change of thumbnail keys (content hash,
    PRD §8.5) changes this one function. Runs on a loader thread; reads the photo only.
    """
    return thumbs.ensure_thumbnail(
        Path(source.root_path), thumbs_root, photo.relative_path, photo.content_hash
    )


def load_thumbnail(path: Path, height: int) -> QImage:
    """Decode a cached thumbnail at no more than ``height`` pixels high, almost entirely
    in C++. Rows have one height and any width, so the height decides the size.

    Qt releases the GIL while reading, so loader threads barely stall the UI thread.
    """
    reader = QImageReader(str(path))
    original = reader.size()
    if original.isValid() and original.height() > height:
        width = max(1, round(original.width() * height / original.height()))
        reader.setScaledSize(QSize(width, height))
    image = reader.read()
    if image.isNull():
        return image
    # RGB32 is the raster engine's native format, so painting needs no conversion.
    return image.convertToFormat(QImage.Format.Format_RGB32)


class PhotoThumbnails(PosterThumbnails):
    """Thumbnails of ``GridPhoto`` items, cached in memory by grid key, decoded at
    ``icon_size`` (or the grid's row height) high.

    ``sources`` maps source ids to sources and is read on the UI thread only, when a
    load is queued; the loader thread gets the source it needs with the task.
    """

    def __init__(
        self,
        thumbs_root: Path,
        sources: Mapping[int, Source],
        *,
        device_pixel_ratio: float = 1.0,
        icon_size: int = ICON_SIZE,
        cache_items: int | None = None,
        posters: VideoPosters | None = None,
        parent: QObject | None = None,
    ) -> None:
        self.thumbs_root = thumbs_root
        self.pixel_size = round(icon_size * device_pixel_ratio)
        super().__init__(
            self._load_item,
            _grid_key,
            lambda path: load_thumbnail(path, self.pixel_size),
            device_pixel_ratio=device_pixel_ratio,
            cache_items=CACHE_ITEMS if cache_items is None else cache_items,
            cache_bytes=96 * 1024 * 1024,
            posters=posters,
            parent=parent,
        )
        self._sources = sources

    def set_height(self, height: int) -> None:
        pixel_size = round(height * self.device_pixel_ratio)
        if pixel_size != self.pixel_size:
            self.pixel_size = pixel_size
            self.reset()

    def thumbnail(self, index: int, item: object) -> QPixmap | None:
        if not isinstance(item, GridPhoto):
            return None  # not loaded yet
        source = self._sources.get(item.source_id)
        if source is None:
            return None  # its source is being removed
        if item.format == VIDEO_FORMAT:
            return self.video_thumbnail(index, (item, source))
        return super().thumbnail(index, (item, source))

    def is_video(self, item: object) -> bool:
        return isinstance(item, GridPhoto) and item.format == VIDEO_FORMAT

    def _load_item(self, item: object) -> QImage | VideoPoster:
        photo, source = item  # type: ignore[misc]
        if photo.format == VIDEO_FORMAT:
            original = Path(source.root_path).joinpath(*photo.relative_path.split("/"))
            return self.load_video(original, self.thumbs_root, photo.content_hash)
        path = thumbnail_file(self.thumbs_root, source, photo)
        return load_thumbnail(path, self.pixel_size) if path else QImage()


def _grid_key(item: object) -> int:
    return item[0].grid_key  # type: ignore[index]
