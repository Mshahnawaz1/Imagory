"""People edits that touch faces (docs/face-recognition.md, "Link to People"): merge, delete,
Remove from person and Add to person, and that a later group step undoes none of them."""

from __future__ import annotations

import pytest

from imagory import db
from tests.db_helpers import (
    FACE_MODEL,
    add_face_photo,
    embedding,
    face_links,
    face_photos,
    face_state,
    group_step,
)


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "imagory.db")
    yield c
    c.close()


def person(conn, name) -> int:
    return db.find_or_create_person(conn, name)


def photo_of(conn, face_id) -> int:
    return conn.execute("SELECT photo_id FROM faces WHERE id = ?", (face_id,)).fetchone()[0]


def rejections(conn, table="face_rejections", column="face_id") -> set[tuple[int, int]]:
    return {tuple(r) for r in conn.execute(f"SELECT {column}, person_id FROM {table}")}


def cover(conn, person_id):
    return conn.execute("SELECT cover_face_id FROM people WHERE id = ?", (person_id,)).fetchone()[0]


# --- Remove from person -------------------------------------------------------------------


def test_remove_from_person_rejects_their_faces_on_those_photos(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    e = embedding(0.5, 0.5)
    photo, (mine, theirs) = add_face_photo(conn, (e, 0.5), (e, 0.5))
    ref, kept = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref, mine])
    db.confirm_faces(conn, bo, [theirs])
    group_step(conn, regroup=True, joins=((kept, ana),))

    assert db.remove_photos_from_person(conn, ana, [photo]) == 1

    assert face_state(conn, mine) == (None, None, None)
    assert face_state(conn, theirs) == (bo, "confirmed", None)
    assert face_state(conn, kept) == (ana, "auto", None)  # on another photo
    assert rejections(conn) == {(mine, ana)}
    assert face_links(conn) == {
        (photo, bo),
        (photo_of(conn, ref), ana),
        (photo_of(conn, kept), ana),
    }
    group_step(conn, regroup=True, joins=((mine, ana),))
    assert face_state(conn, mine) == (None, None, None)


def test_add_to_person_restores_the_face_link_a_removal_blocked(conn):
    ana = person(conn, "Ana")
    ref, f = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref])
    db.remove_photos_from_person(conn, ana, [photo_of(conn, f)])
    group_step(conn, regroup=True)
    # A face found later on that photo (or one joined before the removal) is blocked.
    conn.execute("UPDATE faces SET person_id = ?, assignment = 'auto' WHERE id = ?", (ana, f))
    db.sync_face_links(conn, [photo_of(conn, f)])
    assert (photo_of(conn, f), ana) not in face_links(conn)

    db.add_photos_to_person(conn, ana, [photo_of(conn, f)])

    assert (photo_of(conn, f), ana) in face_links(conn)


def test_reset_all_people_restores_blocked_face_links(conn):
    ana = person(conn, "Ana")
    (f,) = face_photos(conn, 1)
    photo = photo_of(conn, f)
    conn.execute(
        "INSERT INTO photo_people_removed (photo_id, person_id) VALUES (?, ?)", (photo, ana)
    )
    conn.execute("UPDATE faces SET person_id = ?, assignment = 'auto' WHERE id = ?", (ana, f))
    db.reset_all_people(conn)
    assert face_links(conn) == {(photo, ana)}


# --- delete -------------------------------------------------------------------------------


def test_delete_person_clears_their_faces(conn):
    ana = person(conn, "Ana")
    ref, auto = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref])
    group_step(conn, regroup=True, joins=((auto, ana),))
    db.set_cover_face(conn, ana, ref)

    db.delete_person(conn, ana)

    assert face_state(conn, ref) == (None, None, None)
    assert face_state(conn, auto) == (None, None, None)
    assert face_links(conn) == set()
    assert db.unassigned_faces(conn, FACE_MODEL) == 2
    sent = db.grouping_faces(conn, FACE_MODEL, regroup=True)
    assert [(f.face_id, f.person_id) for f in sent] == [(ref, None), (auto, None)]


# --- merge --------------------------------------------------------------------------------


