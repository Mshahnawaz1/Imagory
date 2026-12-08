"""Face groups, faces given to people, and rejections (docs/face-recognition.md,
"Clustering" and "Link to People").

A face's person comes from the user (``confirmed``) or from grouping (``auto``). Whenever a
face has a person, its photo has a ``photo_people`` link with origin ``face``, unless the
user removed that person from the photo.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from imagory.db.connection import transaction, utc_now
from imagory.db.faces import sync_face_links
from imagory.faces.protocol import FaceVector
from imagory.faces.suggest import GroupPhoto

if TYPE_CHECKING:
    from imagory.faces.assign import GroupingPlan

REFERENCE_FACES = 50  # confirmed faces per person sent as references


@dataclass(frozen=True)
class FaceCrop:
    """What the UI needs to show one face."""

    face_id: int
    photo_id: int
    model_id: str
    content_hash: str
    index: int  # the face's position among its photo's faces of the model, by face id
    path: Path  # the photo's primary file, absolute
    box: tuple[float, float, float, float]  # fractions of the oriented photo


@dataclass(frozen=True)
class FaceGroup:
    id: int
    faces: int  # faces in it with no person, not hidden
    photos: int
    cover: FaceCrop  # its best face
    hidden: bool


@dataclass(frozen=True)
class FaceSuggestion:
    """A preview and the full set of faces the user is being asked about."""

    crop: FaceCrop
    face_ids: tuple[int, ...]
    group_id: int | None = None


@dataclass(frozen=True)
class PhotoFace:
    """One face box on the photo the viewer shows."""

    face_id: int
    box: tuple[float, float, float, float]  # fractions of the oriented photo, like FaceCrop.box
    person_id: int | None  # None: unnamed; hidden people count as unnamed
    name: str | None
    assignment: str | None  # 'auto', 'confirmed' or None


@dataclass(frozen=True)
class PersonFace:
    crop: FaceCrop
    assignment: str  # 'auto' or 'confirmed'


# --- grouping run (face thread; the caller commits apply_grouping in one transaction) -----


def grouping_faces(conn: sqlite3.Connection, model_id: str, regroup: bool) -> list[FaceVector]:
    """The faces a group step sends: every person's references, then the faces it may place.

    With ``regroup`` those are every unhidden face that isn't confirmed. Otherwise they are
    the grouped faces with no person (for new faces to join) and the new faces: no person,
    no group, and created since the last group step started (all of them if there was none).
    """
    if regroup:
        where = "assignment IS NOT 'confirmed'"
        params: tuple = (model_id,)
    else:
        where = "person_id IS NULL AND (group_id IS NOT NULL OR created_at >= ?)"
        params = (model_id, _last_group_step_start(conn, model_id))
    rejected = _rejections(conn, model_id)
    rows = conn.execute(
        f"SELECT id, embedding, group_id FROM faces WHERE model_id = ? AND hidden = 0 "
        f"AND {where} ORDER BY id",
        params,
    )
    others = [FaceVector(r[0], r[1], None, r[2], rejected.get(r[0], ())) for r in rows]
    return _references(conn, model_id) + others


def unassigned_faces(conn: sqlite3.Connection, model_id: str) -> int:
    """Faces of the model with no person, not hidden."""
    return conn.execute(
        "SELECT COUNT(*) FROM faces WHERE model_id = ? AND person_id IS NULL AND hidden = 0",
        (model_id,),
    ).fetchone()[0]


def last_regroup_faces(conn: sqlite3.Connection, model_id: str) -> int | None:
    """Unassigned faces after the last full re-group, or None if there was none."""
    row = conn.execute(
        "SELECT faces FROM face_runs WHERE model_id = ? AND kind = 'group' AND status = 'done' "
        "ORDER BY id DESC LIMIT 1",
        (model_id,),
    ).fetchone()
    return None if row is None else row[0]


def apply_grouping(conn: sqlite3.Connection, model_id: str, plan: GroupingPlan) -> None:
    """Write a group step's placements, create the groups they need, delete the model's
    groups left with no face, and sync the face links of the photos whose faces changed
    person. The caller commits.

    The user may have edited people while the helper worked, so a face now confirmed,
    hidden or gone is left alone, a face never joins a person who is gone or rejected for
    it, and a kept group that is gone is replaced by a new one.
    """
    group_for = _group_keys(conn, model_id)
    touched = []
    for placement in plan.placements:
        row = conn.execute(
            "SELECT photo_id, person_id FROM faces WHERE id = ? AND model_id = ? AND hidden = 0 "
            "AND assignment IS NOT 'confirmed'",
            (placement.face_id, model_id),
        ).fetchone()
        if row is None:
            continue
        person = placement.person_id
        if person is not None and not _can_join(conn, placement.face_id, person):
            person = None
        group = None
        if person is None and placement.group is not None:
            group = group_for(placement.group)
        conn.execute(
            "UPDATE faces SET person_id = ?, assignment = ?, group_id = ? WHERE id = ?",
            (person, None if person is None else "auto", group, placement.face_id),
        )
        if person != row[1]:
            touched.append(row[0])
    conn.execute(
        "DELETE FROM face_groups WHERE model_id = ? AND NOT EXISTS "
        "(SELECT 1 FROM faces fa WHERE fa.group_id = face_groups.id)",
        (model_id,),
    )
    sync_face_links(conn, touched)


def _group_keys(conn: sqlite3.Connection, model_id: str) -> Callable[[int], int]:
    """Turns a plan's group key into a face_groups id. A new key, or a kept one whose group
    is gone, gets a new group (one per key), made when first asked for."""
    # Read before any insert: SQLite may give a new group the id of a gone one.
    existing = {
        r[0] for r in conn.execute("SELECT id FROM face_groups WHERE model_id = ?", (model_id,))
    }
    ids: dict[int, int] = {}

    def group_for(key: int) -> int:
        if key not in ids:
            ids[key] = key if key in existing else _new_group(conn, model_id)
        return ids[key]

    return group_for


def _new_group(conn: sqlite3.Connection, model_id: str) -> int:
    return conn.execute(
        "INSERT INTO face_groups (model_id, created_at) VALUES (?, ?)", (model_id, utc_now())
    ).lastrowid


def _can_join(conn: sqlite3.Connection, face_id: int, person_id: int) -> bool:
    """Whether the person still exists and the user hasn't said the face is not them."""
    return bool(
        conn.execute(
            "SELECT EXISTS (SELECT 1 FROM people WHERE id = ?1) AND NOT EXISTS "
            "(SELECT 1 FROM face_rejections WHERE face_id = ?2 AND person_id = ?1)",
            (person_id, face_id),
        ).fetchone()[0]
    )


