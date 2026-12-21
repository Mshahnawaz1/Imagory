"""People and their links to photos (PRD §8.9): names read from Takeout, and the user's edits.

Takeout names are stored as read (``takeout_names``) and never edited. A name reaches a
person through :func:`_resolve`: the person with that name, else the alias left by a rename,
merge or deletion. Edits live only in this database, so both resets can re-derive the
Takeout state from ``takeout_names`` without a rescan.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from imagory.db.connection import transaction
from imagory.db.face_groups import add_face_rejections
from imagory.db.faces import sync_face_links


class PersonNameError(ValueError):
    """The person name is empty."""


class PersonExistsError(ValueError):
    """Another person already has this name (names are unique, case-insensitively)."""

    def __init__(self, person_id: int, name: str) -> None:
        super().__init__(f"A person named '{name}' already exists.")
        self.person_id = person_id


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    photo_count: int  # photos with at least one file that is ok
    hidden: bool = False


def _clean_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise PersonNameError("The name cannot be empty.")
    return name


def _person_named(conn: sqlite3.Connection, name: str) -> int | None:
    row = conn.execute("SELECT id FROM people WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def _resolve(conn: sqlite3.Connection, name: str) -> int | None:
    """The person a Takeout name belongs to, created if the name is new. None if deleted."""
    person_id = _person_named(conn, name)
    if person_id is not None:
        return person_id
    alias = conn.execute("SELECT person_id FROM person_aliases WHERE name = ?", (name,)).fetchone()
    if alias is not None:
        return alias[0]
    cur = conn.execute("INSERT INTO people (name) VALUES (?)", (name,))
    return cur.lastrowid


def _link_takeout_name(conn: sqlite3.Connection, photo_id: int, name: str) -> None:
    """Link a photo to the person of a Takeout name, unless the user removed that link."""
    person_id = _resolve(conn, name)
    if person_id is None:
        return
    conn.execute(
        "INSERT OR IGNORE INTO photo_people (photo_id, person_id, origin) "
        "SELECT ?1, ?2, 'takeout' WHERE NOT EXISTS (SELECT 1 FROM photo_people_removed "
        "WHERE photo_id = ?1 AND person_id = ?2)",
        (photo_id, person_id),
    )


def set_photo_takeout_metadata(
    conn: sqlite3.Connection,
    file_id: int,
    people: Iterable[str],
    description: str | None,
    favorite: bool,
    uploaded_at_utc: str | None,
) -> None:
    """Store Takeout people and metadata on the photo of a file, merging with what is there.

    Names are only ever added (a photo found in several places has the union of the names).
    The first non-empty caption and upload time are kept; a photo is a favourite if any of
    its files is.
    """
    row = conn.execute("SELECT photo_id FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None or row[0] is None:
        return
    photo_id = row[0]
    for name in people:
        conn.execute(
            "INSERT OR IGNORE INTO takeout_names (photo_id, name) VALUES (?, ?)", (photo_id, name)
        )
        _link_takeout_name(conn, photo_id, name)
    conn.execute(
        "UPDATE photos SET description = COALESCE(NULLIF(description, ''), ?), "
        "favorite = MAX(favorite, ?), uploaded_at_utc = COALESCE(uploaded_at_utc, ?) "
        "WHERE id = ?",
        (description, 1 if favorite else 0, uploaded_at_utc, photo_id),
    )


# --- reading ------------------------------------------------------------------------------


def list_people(conn: sqlite3.Connection) -> list[Person]:
    """People with at least one visible photo, hidden ones included, most photos first."""
    rows = conn.execute(
        "SELECT pe.id, pe.name, COUNT(DISTINCT pp.photo_id) AS n, pe.hidden FROM people pe "
        "JOIN photo_people pp ON pp.person_id = pe.id "
        "WHERE EXISTS (SELECT 1 FROM files k WHERE k.photo_id = pp.photo_id AND k.status = 'ok') "
        "GROUP BY pe.id ORDER BY n DESC, pe.name COLLATE NOCASE"
    )
    return [Person(r[0], r[1], r[2], bool(r[3])) for r in rows]


def person_meant_by(conn: sqlite3.Connection, name: str) -> Person | None:
    """The existing person a typed name means: one whose own name or alias it is, ignoring case.

    Unlike :func:`list_people` this finds people with no visible photos and hidden people
    (the caller should treat a hidden one like any other and name them in a confirmation).
    A deleted person's alias means nobody. The photo count is 0 when none is visible.
    """
    name = name.strip()
    row = conn.execute(
        "SELECT pe.id, pe.name, pe.hidden, "
        "(SELECT COUNT(DISTINCT pp.photo_id) FROM photo_people pp "
        "WHERE pp.person_id = pe.id AND EXISTS (SELECT 1 FROM files k "
        "WHERE k.photo_id = pp.photo_id AND k.status = 'ok')) FROM people pe "
        "WHERE pe.name = ?1 OR pe.id = (SELECT person_id FROM person_aliases WHERE name = ?1) "
        "ORDER BY pe.name = ?1 DESC LIMIT 1",
        (name,),
    ).fetchone()
    return Person(row[0], row[1], row[3], bool(row[2])) if row else None


ORIGINS = ("takeout", "manual", "face")


@dataclass(frozen=True)
class PhotoPerson:
    """A visible person on one photo and every way they got there (``ORIGINS`` order)."""

    name: str
    origins: tuple[str, ...]


def people_for_photo(conn: sqlite3.Connection, photo_id: int) -> list[PhotoPerson]:
    """The photo's people that are not hidden, by name, one entry each."""
    rows = conn.execute(
        "SELECT pe.name, pp.origin FROM people pe JOIN photo_people pp ON pp.person_id = pe.id "
        "WHERE pp.photo_id = ? AND pe.hidden = 0 ORDER BY pe.name COLLATE NOCASE, pe.id",
        (photo_id,),
    )
    origins: dict[str, set[str]] = {}
    for name, origin in rows:
        origins.setdefault(name, set()).add(origin)
    return [
        PhotoPerson(name, tuple(o for o in ORIGINS if o in found))
        for name, found in origins.items()
    ]


