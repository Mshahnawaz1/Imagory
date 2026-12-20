"""The grid's rows and its day and month counts, unfiltered and filtered."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import starmap
from typing import NamedTuple

from imagory.db.photos import EFFECTIVE_FAVORITE
from imagory.media import VIDEO_FORMAT
from imagory.places import place_name


class GridPhoto(NamedTuple):
    # A NamedTuple, not a dataclass: building 100,000 of them must stay fast.
    photo_id: int
    source_id: int
    relative_path: str
    width: int | None
    height: int | None
    format: str | None
    taken_at_local: str | None
    date_source: str | None
    content_hash: str | None = None  # thumbnail key; None for a row stored without one
    file_id: int | None = None  # a specific copy in the Duplicates view
    first_indexed_at: str | None = None  # populated only in Recently Added

    @property
    def grid_date(self) -> str | None:
        """The date used to order and group the row in its current view."""
        return self.first_indexed_at or self.taken_at_local

    @property
    def grid_key(self) -> int:
        """Copy rows use negative keys so their auto-assigned IDs don't collide with photo IDs."""
        return self.photo_id if self.file_id is None else -self.file_id


class MediaCounts(NamedTuple):
    total: int
    videos: int


@dataclass(frozen=True)
class PlaceCollection:
    name: str
    photo_count: int
    cover: GridPhoto


def grid_exceeds(conn: sqlite3.Connection, size: int) -> bool:
    """Use the catalog size to decide whether filtering should run off the UI thread."""
    return conn.execute("SELECT 1 FROM photos LIMIT 1 OFFSET ?", (size,)).fetchone() is not None


def grid_photos(
    conn: sqlite3.Connection, limit: int | None = None, offset: int = 0
) -> list[GridPhoto]:
    """Visible photos of all sources, newest first, ties broken by relative path, then
    source. Missing files are hidden.

    ``limit`` and ``offset`` let the grid show its first screen before loading the rest.
    """
    cur = conn.cursor()
    cur.row_factory = None  # plain tuples are much cheaper than sqlite3.Row here
    cur.execute(
        "SELECT p.id, f.source_id, f.relative_path, p.width, p.height, p.format, "
        # CROSS JOIN makes SQLite walk photos in taken_at_local order, so a LIMIT stops early.
        "p.taken_at_local, p.date_source, p.content_hash FROM photos p CROSS JOIN files f "
        "ON f.id = p.primary_file_id WHERE f.status = 'ok' "
        "ORDER BY p.taken_at_local DESC, f.relative_path, f.source_id LIMIT ? OFFSET ?",
        (-1 if limit is None else limit, offset),
    )
    return list(starmap(GridPhoto, cur))


def day_counts(conn: sqlite3.Connection) -> list[tuple[str | None, int]]:
    """Photos per day over exactly the rows of :func:`grid_photos`, in grid order:
    ``("YYYY-MM-DD", count)`` newest first, then ``(None, count)`` for "Unknown date" when
    there are photos without a date. Feeds the grid's day and month headers (PRD §8.6).

    Counts all photos per day with seeks on the ``taken_at_local`` index (one range per
    day, no table rows read), then subtracts the photos the grid hides: those without a
    primary file or whose primary file is missing. Grouping the joined rows instead takes
    several times as long at 100,000 photos.
    """
    cur = conn.cursor()
    cur.row_factory = None
    # Walk the days newest first: each step seeks to the latest date before the day just
    # counted. '~' sorts after every character of an ISO date.
    cur.execute(
        """
        WITH RECURSIVE d(day) AS (
            SELECT substr(MAX(taken_at_local), 1, 10) FROM photos
            UNION ALL
            SELECT (SELECT substr(MAX(taken_at_local), 1, 10) FROM photos
                    WHERE taken_at_local < d.day)
            FROM d WHERE d.day IS NOT NULL
        )
        SELECT day, (SELECT COUNT(*) FROM photos
                     WHERE taken_at_local >= day AND taken_at_local < day || '~')
        FROM d WHERE day IS NOT NULL
        UNION ALL
        SELECT NULL, COUNT(*) FROM photos WHERE taken_at_local IS NULL
        """
    )
    counts = cur.fetchall()
    # Hidden photos, by index too: few in a healthy library (the files of an unplugged
    # drive are not marked missing).
    cur.execute(
        "SELECT substr(taken_at_local, 1, 10), COUNT(*) FROM photos "
        "WHERE primary_file_id IS NULL GROUP BY 1 "
        "UNION ALL "
        "SELECT substr(p.taken_at_local, 1, 10), COUNT(*) FROM files f "
        "CROSS JOIN photos p ON p.primary_file_id = f.id "
        "WHERE f.source_id IN (SELECT id FROM sources) AND f.status = 'missing' GROUP BY 1"
    )
    hidden: dict[str | None, int] = {}
    for day, n in cur:
        hidden[day] = hidden.get(day, 0) + n
    result = [(day, n - hidden.get(day, 0)) for day, n in counts]
    return [(day, n) for day, n in result if n > 0]