def _last_group_step_start(conn: sqlite3.Connection, model_id: str) -> str:
    row = conn.execute(
        "SELECT started_at FROM face_runs WHERE model_id = ? AND kind = 'group' "
        "AND status IN ('done', 'joined') ORDER BY id DESC LIMIT 1",
        (model_id,),
    ).fetchone()
    return "" if row is None else row[0]


def _references(
    conn: sqlite3.Connection, model_id: str, person_id: int | None = None
) -> list[FaceVector]:
    """Each person's (or one person's) confirmed, unhidden faces of the model: at most
    :data:`REFERENCE_FACES`, highest quality first, then lowest id."""
    rows = conn.execute(
        "SELECT id, embedding, person_id FROM (SELECT id, embedding, person_id, "
        "ROW_NUMBER() OVER (PARTITION BY person_id ORDER BY quality DESC, id) AS n FROM faces "
        "WHERE model_id = ?1 AND assignment = 'confirmed' AND person_id IS NOT NULL "
        "AND hidden = 0 AND (?2 IS NULL OR person_id = ?2)) WHERE n <= ?3 ORDER BY person_id, n",
        (model_id, person_id, REFERENCE_FACES),
    )
    return [FaceVector(r[0], r[1], person_id=r[2]) for r in rows]


def _rejections(conn: sqlite3.Connection, model_id: str) -> dict[int, tuple[int, ...]]:
    """Face id -> the people the user said it is not, for the model's faces."""
    rejected: dict[int, tuple[int, ...]] = {}
    for face_id, person_id in conn.execute(
        "SELECT r.face_id, r.person_id FROM face_rejections r JOIN faces fa ON fa.id = r.face_id "
        "WHERE fa.model_id = ? ORDER BY r.face_id, r.person_id",
        (model_id,),
    ):
        rejected[face_id] = (*rejected.get(face_id, ()), person_id)
    return rejected