# --- editing ------------------------------------------------------------------------------


def find_or_create_person(conn: sqlite3.Connection, name: str) -> int:
    """The person with this name, or a new one. A name the user types is theirs again, so a
    deleted or old name stops being an alias."""
    name = _clean_name(name)
    with transaction(conn):
        person_id = _person_named(conn, name)
        if person_id is not None:
            return person_id
        conn.execute("DELETE FROM person_aliases WHERE name = ?", (name,))
        cur = conn.execute("INSERT INTO people (name) VALUES (?)", (name,))
    assert cur.lastrowid is not None
    return cur.lastrowid


def rename_person(conn: sqlite3.Connection, person_id: int, name: str) -> None:
    """Rename a person; the old name becomes an alias so Takeout keeps finding them.

    Raises :class:`PersonExistsError` if another person has the name (the caller may merge).
    """
    name = _clean_name(name)
    other = _person_named(conn, name)
    if other is not None and other != person_id:
        raise PersonExistsError(other, name)
    old = conn.execute("SELECT name FROM people WHERE id = ?", (person_id,)).fetchone()[0]
    if old == name:
        return
    with transaction(conn):
        conn.execute("DELETE FROM person_aliases WHERE name = ?", (name,))
        if old.casefold() != name.casefold():
            conn.execute(
                "INSERT OR REPLACE INTO person_aliases (name, person_id, kind) "
                "VALUES (?, ?, 'renamed')",
                (old, person_id),
            )
        conn.execute("UPDATE people SET name = ? WHERE id = ?", (name, person_id))