def test_merge_carries_faces_rejections_and_cover(conn):
    ana, bo, cy = person(conn, "Ana"), person(conn, "Bo"), person(conn, "Cy")
    ana_ref, bo_ref, bo_auto, bo_rejected, g1, g2 = face_photos(conn, 6)
    db.confirm_faces(conn, ana, [ana_ref])
    db.confirm_faces(conn, bo, [bo_ref])
    group_step(conn, regroup=True, joins=((bo_auto, bo),), groups=((g1, 0), (g2, 0)))
    group = face_state(conn, g1)[2]
    db.reject_faces(conn, bo, [bo_rejected])
    db.reject_group(conn, group, bo)
    db.set_cover_face(conn, bo, bo_ref)

    db.merge_people(conn, bo, ana)

    assert face_state(conn, bo_ref) == (ana, "confirmed", None)
    assert face_state(conn, bo_auto) == (ana, "auto", None)  # assignment kept
    assert rejections(conn) == {(bo_rejected, ana)}
    assert rejections(conn, "group_rejections", "group_id") == {(group, ana)}
    assert cover(conn, ana) == bo_ref  # Ana had none
    assert face_links(conn) == {
        (photo_of(conn, ana_ref), ana),
        (photo_of(conn, bo_ref), ana),
        (photo_of(conn, bo_auto), ana),
    }
    assert {p.name: p.photo_count for p in db.list_people(conn)} == {"Ana": 3}

    db.set_cover_face(conn, cy, ana_ref)
    db.merge_people(conn, ana, cy)
    assert cover(conn, cy) == ana_ref

    db.set_cover_face(conn, ana := person(conn, "Ana"), None)
    db.merge_people(conn, ana, cy)  # a source with no cover leaves the target's
    assert cover(conn, cy) == ana_ref


def test_merge_where_the_two_disagree_on_a_face(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    refs = face_photos(conn, 2)
    confirmed_for_ana, auto_rejected = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [refs[0], confirmed_for_ana])
    db.confirm_faces(conn, bo, [refs[1]])
    group_step(conn, regroup=True, joins=((auto_rejected, bo),))
    db.reject_faces(conn, bo, [confirmed_for_ana])  # Bo says it is not him
    conn.execute(
        "INSERT INTO face_rejections (face_id, person_id, created_at) VALUES (?, ?, 'z')",
        (auto_rejected, ana),
    )

    db.merge_people(conn, bo, ana)

    # The user confirmed one for Ana, so Bo's rejection goes; Ana's rejection beats an auto join.
    assert face_state(conn, confirmed_for_ana) == (ana, "confirmed", None)
    assert face_state(conn, auto_rejected) == (None, None, None)
    assert rejections(conn) == {(auto_rejected, ana)}
    assert (photo_of(conn, auto_rejected), ana) not in face_links(conn)
    assert (photo_of(conn, confirmed_for_ana), ana) in face_links(conn)


# --- a later group step -------------------------------------------------------------------


def test_name_merge_and_reject_survive_a_regroup(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    a1, a2, b1, x = face_photos(conn, 4)
    group_step(conn, regroup=True, groups=((a1, 0), (a2, 0), (b1, 1), (x, 1)))
    db.name_group(conn, face_state(conn, a1)[2], ana)
    db.confirm_faces(conn, bo, [b1])
    db.merge_people(conn, bo, ana)
    db.reject_faces(conn, ana, [x])

    # A reply that would put every face back in one group and join x to Ana.
    group_step(conn, regroup=True, joins=((x, ana),), groups=((a1, 0), (a2, 0), (b1, 0), (x, 0)))

    assert [face_state(conn, f) for f in (a1, a2, b1)] == [(ana, "confirmed", None)] * 3
    assert face_state(conn, x)[:2] == (None, None)
    assert [f.crop.face_id for f in db.person_faces(conn, ana, FACE_MODEL)] == [a1, a2, b1]
    assert {p.name for p in db.list_people(conn)} == {"Ana"}


def test_merge_drops_the_link_of_a_target_face_the_source_rejected(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    ref, auto_for_ana = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref])
    group_step(conn, regroup=True, joins=((auto_for_ana, ana),))
    db.reject_faces(conn, bo, [auto_for_ana])  # Bo was told it is not him
    assert (photo_of(conn, auto_for_ana), ana) in face_links(conn)

    db.merge_people(conn, bo, ana)

    assert face_state(conn, auto_for_ana) == (None, None, None)
    assert (photo_of(conn, auto_for_ana), ana) not in face_links(conn)