# --- people edits from the UI (each its own transaction) ----------------------------------


def confirm_faces(conn: sqlite3.Connection, person_id: int, face_ids: Iterable[int]) -> None:
    """The user says these faces are the person: confirmed and out of their groups. The
    person's rejection of them and removal from their photos are dropped (like Add to
    person)."""
    with transaction(conn):
        _confirm(conn, person_id, list(face_ids))


def reject_faces(conn: sqlite3.Connection, person_id: int, face_ids: Iterable[int]) -> None:
    """The user says these faces are not the person: those that were theirs lose person,
    assignment and group, and grouping never gives them to the person again."""
    with transaction(conn):
        add_face_rejections(conn, person_id, face_ids)


def add_face_rejections(conn: sqlite3.Connection, person_id: int, face_ids: Iterable[int]) -> None:
    """:func:`reject_faces` inside the caller's transaction."""
    ids = list(dict.fromkeys(face_ids))
    now = utc_now()
    conn.executemany(
        "INSERT OR IGNORE INTO face_rejections (face_id, person_id, created_at) VALUES (?, ?, ?)",
        [(face_id, person_id, now) for face_id in ids],
    )
    conn.executemany(
        "UPDATE faces SET person_id = NULL, assignment = NULL, group_id = NULL "
        "WHERE id = ? AND person_id = ?",
        [(face_id, person_id) for face_id in ids],
    )
    sync_face_links(conn, _photos_of(conn, ids))


def name_group(conn: sqlite3.Connection, group_id: int, person_id: int) -> None:
    """Confirm every unhidden face of the group that has no person for the person, then
    delete the group."""
    with transaction(conn):
        _confirm(conn, person_id, _unnamed_group_faces(conn, group_id))
        conn.execute("DELETE FROM face_groups WHERE id = ?", (group_id,))


def _unnamed_group_faces(conn: sqlite3.Connection, group_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT id FROM faces WHERE group_id = ? AND hidden = 0 AND person_id IS NULL ORDER BY id",
        (group_id,),
    )
    return [r[0] for r in rows]


def reject_group(conn: sqlite3.Connection, group_id: int, person_id: int) -> None:
    """ "Is this Ana? No": the group is never suggested as the person again."""
    with transaction(conn):
        _reject_group(conn, group_id, person_id)


def _reject_group(conn: sqlite3.Connection, group_id: int, person_id: int) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO group_rejections (group_id, person_id) VALUES (?, ?)",
        (group_id, person_id),
    )


def save_face_review(
    conn: sqlite3.Connection,
    person_id: int,
    model_id: str,
    yes: Sequence[FaceSuggestion],
    no: Sequence[FaceSuggestion],
) -> int:
    """Save one page and return how many answers still matched the library."""
    saved = 0
    with transaction(conn):
        if not _review_references(conn, person_id, model_id):
            return 0
        for answer, suggestions in ((True, yes), (False, no)):
            for suggestion in suggestions:
                if not _review_is_current(conn, person_id, model_id, suggestion):
                    continue
                group_id = suggestion.group_id
                if answer:
                    _confirm(conn, person_id, list(suggestion.face_ids))
                    if group_id is not None:
                        conn.execute("DELETE FROM face_groups WHERE id = ?", (group_id,))
                else:
                    add_face_rejections(conn, person_id, suggestion.face_ids)
                    if group_id is not None:
                        _reject_group(conn, group_id, person_id)
                saved += 1
    return saved