def merge_people(conn: sqlite3.Connection, source_id: int, target_id: int) -> None:
    """Move every photo, name and face of ``source_id`` to ``target_id`` and remove the
    source."""
    if source_id == target_id:
        return
    with transaction(conn):
        name = conn.execute("SELECT name FROM people WHERE id = ?", (source_id,)).fetchone()[0]
        params = {"src": source_id, "dst": target_id}
        # Both sides: a target's auto face the source rejected loses its person too.
        face_photos = _face_photos(conn, source_id) + _face_photos(conn, target_id)
        _merge_faces(conn, params)
        # A photo the source has is the target's now, even if it was removed from the target.
        conn.execute(
            "DELETE FROM photo_people_removed WHERE person_id = :dst AND photo_id IN "
            "(SELECT photo_id FROM photo_people WHERE person_id = :src)",
            params,
        )
        conn.execute(
            "INSERT OR IGNORE INTO photo_people (photo_id, person_id, origin) "
            "SELECT photo_id, :dst, origin FROM photo_people WHERE person_id = :src",
            params,
        )
        conn.execute(
            "INSERT OR IGNORE INTO photo_people_removed (photo_id, person_id) "
            "SELECT r.photo_id, :dst FROM photo_people_removed r WHERE r.person_id = :src "
            "AND NOT EXISTS (SELECT 1 FROM photo_people pp "
            "WHERE pp.person_id = :dst AND pp.photo_id = r.photo_id)",
            params,
        )
        conn.execute(
            "UPDATE person_aliases SET person_id = :dst, kind = 'merged' WHERE person_id = :src",
            params,
        )
        conn.execute(
            "INSERT OR REPLACE INTO person_aliases (name, person_id, kind) VALUES (?, ?, 'merged')",
            (name, target_id),
        )
        conn.execute("DELETE FROM people WHERE id = ?", (source_id,))
        sync_face_links(conn, face_photos)


def _merge_faces(conn: sqlite3.Connection, params: dict[str, int]) -> None:
    """Give the source's faces (assignment kept), rejections and cover (if the target has
    none) to the target. Where the two disagree, a confirmed face beats a rejection and a
    rejection beats an auto face."""
    conn.execute("UPDATE faces SET person_id = :dst WHERE person_id = :src", params)
    conn.execute(
        "INSERT OR IGNORE INTO face_rejections (face_id, person_id, created_at) "
        "SELECT face_id, :dst, created_at FROM face_rejections WHERE person_id = :src",
        params,
    )
    conn.execute(
        "INSERT OR IGNORE INTO group_rejections (group_id, person_id) "
        "SELECT group_id, :dst FROM group_rejections WHERE person_id = :src",
        params,
    )
    conn.execute(
        "DELETE FROM face_rejections WHERE person_id = :dst AND face_id IN "
        "(SELECT id FROM faces WHERE person_id = :dst AND assignment = 'confirmed')",
        params,
    )
    conn.execute(
        "UPDATE faces SET person_id = NULL, assignment = NULL WHERE person_id = :dst AND id IN "
        "(SELECT face_id FROM face_rejections WHERE person_id = :dst)",
        params,
    )
    conn.execute(
        "UPDATE people SET cover_face_id = (SELECT cover_face_id FROM people WHERE id = :src) "
        "WHERE id = :dst AND cover_face_id IS NULL",
        params,
    )


def _face_photos(conn: sqlite3.Connection, person_id: int) -> list[int]:
    rows = conn.execute("SELECT DISTINCT photo_id FROM faces WHERE person_id = ?", (person_id,))
    return [r[0] for r in rows]


def set_person_hidden(conn: sqlite3.Connection, person_id: int, hidden: bool) -> None:
    with transaction(conn):
        conn.execute("UPDATE people SET hidden = ? WHERE id = ?", (int(hidden), person_id))


