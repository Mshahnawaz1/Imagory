"""Small queries the tests use to check database state, and helpers that make faces and
run group steps."""

from __future__ import annotations

import sqlite3
import struct

from imagory import db
from imagory.faces.assign import plan_grouping
from imagory.faces.protocol import Clustered, DetectedItem, Face, FaceVector


def album_ids_of(conn: sqlite3.Connection, photo_id: int) -> list[int]:
    """Ids of the albums containing a photo, in id order."""
    rows = conn.execute(
        "SELECT album_id FROM album_photos WHERE photo_id = ? ORDER BY album_id", (photo_id,)
    )
    return [r[0] for r in rows]


def album_photos(conn: sqlite3.Connection, album_id: int, **kw) -> list[db.GridPhoto]:
    """The grid rows the album view shows."""
    return db.filtered_grid_photos(conn, db.PhotoFilter(album_id=album_id), **kw)


def count(conn: sqlite3.Connection, f: db.PhotoFilter) -> int:
    """How many photos the grid shows for a filter."""
    return len(db.filtered_grid_photos(conn, f))


# --- faces --------------------------------------------------------------------------------

FACE_MODEL = "yunet-2023mar+sface-2021dec"


def embedding(*values: float) -> bytes:
    """A float16 little-endian embedding (not normalised: the database never reads it)."""
    return struct.pack(f"<{len(values)}e", *values)


def add_face_photo(
    conn: sqlite3.Connection,
    *faces: tuple[bytes, float],
    model_id: str = FACE_MODEL,
) -> tuple[int, list[int]]:
    """Insert a photo with an ok primary file on a source at ``/x/faces``, and its faces
    for the model as (embedding, quality) pairs, as a detection run saves them. Returns the
    photo id and its face ids in order."""
    row = conn.execute("SELECT id FROM sources WHERE root_path = '/x/faces'").fetchone()
    source_id = row[0] if row else db.create_source(conn, "/x/faces", "Faces", "plain").id
    n = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
    photo_id = conn.execute(
        "INSERT INTO photos (content_hash) VALUES (?)", (f"{n:032x}",)
    ).lastrowid
    conn.execute(
        "INSERT INTO files (source_id, photo_id, relative_path, size, modified_time, "
        "content_hash, status, first_seen_at, last_seen_at) "
        "VALUES (?, ?, ?, 1, 1, ?, 'ok', 'z', 'z')",
        (source_id, photo_id, f"p/{n}.jpg", f"{n:032x}"),
    )
    db.refresh_photos(conn, [photo_id])
    detected = [
        Face((0.1, 0.1, 0.2, 0.2), (0.0,) * 10, 0.9, quality, vector) for vector, quality in faces
    ]
    with db.transaction(conn):
        db.save_detected(conn, model_id, [DetectedItem(photo_id, tuple(detected))])
    ids = conn.execute(
        "SELECT id FROM faces WHERE photo_id = ? AND model_id = ? ORDER BY id",
        (photo_id, model_id),
    )
    return photo_id, [r[0] for r in ids]


def face_photos(conn: sqlite3.Connection, n: int, quality: float = 0.5) -> list[int]:
    """n photos with one face each; returns the face ids."""
    return [add_face_photo(conn, (embedding(0.5, 0.5), quality))[1][0] for _ in range(n)]


def start_group_step(conn: sqlite3.Connection, regroup: bool) -> tuple[int, list[FaceVector]]:
    """Record a group run and read what it sends, as the face thread does."""
    # Faces saved before the step must look older than it; the Windows clock ticks in ~16 ms.
    before = db.utc_now()
    while db.utc_now() == before:
        pass
    run = db.start_face_run(conn, FACE_MODEL, "group")
    return run, db.grouping_faces(conn, FACE_MODEL, regroup)


def finish_group_step(
    conn: sqlite3.Connection,
    run: int,
    sent: list[FaceVector],
    regroup: bool,
    joins: tuple[tuple[int, int], ...] = (),
    groups: tuple[tuple[int, int], ...] = (),
) -> None:
    """Plan from a hand-made helper reply (``Clustered`` joins and groups) and apply it in
    one transaction, finishing the run."""
    plan = plan_grouping(sent, Clustered(1, joins, groups), regroup)
    with db.transaction(conn):
        db.apply_grouping(conn, FACE_MODEL, plan)
        status = "done" if regroup else "joined"
        db.finish_face_run(conn, run, status, 0, db.unassigned_faces(conn, FACE_MODEL), 0)


def group_step(
    conn: sqlite3.Connection,
    regroup: bool,
    joins: tuple[tuple[int, int], ...] = (),
    groups: tuple[tuple[int, int], ...] = (),
) -> None:
    """A whole group step with nothing edited while the helper works."""
    run, sent = start_group_step(conn, regroup)
    finish_group_step(conn, run, sent, regroup, joins, groups)


def face_state(conn: sqlite3.Connection, face_id: int) -> tuple[int | None, str | None, int | None]:
    """A face's (person_id, assignment, group_id)."""
    row = conn.execute(
        "SELECT person_id, assignment, group_id FROM faces WHERE id = ?", (face_id,)
    ).fetchone()
    return tuple(row)


def face_links(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    """Every (photo id, person id) linked through faces."""
    rows = conn.execute("SELECT photo_id, person_id FROM photo_people WHERE origin = 'face'")
    return {(r[0], r[1]) for r in rows}