def _review_is_current(
    conn: sqlite3.Connection, person_id: int, model_id: str, suggestion: FaceSuggestion
) -> bool:
    group_id = suggestion.group_id
    if group_id is None:
        rows = conn.execute(
            "SELECT id FROM faces WHERE id = ? AND model_id = ? AND hidden = 0 "
            "AND person_id IS NULL AND group_id IS NULL",
            (suggestion.crop.face_id, model_id),
        )
        current_ids = [r[0] for r in rows]
    else:
        group = conn.execute(
            "SELECT 1 FROM face_groups g WHERE g.id = ? AND g.model_id = ? AND g.hidden = 0 "
            "AND NOT EXISTS (SELECT 1 FROM group_rejections r "
            "WHERE r.group_id = g.id AND r.person_id = ?)",
            (group_id, model_id, person_id),
        ).fetchone()
        if group is None:
            return False
        current_ids = _unnamed_group_faces(conn, group_id)
    if tuple(current_ids) != suggestion.face_ids:
        return False
    return (
        conn.execute(
            "SELECT 1 FROM face_rejections WHERE person_id = ? "
            "AND face_id IN (SELECT value FROM json_each(?)) LIMIT 1",
            (person_id, json.dumps(current_ids)),
        ).fetchone()
        is None
    )


def set_group_hidden(conn: sqlite3.Connection, group_id: int, hidden: bool) -> None:
    """Not a person / Hide, or Unhide."""
    with transaction(conn):
        conn.execute("UPDATE face_groups SET hidden = ? WHERE id = ?", (int(hidden), group_id))


def hide_faces(conn: sqlite3.Connection, face_ids: Iterable[int]) -> None:
    """Hide this face: hidden, out of its person and group, its photo's face links re-synced.
    Grouping skips hidden faces."""
    ids = list(face_ids)
    with transaction(conn):
        conn.executemany(
            "UPDATE faces SET hidden = 1, person_id = NULL, assignment = NULL, group_id = NULL "
            "WHERE id = ?",
            [(face_id,) for face_id in ids],
        )
        sync_face_links(conn, _photos_of(conn, ids))


def set_cover_face(conn: sqlite3.Connection, person_id: int, face_id: int | None) -> None:
    """Use a face as the person's cover, or None for the automatic choice."""
    with transaction(conn):
        conn.execute("UPDATE people SET cover_face_id = ? WHERE id = ?", (face_id, person_id))


def _confirm(conn: sqlite3.Connection, person_id: int, face_ids: list[int]) -> None:
    rows = [(person_id, face_id) for face_id in face_ids]
    conn.executemany(
        "UPDATE faces SET person_id = ?, assignment = 'confirmed', group_id = NULL WHERE id = ?",
        rows,
    )
    conn.executemany("DELETE FROM face_rejections WHERE person_id = ? AND face_id = ?", rows)
    photos = _photos_of(conn, face_ids)
    conn.executemany(
        "DELETE FROM photo_people_removed WHERE person_id = ? AND photo_id = ?",
        [(person_id, photo_id) for photo_id in photos],
    )
    sync_face_links(conn, photos)


def _photos_of(conn: sqlite3.Connection, face_ids: Sequence[int]) -> list[int]:
    rows = conn.execute(
        "SELECT DISTINCT photo_id FROM faces WHERE id IN (SELECT value FROM json_each(?))",
        (json.dumps(list(face_ids)),),
    )
    return [r[0] for r in rows]


# --- reads for the UI ---------------------------------------------------------------------

# A group's faces: unhidden ones with no person (a face that gets a person leaves its group).
_GROUP_FACES = (
    "faces fa JOIN face_groups g ON g.id = fa.group_id "
    "WHERE g.model_id = ?1 AND fa.hidden = 0 AND fa.person_id IS NULL"
)