def delete_person(conn: sqlite3.Connection, person_id: int) -> None:
    """Delete a person and their links. Their names are kept as deleted, so no scan brings
    them back, and their faces have no person again. Photos are not affected."""
    with transaction(conn):
        name = conn.execute("SELECT name FROM people WHERE id = ?", (person_id,)).fetchone()[0]
        # The foreign key only clears person_id; a face with no person has no assignment.
        conn.execute(
            "UPDATE faces SET person_id = NULL, assignment = NULL WHERE person_id = ?",
            (person_id,),
        )
        conn.execute(
            "UPDATE person_aliases SET person_id = NULL, kind = 'deleted' WHERE person_id = ?",
            (person_id,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO person_aliases (name, person_id, kind) "
            "VALUES (?, NULL, 'deleted')",
            (name,),
        )
        conn.execute("DELETE FROM people WHERE id = ?", (person_id,))


def add_photos_to_person(conn: sqlite3.Connection, person_id: int, photo_ids: Iterable[int]) -> int:
    """Link photos to a person by hand. Returns how many were not linked before."""
    ids = list(dict.fromkeys(photo_ids))
    with transaction(conn):
        linked = _linked(conn, person_id, ids)
        rows = [(pid, person_id) for pid in ids]
        conn.executemany(
            "DELETE FROM photo_people_removed WHERE photo_id = ? AND person_id = ?", rows
        )
        conn.executemany(
            "INSERT OR IGNORE INTO photo_people (photo_id, person_id, origin) "
            "VALUES (?, ?, 'manual')",
            rows,
        )
        sync_face_links(conn, ids)
    return len(ids) - linked


def remove_photos_from_person(
    conn: sqlite3.Connection, person_id: int, photo_ids: Iterable[int]
) -> int:
    """Unlink photos from a person, whatever linked them, so no scan links them again and
    grouping never gives the person's faces on them back. Returns how many were linked."""
    ids = list(dict.fromkeys(photo_ids))
    with transaction(conn):
        linked = _linked(conn, person_id, ids)
        rows = [(pid, person_id) for pid in ids]
        conn.executemany("DELETE FROM photo_people WHERE photo_id = ? AND person_id = ?", rows)
        conn.executemany(
            "INSERT OR IGNORE INTO photo_people_removed (photo_id, person_id) VALUES (?, ?)", rows
        )
        faces = [
            r[0]
            for pid in ids
            for r in conn.execute(
                "SELECT id FROM faces WHERE person_id = ? AND photo_id = ?", (person_id, pid)
            )
        ]
        add_face_rejections(conn, person_id, faces)
    return linked


def _linked(conn: sqlite3.Connection, person_id: int, photo_ids: list[int]) -> int:
    return sum(
        conn.execute(
            "SELECT EXISTS (SELECT 1 FROM photo_people WHERE person_id = ? AND photo_id = ?)",
            (person_id, pid),
        ).fetchone()[0]
        for pid in photo_ids
    )


# --- resets -------------------------------------------------------------------------------


def reset_source_people(conn: sqlite3.Connection, source_id: int) -> None:
    """Restore the Takeout links of one source's photos that the user removed. Renames,
    merges, hides and deletions act on whole people, so they stay (see
    :func:`reset_all_people`)."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT t.photo_id, t.name FROM takeout_names t WHERE t.photo_id IN "
            "(SELECT photo_id FROM files WHERE source_id = ? AND photo_id IS NOT NULL)",
            (source_id,),
        ).fetchall()
        for photo_id, name in rows:
            person_id = _resolve(conn, name)
            conn.execute(
                "DELETE FROM photo_people_removed WHERE photo_id = ? AND person_id = ?",
                (photo_id, person_id),
            )
            _link_takeout_name(conn, photo_id, name)
        sync_face_links(conn, [photo_id for photo_id, _ in rows])


def reset_all_people(conn: sqlite3.Connection) -> None:
    """Undo every edit of the people Takeout named: renames, merges, hides, deletions and
    removed links. People and links added by hand stay."""
    with transaction(conn):
        takeout = {r[0].casefold() for r in conn.execute("SELECT DISTINCT name FROM takeout_names")}
        renamed = conn.execute(
            "SELECT name, person_id FROM person_aliases WHERE kind = 'renamed' "
            "ORDER BY name COLLATE NOCASE"
        ).fetchall()
        restored: set[int] = set()
        for name, person_id in renamed:
            # A person renamed away from a Takeout name gets it back, if no one has it now.
            if (
                name.casefold() in takeout
                and person_id not in restored
                and _person_named(conn, name) is None
            ):
                conn.execute("UPDATE people SET name = ? WHERE id = ?", (name, person_id))
                restored.add(person_id)
        conn.execute("DELETE FROM person_aliases")
        conn.execute("DELETE FROM photo_people_removed")
        sync_face_links(
            conn,
            [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT photo_id FROM faces WHERE person_id IS NOT NULL"
                )
            ],
        )
        conn.execute("DELETE FROM photo_people WHERE origin = 'takeout'")
        for photo_id, name in conn.execute("SELECT photo_id, name FROM takeout_names").fetchall():
            _link_takeout_name(conn, photo_id, name)
        conn.execute(
            "UPDATE people SET hidden = 0 WHERE id IN "
            "(SELECT person_id FROM photo_people WHERE origin = 'takeout')"
        )