def _months_of(days: list[tuple[str | None, int]]) -> list[tuple[str | None, int]]:
    """Day counts (in grid order) added up per month: ``("YYYY-MM", count)``."""
    months: dict[str | None, int] = {}
    for day, n in days:
        month = day[:7] if day else None
        months[month] = months.get(month, 0) + n
    return list(months.items())


def month_counts(conn: sqlite3.Connection) -> list[tuple[str | None, int]]:
    """Like :func:`day_counts`, per month: ``("YYYY-MM", count)`` newest first, then
    ``(None, count)``."""
    return _months_of(day_counts(conn))


def grid_photos_for_files(conn: sqlite3.Connection, file_ids: list[int]) -> list[GridPhoto]:
    """Grid rows for specific files, e.g. the ones a scan batch just added (unordered)."""
    if not file_ids:
        return []
    cur = conn.cursor()
    cur.row_factory = None
    placeholders = ",".join("?" * len(file_ids))
    cur.execute(
        "SELECT p.id, f.source_id, f.relative_path, p.width, p.height, p.format, "
        "p.taken_at_local, p.date_source, p.content_hash FROM photos p "
        "JOIN files f ON f.id = p.primary_file_id "
        f"WHERE f.id IN ({placeholders}) AND f.status = 'ok'",
        file_ids,
    )
    return list(starmap(GridPhoto, cur))


# --- search and filters -----------------------------------------------------------------