def list_face_groups(conn: sqlite3.Connection, model_id: str) -> list[FaceGroup]:
    """The model's groups with at least one face, hidden ones included, most faces first.
    Each group's cover is its best face (quality, then lowest id)."""
    rows = conn.execute(
        "SELECT id, faces, photos, hidden, cover FROM (SELECT g.id, g.hidden, fa.id AS cover, "
        "COUNT(*) OVER (PARTITION BY g.id) AS faces, "
        "ROW_NUMBER() OVER (PARTITION BY g.id ORDER BY fa.quality DESC, fa.id) AS n "
        f"FROM {_GROUP_FACES}) "
        "JOIN (SELECT fa.group_id, COUNT(DISTINCT fa.photo_id) AS photos "
        f"FROM {_GROUP_FACES} GROUP BY fa.group_id) ON group_id = id "
        "WHERE n = 1 ORDER BY faces DESC, id",
        (model_id,),
    ).fetchall()
    crops = {c.face_id: c for c in face_crops(conn, [r["cover"] for r in rows])}
    return [
        FaceGroup(r["id"], r["faces"], r["photos"], crops[r["cover"]], bool(r["hidden"]))
        for r in rows
        if r["cover"] in crops
    ]


def group_suggestion_photos(conn: sqlite3.Connection, model_id: str) -> dict[int, list[GroupPhoto]]:
    """Per group: its distinct photos, each with the model's face count on it and the
    people its Takeout links point to."""
    rows = conn.execute(
        "SELECT gp.group_id, (SELECT COUNT(*) FROM faces o WHERE o.photo_id = gp.photo_id "
        "AND o.model_id = ?1), (SELECT json_group_array(pp.person_id) FROM photo_people pp "
        "WHERE pp.photo_id = gp.photo_id AND pp.origin = 'takeout') "
        f"FROM (SELECT DISTINCT fa.group_id, fa.photo_id FROM {_GROUP_FACES}) gp "
        "ORDER BY gp.group_id, gp.photo_id",
        (model_id,),
    )
    photos: dict[int, list[GroupPhoto]] = {}
    for group_id, faces, people in rows:
        photos.setdefault(group_id, []).append(GroupPhoto(faces, frozenset(json.loads(people))))
    return photos


def group_rejected_people(conn: sqlite3.Connection, model_id: str) -> dict[int, set[int]]:
    """Per group of the model: the people the user said it is not."""
    rejected: dict[int, set[int]] = {}
    for group_id, person_id in conn.execute(
        "SELECT r.group_id, r.person_id FROM group_rejections r "
        "JOIN face_groups g ON g.id = r.group_id WHERE g.model_id = ?",
        (model_id,),
    ):
        rejected.setdefault(group_id, set()).add(person_id)
    return rejected


def photo_faces(conn: sqlite3.Connection, photo_id: int, model_id: str) -> list[PhotoFace]:
    """The photo's unhidden faces of the model, left to right."""
    rows = conn.execute(
        "SELECT fa.id, fa.box_x, fa.box_y, fa.box_w, fa.box_h, pe.id, pe.name, fa.assignment "
        "FROM faces fa LEFT JOIN people pe ON pe.id = fa.person_id AND pe.hidden = 0 "
        "WHERE fa.photo_id = ? AND fa.model_id = ? AND fa.hidden = 0 ORDER BY fa.box_x, fa.id",
        (photo_id, model_id),
    )
    return [
        PhotoFace(r[0], (r[1], r[2], r[3], r[4]), r[5], r[6], r[7] if r[5] is not None else None)
        for r in rows
    ]


def person_faces(conn: sqlite3.Connection, person_id: int, model_id: str) -> list[PersonFace]:
    """The person's unhidden faces of the model: confirmed first, then auto, each by
    quality (then lowest id)."""
    rows = conn.execute(
        "SELECT id, assignment FROM faces WHERE person_id = ? AND model_id = ? AND hidden = 0 "
        "ORDER BY assignment = 'auto', quality DESC, id",
        (person_id, model_id),
    ).fetchall()
    crops = {c.face_id: c for c in face_crops(conn, [r[0] for r in rows])}
    return [PersonFace(crops[r[0]], r[1]) for r in rows if r[0] in crops]


