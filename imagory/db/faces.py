"""Faces found in photos, which photos each model has looked at, and face runs
(docs/face-recognition.md, "Migration 8").

A photo is looked at once per model: its ``face_scans`` row says so, which is all a run
needs to resume. Faces belong to the photo (its content hash), so they survive moves,
renames and rescans, and go with the photo by cascade.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from imagory.db.connection import utc_now
from imagory.db.sources import list_sources
from imagory.media import VIDEO_FORMAT

if TYPE_CHECKING:
    from imagory.faces import protocol


@dataclass(frozen=True)
class FaceWork:
    photo_id: int
    path: Path  # the photo's primary file, absolute
    content_hash: str


@dataclass(frozen=True)
class FaceCounts:
    photos: int  # all eligible images with an ok file
    done: int
    errors: int
    faces: int


# Photos the grid shows: their primary file is ok (it is only missing when all files are).
# CROSS JOIN keeps photos as the outer loop, so the work list walks photo ids in order.
_VISIBLE_PHOTOS = "photos p CROSS JOIN files f ON f.id = p.primary_file_id"
_ELIGIBLE_IMAGE = f"p.format IS NOT '{VIDEO_FORMAT}'"
_FACE_COUNTS = (
    "COUNT(*), COUNT(fs.photo_id) FILTER (WHERE fs.status = 'ok'), "
    "COUNT(fs.photo_id) FILTER (WHERE fs.status = 'error'), COALESCE(SUM(fs.face_count), 0)"
)
_FACE_SCAN_JOIN = (
    f"FROM {_VISIBLE_PHOTOS} "
    "LEFT JOIN face_scans fs ON fs.photo_id = p.id AND fs.model_id = ?1 "
    f"WHERE f.status = 'ok' AND {_ELIGIBLE_IMAGE}"
)


def face_work(
    conn: sqlite3.Connection,
    model_id: str,
    limit: int,
    after_id: int = 0,
    source_id: int | None = None,
) -> list[FaceWork]:
    """Up to ``limit`` photos, by photo id and after ``after_id``, with an ok primary file on
    a source whose folder is reachable now, that ``model_id`` has not looked at yet. With a
    ``source_id``, only that source's photos.

    A run passes the last photo id it was given, so it can queue a batch before the previous
    one is saved and each call reads only its batch; a new run starts from 0.
    """
    online = [
        s.id for s in list_sources(conn) if Path(s.root_path).is_dir() and source_id in (None, s.id)
    ]
    if not online:
        return []
    placeholders = ",".join("?" * len(online))
    rows = conn.execute(
        f"SELECT p.id, s.root_path, f.relative_path, p.content_hash FROM {_VISIBLE_PHOTOS} "
        "CROSS JOIN sources s ON s.id = f.source_id "
        f"WHERE p.id > ? AND f.status = 'ok' AND f.source_id IN ({placeholders}) "
        f"AND {_ELIGIBLE_IMAGE} AND p.content_hash IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM face_scans fs "
        "WHERE fs.photo_id = p.id AND fs.model_id = ?) ORDER BY p.id LIMIT ?",
        (after_id, *online, model_id, limit),
    )
    return [FaceWork(r[0], Path(r[1]).joinpath(*r[2].split("/")), r[3]) for r in rows]


def save_detected(
    conn: sqlite3.Connection, model_id: str, items: Sequence[protocol.DetectedItem]
) -> None:
    """Replace each item's photo's faces and ``face_scans`` row for the model: 'ok' with the
    face count, or 'error' with the message and no faces. Photos deleted since the batch
    was sent are skipped. The caller commits (one transaction per batch)."""
    now = utc_now()
    saved = []
    for item in items:
        if not conn.execute("SELECT 1 FROM photos WHERE id = ?", (item.photo_id,)).fetchone():
            continue
        saved.append(item.photo_id)
        conn.execute(
            "DELETE FROM faces WHERE photo_id = ? AND model_id = ?", (item.photo_id, model_id)
        )
        faces = () if item.error is not None else item.faces
        conn.executemany(
            "INSERT INTO faces (photo_id, model_id, box_x, box_y, box_w, box_h, landmarks, "
            "score, quality, embedding, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    item.photo_id,
                    model_id,
                    *face.box,
                    json.dumps(list(face.landmarks)),
                    face.score,
                    face.quality,
                    face.embedding,
                    now,
                )
                for face in faces
            ],
        )
        conn.execute(
            "INSERT OR REPLACE INTO face_scans "
            "(photo_id, model_id, status, face_count, error, scanned_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                item.photo_id,
                model_id,
                "ok" if item.error is None else "error",
                len(faces),
                item.error,
                now,
            ),
        )
    sync_face_links(conn, saved)


def sync_face_links(conn: sqlite3.Connection, photo_ids: Iterable[int]) -> None:
    """Make the photos' ``face`` links match their faces: a photo is linked to a person
    exactly when a face on it (of any model) has that person and the user has not removed
    that person from the photo."""
    rows = [(photo_id,) for photo_id in dict.fromkeys(photo_ids)]
    conn.executemany(
        "DELETE FROM photo_people WHERE photo_id = ?1 AND origin = 'face' AND (NOT EXISTS "
        "(SELECT 1 FROM faces fa WHERE fa.photo_id = ?1 AND fa.person_id = photo_people.person_id)"
        " OR EXISTS (SELECT 1 FROM photo_people_removed r WHERE r.photo_id = ?1 "
        "AND r.person_id = photo_people.person_id))",
        rows,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO photo_people (photo_id, person_id, origin) "
        "SELECT DISTINCT ?1, fa.person_id, 'face' FROM faces fa WHERE fa.photo_id = ?1 "
        "AND fa.person_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM photo_people_removed r "
        "WHERE r.photo_id = ?1 AND r.person_id = fa.person_id)",
        rows,
    )


def clear_face_errors(conn: sqlite3.Connection, model_id: str, source_id: int | None = None) -> int:
    """Forget the model's failed photos (of one source, if given) so the next run tries them
    again (Retry failed). Returns how many."""
    return conn.execute(
        "DELETE FROM face_scans WHERE model_id = ?1 AND status = 'error' AND (?2 IS NULL OR "
        f"photo_id IN (SELECT p.id FROM {_VISIBLE_PHOTOS} WHERE f.source_id = ?2))",
        (model_id, source_id),
    ).rowcount


def face_counts(
    conn: sqlite3.Connection, model_id: str, source_id: int | None = None
) -> FaceCounts:
    """Progress of the model over the photos with an ok file (of one source, if given)."""
    row = conn.execute(
        f"SELECT {_FACE_COUNTS} {_FACE_SCAN_JOIN} AND (?2 IS NULL OR f.source_id = ?2)",
        (model_id, source_id),
    ).fetchone()
    return FaceCounts(*row)


def face_counts_by_source(conn: sqlite3.Connection, model_id: str) -> dict[int, FaceCounts]:
    """Progress for each source with photos eligible for detection."""
    rows = conn.execute(
        f"SELECT f.source_id, {_FACE_COUNTS} {_FACE_SCAN_JOIN} GROUP BY f.source_id",
        (model_id,),
    )
    return {source_id: FaceCounts(*counts) for source_id, *counts in rows}


def start_face_run(conn: sqlite3.Connection, model_id: str, kind: str) -> int:
    """Record a face run ('detect' or 'group') as running and return its id."""
    return conn.execute(
        "INSERT INTO face_runs (model_id, kind, started_at, status) VALUES (?, ?, ?, 'running')",
        (model_id, kind, utc_now()),
    ).lastrowid


def finish_face_run(
    conn: sqlite3.Connection, run_id: int, status: str, photos: int, faces: int, errors: int
) -> None:
    conn.execute(
        "UPDATE face_runs SET finished_at = ?, status = ?, photos = ?, faces = ?, errors = ? "
        "WHERE id = ?",
        (utc_now(), status, photos, faces, errors, run_id),
    )


_FACE_TABLES = (
    "face_rejections",
    "group_rejections",
    "faces",
    "face_groups",
    "face_scans",
    "face_runs",
)


def face_only_people(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    """The people only faces gave photos to: (id, name), sorted by name. Delete all face data
    deletes them. A person is kept if anything else ties them to a photo: a Takeout or
    manual link, a removed link, or a Takeout name (theirs or an alias's)."""
    rows = conn.execute(
        "SELECT id, name FROM people pe WHERE id IN (SELECT person_id FROM photo_people "
        "WHERE origin = 'face' UNION SELECT person_id FROM faces WHERE person_id IS NOT NULL) "
        "AND NOT EXISTS (SELECT 1 FROM photo_people pp WHERE pp.person_id = pe.id "
        "AND pp.origin != 'face') "
        "AND NOT EXISTS (SELECT 1 FROM photo_people_removed r WHERE r.person_id = pe.id) "
        "AND NOT EXISTS (SELECT 1 FROM takeout_names t WHERE t.name = pe.name "
        "OR t.name IN (SELECT name FROM person_aliases a WHERE a.person_id = pe.id))"
    ).fetchall()
    return sorted(((r[0], r[1]) for r in rows), key=lambda r: r[1].casefold())


def delete_all_face_data(conn: sqlite3.Connection) -> list[str]:
    """Delete every face table's rows and the photo links faces made, then the
    :func:`face_only_people`. Returns those people's names, sorted. The caller commits and
    removes ``thumbs/faces/``."""
    deleted = face_only_people(conn)
    conn.execute("DELETE FROM photo_people WHERE origin = 'face'")
    for table in _FACE_TABLES:
        conn.execute(f"DELETE FROM {table}")
    for person_id, _ in deleted:
        # Their old names only ever pointed at them; leaving them would hide those names.
        conn.execute("DELETE FROM person_aliases WHERE person_id = ?", (person_id,))
        conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
    return [name for _, name in deleted]