@dataclass(frozen=True)
class PhotoFilter:
    """What the grid shows. ``PhotoFilter()`` means no filter: the rows of ``grid_photos``.

    All fields combine with AND. The file-level fields (``text``, ``source_ids``,
    ``folder``) must all be satisfied by the *same* file of a photo. In the Duplicates
    view, these fields match the exact copy shown.
    """

    text: str = ""  # each word matches the path or metadata (person, caption, place)
    date_from: str | None = None  # inclusive local date, "YYYY-MM-DD"
    date_to: str | None = None  # inclusive local date, "YYYY-MM-DD"
    source_ids: frozenset[int] = frozenset()  # empty = all sources
    folder: tuple[int, str] | None = None  # (source id, folder prefix with "/" separators)
    has_duplicates: bool = False  # show individual copies with the requested availability
    missing: bool = False  # show only photos whose files are all missing
    album_id: int | None = None  # only photos in this album
    person_ids: frozenset[int] = frozenset()  # only photos with every one of these people
    videos_only: bool = False
    favorites_only: bool = False
    place: str | None = None  # scope of an open Places collection
    place_names: frozenset[str] = frozenset()  # any of these selected place filters
    added_since: str | None = None  # UTC cutoff for the first indexed copy

    @property
    def is_empty(self) -> bool:
        return self == PhotoFilter()


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _next_day(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


# The row file of a photo: its primary file, or any file if the primary is unset.
_ROW_FILE = (
    "f.id = COALESCE(p.primary_file_id, (SELECT MIN(m.id) FROM files m WHERE m.photo_id = p.id))"
)
_FIRST_INDEXED = "(SELECT MIN(a.first_seen_at) FROM files a WHERE a.photo_id = p.id)"
_IMAGE_WITH_GPS = "p.format IS NOT ? AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL"
_PLACE_NAME = "imagory_place(p.latitude, p.longitude)"


def _register_place_lookup(conn: sqlite3.Connection) -> None:
    conn.create_function("imagory_place", 2, place_name, deterministic=True)


def _filter_sql(
    conn: sqlite3.Connection, f: PhotoFilter, ordered: bool = False
) -> tuple[str, list]:
    """The ``FROM ... WHERE ...`` part shared by the filtered queries, and its parameters.

    CROSS JOIN makes SQLite walk photos in ``taken_at_local`` order, so a LIMIT can stop early.
    A photo is missing when no copy is ``ok``; it is shown by default unless missing, and
    ``missing=True`` flips that. File-level filters are one uncorrelated IN subquery over
    ``files``, so that a single copy has to satisfy them all (and be ``ok``, unless showing
    missing photos).
    """
    where: list[str] = []
    params: list = []

    copy = "f" if f.has_duplicates else "c"
    file_conds: list[str] = []
    file_params: list = []
    if f.source_ids:
        ids = sorted(f.source_ids)
        file_conds.append(f"{copy}.source_id IN ({','.join('?' * len(ids))})")
        file_params.extend(ids)
    if f.folder is not None:
        source_id, prefix = f.folder
        prefix = prefix.replace("\\", "/").strip("/")
        file_conds.append(f"{copy}.source_id = ?")
        file_params.append(source_id)
        if prefix:
            file_conds.append(f"{copy}.relative_path LIKE ? ESCAPE '\\'")
            file_params.append(_like_escape(prefix) + "/%")
    words = f.text.split()
    if words or f.place is not None or f.place_names:
        _register_place_lookup(conn)
    for word in words:
        file_conds.append(
            f"({copy}.relative_path LIKE ? ESCAPE '\\' "
            "OR EXISTS (SELECT 1 FROM photo_people tp JOIN people tn ON tn.id = tp.person_id "
            f"WHERE tp.photo_id = {copy}.photo_id AND tn.hidden = 0 "
            "AND tn.name LIKE ? ESCAPE '\\') "
            f"OR EXISTS (SELECT 1 FROM photos td WHERE td.id = {copy}.photo_id "
            "AND (td.description LIKE ? ESCAPE '\\' "
            "OR imagory_place(td.latitude, td.longitude) LIKE ? ESCAPE '\\')))"
        )
        like = f"%{_like_escape(word)}%"
        file_params.extend((like, like, like, like))
    if f.has_duplicates:
        where.extend(file_conds)
        params.extend(file_params)
        where.append(
            "f.status = ? AND EXISTS (SELECT 1 FROM files d WHERE d.photo_id = p.id "
            "AND d.status = f.status AND d.id <> f.id)"
        )
        params.append("missing" if f.missing else "ok")
    elif file_conds:
        if not f.missing:
            file_conds.append("c.status = 'ok'")
        where.append(f"p.id IN (SELECT c.photo_id FROM files c WHERE {' AND '.join(file_conds)})")
        params.extend(file_params)

    if f.missing:
        where.append(
            "NOT EXISTS (SELECT 1 FROM files k WHERE k.photo_id = p.id AND k.status = 'ok')"
        )
    elif not f.has_duplicates and not file_conds:
        where.append("EXISTS (SELECT 1 FROM files k WHERE k.photo_id = p.id AND k.status = 'ok')")

    if f.date_from:
        where.append("p.taken_at_local >= ?")
        params.append(date.fromisoformat(f.date_from).isoformat())
    if f.date_to:
        where.append("p.taken_at_local < ?")
        params.append(_next_day(f.date_to))
    if f.album_id is not None:
        where.append(
            "EXISTS (SELECT 1 FROM album_photos ap WHERE ap.album_id = ? AND ap.photo_id = p.id)"
        )
        params.append(f.album_id)
    for person_id in sorted(f.person_ids):
        where.append(
            "EXISTS (SELECT 1 FROM photo_people pq WHERE pq.person_id = ? AND pq.photo_id = p.id)"
        )
        params.append(person_id)
    if f.videos_only:
        where.append("p.format = ?")
        params.append(VIDEO_FORMAT)
    if f.favorites_only:
        where.append(f"{EFFECTIVE_FAVORITE} = 1")
    if f.place is not None or f.place_names:
        places = f.place_names
        if f.place is not None:
            scope = frozenset({f.place})
            places = places & scope if places else scope
        if places:
            placeholders = ",".join("?" * len(places))
            where.append(f"{_IMAGE_WITH_GPS} AND {_PLACE_NAME} IN ({placeholders})")
            params.extend((VIDEO_FORMAT, *sorted(places)))
        else:
            where.append("0")  # the selected places exclude the open collection
    if f.added_since:
        where.append(f"{_FIRST_INDEXED} >= ?")
        params.append(f.added_since)

    # With EXISTS in the WHERE clause the planner stops using the date index and sorts
    # everything; ``ordered`` pins it so a LIMIT stops early (counts do better without it).
    index = " INDEXED BY idx_photos_taken_at_local" if ordered else ""
    row_file = "f.photo_id = p.id" if f.has_duplicates else _ROW_FILE
    sql = f"FROM photos p{index} CROSS JOIN files f ON {row_file}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    return sql, params


def filtered_grid_photos(
    conn: sqlite3.Connection, f: PhotoFilter, limit: int | None = None, offset: int = 0
) -> list[GridPhoto]:
    """Filtered grid rows. Duplicates stay adjacent, with the primary copy first."""
    sql, params = _filter_sql(conn, f, ordered=not f.added_since)
    cur = conn.cursor()
    cur.row_factory = None
    extra_columns = ", f.id" if f.has_duplicates else ""
    date_order = "p.taken_at_local"
    if f.added_since:
        extra_columns = extra_columns or ", NULL"
        extra_columns += f", {_FIRST_INDEXED} AS first_indexed_at"
        date_order = "first_indexed_at"
    group_order = "p.id, (f.id IS p.primary_file_id) DESC, " if f.has_duplicates else ""
    cur.execute(
        "SELECT p.id, f.source_id, f.relative_path, p.width, p.height, p.format, "
        f"p.taken_at_local, p.date_source, p.content_hash{extra_columns} {sql} "
        f"ORDER BY {date_order} DESC, {group_order}f.relative_path, f.source_id "
        "LIMIT ? OFFSET ?",
        [*params, -1 if limit is None else limit, offset],
    )
    return list(starmap(GridPhoto, cur))


def filtered_day_counts(conn: sqlite3.Connection, f: PhotoFilter) -> list[tuple[str | None, int]]:
    """``("YYYY-MM-DD", n)`` newest first, then ``(None, n)`` for unknown dates if any."""
    sql, params = _filter_sql(conn, f)
    date_column = _FIRST_INDEXED if f.added_since else "p.taken_at_local"
    rows = conn.execute(
        f"SELECT substr({date_column}, 1, 10) AS d, COUNT(*) {sql} GROUP BY d", params
    ).fetchall()
    dated = sorted(((d, n) for d, n in rows if d is not None), reverse=True)
    unknown = sum(n for d, n in rows if d is None)
    return [*dated, (None, unknown)] if unknown else dated


def filtered_month_counts(conn: sqlite3.Connection, f: PhotoFilter) -> list[tuple[str | None, int]]:
    """``("YYYY-MM", n)`` newest first, then ``(None, n)`` for unknown dates if any."""
    return _months_of(filtered_day_counts(conn, f))


def grid_media_counts(conn: sqlite3.Connection, f: PhotoFilter) -> MediaCounts:
    """Count the rows of a view by media type, without grouping them by date."""
    if f.is_empty:
        sql = "FROM photos p JOIN files f ON f.id = p.primary_file_id WHERE f.status = 'ok'"
        params = []
    else:
        sql, params = _filter_sql(conn, f)
    total, videos = conn.execute(
        f"SELECT COUNT(*), COUNT(CASE WHEN p.format = ? THEN 1 END) {sql}",
        [VIDEO_FORMAT, *params],
    ).fetchone()
    return MediaCounts(total, videos)


def sidebar_collection_counts(conn: sqlite3.Connection, added_since: str) -> tuple[int, int, int]:
    """Library-wide counts of favourites, recent items, and duplicate copies."""
    row = conn.execute(
        "WITH copies AS ("
        " SELECT photo_id, MIN(first_seen_at) AS first_seen, "
        " COUNT(CASE WHEN status = 'ok' THEN 1 END) AS available"
        " FROM files GROUP BY photo_id"
        ") "
        f"SELECT COUNT(CASE WHEN {EFFECTIVE_FAVORITE} = 1 THEN 1 END), "
        "COUNT(CASE WHEN c.first_seen >= ? THEN 1 END), "
        "COALESCE(SUM(CASE WHEN c.available > 1 THEN c.available END), 0) "
        "FROM copies c JOIN photos p ON p.id = c.photo_id WHERE c.available > 0",
        (added_since,),
    ).fetchone()
    return row[0], row[1], row[2]


def person_photo_covers(conn: sqlite3.Connection) -> dict[int, GridPhoto]:
    """The first visible grid photo for each person, fetched together."""
    cur = conn.cursor()
    cur.row_factory = None
    cur.execute(
        "WITH members AS (SELECT DISTINCT person_id, photo_id FROM photo_people), "
        "ranked AS (SELECT m.person_id, p.id, f.source_id, f.relative_path, p.width, p.height, "
        "p.format, p.taken_at_local, p.date_source, p.content_hash, "
        "ROW_NUMBER() OVER (PARTITION BY m.person_id "
        "ORDER BY p.taken_at_local DESC, f.relative_path, f.source_id) AS rank "
        "FROM members m JOIN photos p ON p.id = m.photo_id "
        f"JOIN files f ON {_ROW_FILE} "
        "WHERE EXISTS (SELECT 1 FROM files k WHERE k.photo_id = p.id AND k.status = 'ok')) "
        "SELECT person_id, id, source_id, relative_path, width, height, format, taken_at_local, "
        "date_source, content_hash FROM ranked WHERE rank = 1"
    )
    return {person_id: GridPhoto(*photo) for person_id, *photo in cur}


def place_collections(conn: sqlite3.Connection) -> list[PlaceCollection]:
    """Each matched place, its visible photo count, and its newest photo as the cover."""
    _register_place_lookup(conn)
    cur = conn.cursor()
    cur.row_factory = None
    cur.execute(
        "WITH located AS MATERIALIZED ("
        f"SELECT {_PLACE_NAME} AS place, p.id, f.source_id, f.relative_path, "
        "p.width, p.height, p.format, p.taken_at_local, p.date_source, p.content_hash "
        "FROM photos p JOIN files f ON f.id = p.primary_file_id "
        f"WHERE f.status = 'ok' AND {_IMAGE_WITH_GPS}"
        "), ranked AS ("
        "SELECT *, COUNT(*) OVER (PARTITION BY place) AS photo_count, "
        "ROW_NUMBER() OVER (PARTITION BY place "
        "ORDER BY taken_at_local DESC, relative_path, source_id) AS rank "
        "FROM located WHERE place IS NOT NULL"
        ") SELECT place, photo_count, id, source_id, relative_path, width, height, format, "
        "taken_at_local, date_source, content_hash "
        "FROM ranked WHERE rank = 1 ORDER BY place COLLATE NOCASE",
        (VIDEO_FORMAT,),
    )
    return [PlaceCollection(name, count, GridPhoto(*cover)) for name, count, *cover in cur]


def folder_paths(conn: sqlite3.Connection, source_id: int) -> list[str]:
    """Every folder of a source that holds files, plus their ancestors, without a trailing
    slash and sorted case-insensitively. The source root itself ("") is not listed."""
    # rtrim(path, path-without-slashes) strips the file name, leaving "a/b/".
    rows = conn.execute(
        "SELECT DISTINCT rtrim(relative_path, replace(relative_path, '/', '')) "
        "FROM files WHERE source_id = ?",
        (source_id,),
    )
    folders: set[str] = set()
    for (directory,) in rows:
        parts = directory.rstrip("/").split("/") if directory else []
        for i in range(1, len(parts) + 1):
            folders.add("/".join(parts[:i]))
    return sorted(folders, key=str.casefold)