def cover_faces(conn: sqlite3.Connection, model_id: str) -> dict[int, FaceCrop]:
    """Per person with faces: their chosen cover face if it is still theirs and unhidden,
    else their best confirmed face, else their best auto face."""
    rows = conn.execute(
        "SELECT person_id, id FROM (SELECT fa.person_id, fa.id, ROW_NUMBER() OVER "
        "(PARTITION BY fa.person_id ORDER BY fa.id IS pe.cover_face_id DESC, "
        "fa.assignment = 'confirmed' DESC, fa.quality DESC, fa.id) AS n "
        "FROM faces fa JOIN people pe ON pe.id = fa.person_id "
        "WHERE fa.model_id = ? AND fa.hidden = 0) WHERE n = 1",
        (model_id,),
    ).fetchall()
    crops = {c.face_id: c for c in face_crops(conn, [r[1] for r in rows])}
    return {r[0]: crops[r[1]] for r in rows if r[1] in crops}


def _review_references(conn: sqlite3.Connection, person_id: int, model_id: str) -> list[FaceVector]:
    named = conn.execute(
        "SELECT 1 FROM people WHERE id = ? AND hidden = 0", (person_id,)
    ).fetchone()
    return [] if named is None else _references(conn, model_id, person_id)


def review_faces(conn: sqlite3.Connection, person_id: int, model_id: str) -> list[FaceVector]:
    """A named person's confirmed references, then eligible unnamed faces and their groups."""
    references = _review_references(conn, person_id, model_id)
    if not references:
        return []
    rows = conn.execute(
        "WITH blocked_groups AS ("
        "  SELECT group_id FROM group_rejections WHERE person_id = ?2 "
        "  UNION "
        "  SELECT fa.group_id FROM face_rejections r JOIN faces fa ON fa.id = r.face_id "
        "  WHERE r.person_id = ?2 AND fa.model_id = ?1 AND fa.group_id IS NOT NULL "
        "  AND fa.hidden = 0 AND fa.person_id IS NULL"
        ") "
        "SELECT fa.id, fa.embedding, fa.group_id FROM faces fa "
        "LEFT JOIN face_groups g ON g.id = fa.group_id "
        "WHERE fa.model_id = ?1 AND fa.hidden = 0 AND fa.person_id IS NULL "
        "AND (fa.group_id IS NULL OR (g.hidden = 0 "
        "AND fa.group_id NOT IN (SELECT group_id FROM blocked_groups))) "
        "AND NOT EXISTS (SELECT 1 FROM face_rejections r "
        "WHERE r.face_id = fa.id AND r.person_id = ?2) ORDER BY fa.id",
        (model_id, person_id),
    )
    return references + [FaceVector(r[0], r[1], group_id=r[2]) for r in rows]


def face_crops(conn: sqlite3.Connection, face_ids: Sequence[int]) -> list[FaceCrop]:
    """The crops of the faces, in the order given; faces that are gone are left out."""
    rows = conn.execute(
        "SELECT fa.id, fa.photo_id, fa.model_id, p.content_hash, (SELECT COUNT(*) FROM faces o "
        "WHERE o.photo_id = fa.photo_id AND o.model_id = fa.model_id AND o.id < fa.id), "
        "s.root_path, f.relative_path, fa.box_x, fa.box_y, fa.box_w, fa.box_h "
        "FROM faces fa JOIN photos p ON p.id = fa.photo_id "
        "JOIN files f ON f.id = p.primary_file_id JOIN sources s ON s.id = f.source_id "
        "WHERE fa.id IN (SELECT value FROM json_each(?))",
        (json.dumps(list(face_ids)),),
    )
    crops = {
        r[0]: FaceCrop(
            face_id=r[0],
            photo_id=r[1],
            model_id=r[2],
            content_hash=r[3],
            index=r[4],
            path=Path(r[5]).joinpath(*r[6].split("/")),
            box=(r[7], r[8], r[9], r[10]),
        )
        for r in rows
    }
    return [crops[face_id] for face_id in face_ids if face_id in crops]
