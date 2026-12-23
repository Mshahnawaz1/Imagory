"""Face groups and faces given to people (docs/face-recognition.md, "Clustering" and "Link
to People"): what a group step sends, how its result is applied (also after edits made while
the helper worked), the people edits on faces, and the reads for the UI."""

from __future__ import annotations

from pathlib import Path

import pytest

from imagory import db
from imagory.db import faces as faces_db
from imagory.faces.assign import FacePlacement, GroupingPlan
from imagory.faces.suggest import GroupPhoto
from tests.db_helpers import (
    FACE_MODEL,
    add_face_photo,
    embedding,
    face_links,
    face_photos,
    face_state,
    finish_group_step,
    group_step,
    start_group_step,
)

E = embedding(0.5, 0.5)


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "imagory.db")
    yield c
    c.close()


def person(conn, name) -> int:
    return db.find_or_create_person(conn, name)


def photo_of(conn, face_id) -> int:
    return conn.execute("SELECT photo_id FROM faces WHERE id = ?", (face_id,)).fetchone()[0]


def group_of(conn, face_id):
    return face_state(conn, face_id)[2]


def group_ids(conn) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM face_groups ORDER BY id")]


def apply(conn, *placements, new_groups=0, regroup=True):
    with db.transaction(conn):
        db.apply_grouping(conn, FACE_MODEL, GroupingPlan(regroup, placements, new_groups))


# --- what a step sends --------------------------------------------------------------------


def test_regroup_sends_references_then_every_face_not_confirmed(conn):
    ana = person(conn, "Ana")
    ref, auto, grouped, free, hidden, rejected = face_photos(conn, 6)
    db.confirm_faces(conn, ana, [ref])
    apply(conn, FacePlacement(auto, ana, None), FacePlacement(grouped, None, -1), new_groups=1)
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    db.reject_faces(conn, ana, [rejected])

    sent = db.grouping_faces(conn, FACE_MODEL, regroup=True)

    assert [(f.face_id, f.person_id, f.group_id, f.rejected) for f in sent] == [
        (ref, ana, None, ()),
        (auto, None, None, ()),  # auto faces are placed afresh
        (grouped, None, group_of(conn, grouped), ()),
        (free, None, None, ()),
        (rejected, None, None, (ana,)),
    ]
    assert sent[0].embedding == E


def test_references_are_the_50_best_confirmed_faces_per_person(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    best = add_face_photo(conn, (E, 0.9))[1][0]
    many = face_photos(conn, 52, quality=0.5)
    worst = add_face_photo(conn, (E, 0.1))[1][0]
    db.confirm_faces(conn, ana, [worst, *many, best])
    bo_face = face_photos(conn, 1)[0]
    db.confirm_faces(conn, bo, [bo_face])
    other_model = add_face_photo(conn, (E, 1.0), model_id="other")[1][0]
    db.confirm_faces(conn, ana, [other_model])

    refs = [f for f in db.grouping_faces(conn, FACE_MODEL, regroup=True) if f.person_id]

    ana_refs = [f.face_id for f in refs if f.person_id == ana]
    assert ana_refs == [best, *many[:49]]  # quality first, then the lowest ids
    assert [f.face_id for f in refs if f.person_id == bo] == [bo_face]


def test_incremental_sends_grouped_faces_and_new_ones_only(conn, monkeypatch):
    old_free, old_grouped = face_photos(conn, 2)
    group_step(conn, regroup=True, groups=((old_grouped, 0), (old_free, 0)))
    conn.execute("UPDATE faces SET group_id = NULL WHERE id = ?", (old_free,))
    monkeypatch.setattr(faces_db, "utc_now", lambda: "2000-01-01T00:00:00.000000Z")
    new = face_photos(conn, 1)[0]

    sent = db.grouping_faces(conn, FACE_MODEL, regroup=False)

    assert [(f.face_id, f.group_id) for f in sent] == [
        (old_grouped, group_of(conn, old_grouped)),
        (new, None),
    ]


def test_incremental_with_no_step_yet_sends_every_free_face(conn):
    a, b = face_photos(conn, 2)
    assert [f.face_id for f in db.grouping_faces(conn, FACE_MODEL, regroup=False)] == [a, b]


def test_upgrading_reconsiders_unnamed_faces_and_keeps_confirmed_people(tmp_path, monkeypatch):
    path = tmp_path / "imagory.db"
    with monkeypatch.context() as before_migration:
        before_migration.setattr(db.schema, "SCHEMA_VERSION", 10)
        conn = db.open_database(path)
        unnamed, confirmed = face_photos(conn, 2)
        ana = person(conn, "Ana")
        db.confirm_faces(conn, ana, [confirmed])
        run = db.start_face_run(conn, FACE_MODEL, "group")
        db.finish_face_run(conn, run, "done", 0, 1, 0)
        conn.close()

    conn = db.open_database(path)
    try:
        sent = db.grouping_faces(conn, FACE_MODEL, regroup=False)
        assert [(f.face_id, f.person_id) for f in sent] == [(confirmed, ana), (unnamed, None)]
        group_step(conn, regroup=False)
        remaining = db.grouping_faces(conn, FACE_MODEL, regroup=False)
        assert [f.face_id for f in remaining] == [confirmed]
        assert face_state(conn, confirmed) == (ana, "confirmed", None)
    finally:
        conn.close()


def test_unassigned_faces_and_the_last_regroup(conn):
    ana = person(conn, "Ana")
    a, b, c = face_photos(conn, 3)
    db.confirm_faces(conn, ana, [a])
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (b,))
    assert db.unassigned_faces(conn, FACE_MODEL) == 1
    assert db.last_regroup_faces(conn, FACE_MODEL) is None
    group_step(conn, regroup=True)
    group_step(conn, regroup=False)  # incremental steps don't count
    assert db.last_regroup_faces(conn, FACE_MODEL) == 1
    assert db.last_regroup_faces(conn, "other") is None
    assert c


# --- applying a step ----------------------------------------------------------------------


def test_a_step_groups_faces_and_joins_people_with_face_links(conn):
    ana = person(conn, "Ana")
    ref, joins, g1, g2, alone = face_photos(conn, 5)
    db.confirm_faces(conn, ana, [ref])

    group_step(conn, regroup=True, joins=((joins, ana),), groups=((g1, 0), (g2, 0)))

    assert face_state(conn, joins) == (ana, "auto", None)
    group = group_of(conn, g1)
    assert group is not None and group_of(conn, g2) == group
    assert face_state(conn, alone) == (None, None, None)
    assert group_ids(conn) == [group]
    assert face_links(conn) == {(photo_of(conn, ref), ana), (photo_of(conn, joins), ana)}
    assert [p.name for p in db.list_people(conn)] == ["Ana"]


def test_group_ids_stay_stable_across_regroups(conn):
    a, b, c, d = face_photos(conn, 4)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0), (c, 1), (d, 1)))
    first, second = group_of(conn, a), group_of(conn, c)
    e = face_photos(conn, 1)[0]
    # The helper numbers groups afresh; most of each old group is still together.
    group_step(conn, regroup=True, groups=((a, 1), (b, 1), (e, 1), (c, 0), (d, 0)))
    assert [group_of(conn, f) for f in (a, b, e, c, d)] == [first] * 3 + [second] * 2
    assert group_ids(conn) == [first, second]


def test_an_auto_face_that_loses_its_person_loses_its_link(conn):
    ana = person(conn, "Ana")
    ref, f = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref])
    group_step(conn, regroup=True, joins=((f, ana),))
    assert (photo_of(conn, f), ana) in face_links(conn)
    group_step(conn, regroup=True)  # the helper no longer joins it
    assert face_state(conn, f) == (None, None, None)
    assert face_links(conn) == {(photo_of(conn, ref), ana)}


def test_a_removed_photo_blocks_the_face_link_of_an_auto_join(conn):
    ana = person(conn, "Ana")
    ref, f = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [ref])
    conn.execute(
        "INSERT INTO photo_people_removed (photo_id, person_id) VALUES (?, ?)",
        (photo_of(conn, f), ana),
    )
    group_step(conn, regroup=True, joins=((f, ana),))
    assert face_state(conn, f) == (ana, "auto", None)
    assert face_links(conn) == {(photo_of(conn, ref), ana)}


def test_groups_left_empty_are_deleted(conn):
    a, b = face_photos(conn, 2)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0)))
    other = add_face_photo(conn, (E, 0.5), model_id="other")[1][0]
    conn.execute("INSERT INTO face_groups (model_id, created_at) VALUES ('other', 'z')")
    conn.execute("UPDATE faces SET group_id = last_insert_rowid() WHERE id = ?", (other,))
    group_step(conn, regroup=True)
    assert group_ids(conn) == [group_of(conn, other)]  # another model's groups are kept


def test_confirmed_faces_and_rejections_hold_through_regroups(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    ref, f, g = face_photos(conn, 3)
    db.confirm_faces(conn, ana, [ref])
    db.reject_faces(conn, bo, [f])
    db.confirm_faces(conn, bo, [g])
    # A misbehaving reply: it moves a reference and joins a face to a rejected person.
    apply(
        conn,
        FacePlacement(ref, bo, None),
        FacePlacement(f, bo, None),
        FacePlacement(g, None, -1),
        new_groups=1,
    )
    assert face_state(conn, ref) == (ana, "confirmed", None)
    assert face_state(conn, f) == (None, None, None)
    assert face_state(conn, g) == (bo, "confirmed", None)
    assert group_ids(conn) == []


# --- applying after edits made while the helper worked ------------------------------------


def test_apply_respects_edits_made_while_the_helper_worked(conn):
    ana, bo, cy = person(conn, "Ana"), person(conn, "Bo"), person(conn, "Cy")
    refs = face_photos(conn, 3)
    for someone, ref in zip((ana, bo, cy), refs, strict=True):
        db.confirm_faces(conn, someone, [ref])
    confirmed, rejected, orphan, hidden, gone, grouped, kept = face_photos(conn, 7)
    group_step(conn, regroup=True, groups=((grouped, 0), (kept, 0)))
    old_group = group_of(conn, grouped)

    run, sent = start_group_step(conn, regroup=True)
    db.confirm_faces(conn, cy, [confirmed])
    db.reject_faces(conn, ana, [rejected])
    db.delete_person(conn, bo)
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    conn.execute("DELETE FROM faces WHERE id = ?", (gone,))
    db.name_group(conn, old_group, cy)  # the group the plan keeps is gone
    db.reject_faces(conn, cy, [grouped, kept])
    finish_group_step(
        conn,
        run,
        sent,
        regroup=True,
        joins=((confirmed, ana), (rejected, ana), (orphan, bo), (hidden, ana), (gone, ana)),
        groups=((grouped, 0), (kept, 0)),
    )

    assert face_state(conn, confirmed) == (cy, "confirmed", None)
    assert face_state(conn, rejected) == (None, None, None)
    assert face_state(conn, orphan) == (None, None, None)
    assert face_state(conn, hidden) == (None, None, None)
    new_group = group_of(conn, grouped)
    assert new_group is not None and group_of(conn, kept) == new_group
    assert group_ids(conn) == [new_group]
    assert face_links(conn) == {
        (photo_of(conn, refs[0]), ana),
        (photo_of(conn, refs[2]), cy),
        (photo_of(conn, confirmed), cy),
    }


def test_faces_found_while_the_helper_worked_are_left_for_the_next_step(conn):
    a = face_photos(conn, 1)[0]
    run, sent = start_group_step(conn, regroup=False)
    b = face_photos(conn, 1)[0]
    finish_group_step(conn, run, sent, regroup=False)
    assert [f.face_id for f in db.grouping_faces(conn, FACE_MODEL, regroup=False)] == [b]
    assert a


def test_a_new_group_never_takes_over_a_kept_group_that_is_gone(conn):
    a, b, c, d = face_photos(conn, 4)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0)))
    gone = group_of(conn, a)
    conn.execute("UPDATE faces SET group_id = NULL")
    conn.execute("DELETE FROM face_groups")
    # -1 is made first and may reuse the gone id; the kept key must still get its own group.
    apply(
        conn,
        FacePlacement(c, None, -1),
        FacePlacement(d, None, -1),
        FacePlacement(a, None, gone),
        FacePlacement(b, None, gone),
        new_groups=1,
    )
    assert group_of(conn, c) == group_of(conn, d)
    assert group_of(conn, a) == group_of(conn, b) != group_of(conn, c)
    assert len(group_ids(conn)) == 2


# --- people edits on faces ----------------------------------------------------------------


def test_confirm_drops_the_rejection_and_the_removed_photo(conn):
    ana = person(conn, "Ana")
    f = face_photos(conn, 1)[0]
    photo = photo_of(conn, f)
    db.reject_faces(conn, ana, [f])
    db.remove_photos_from_person(conn, ana, [photo])
    db.confirm_faces(conn, ana, [f])
    assert face_state(conn, f) == (ana, "confirmed", None)
    assert conn.execute("SELECT COUNT(*) FROM face_rejections").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM photo_people_removed").fetchone()[0] == 0
    assert face_links(conn) == {(photo, ana)}


def test_reject_faces_clears_only_that_persons_faces(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    mine, theirs = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [mine])
    db.confirm_faces(conn, bo, [theirs])
    db.reject_faces(conn, ana, [mine, theirs])
    assert face_state(conn, mine) == (None, None, None)
    assert face_state(conn, theirs) == (bo, "confirmed", None)
    assert face_links(conn) == {(photo_of(conn, theirs), bo)}
    rejections = conn.execute("SELECT face_id, person_id FROM face_rejections ORDER BY face_id")
    assert [tuple(r) for r in rejections] == [(mine, ana), (theirs, ana)]


def test_name_group_confirms_its_free_faces_and_deletes_it(conn):
    ana = person(conn, "Ana")
    a, b, hidden = face_photos(conn, 3)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0), (hidden, 0)))
    group = group_of(conn, a)
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    db.name_group(conn, group, ana)
    assert [face_state(conn, f) for f in (a, b)] == [(ana, "confirmed", None)] * 2
    assert face_state(conn, hidden) == (None, None, None)
    assert group_ids(conn) == []
    assert {p.name: p.photo_count for p in db.list_people(conn)} == {"Ana": 2}


def test_group_rejections_hiding_and_covers(conn):
    ana = person(conn, "Ana")
    a, b = face_photos(conn, 2)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0)))
    group = group_of(conn, a)
    db.reject_group(conn, group, ana)
    db.reject_group(conn, group, ana)
    assert db.group_rejected_people(conn, FACE_MODEL) == {group: {ana}}
    assert db.group_rejected_people(conn, "other") == {}
    db.set_group_hidden(conn, group, True)
    assert db.list_face_groups(conn, FACE_MODEL)[0].hidden
    db.set_group_hidden(conn, group, False)
    assert not db.list_face_groups(conn, FACE_MODEL)[0].hidden
    db.confirm_faces(conn, ana, [a, b])
    db.set_cover_face(conn, ana, b)
    assert db.cover_faces(conn, FACE_MODEL)[ana].face_id == b
    db.set_cover_face(conn, ana, None)
    assert db.cover_faces(conn, FACE_MODEL)[ana].face_id == a


# --- reads for the UI ---------------------------------------------------------------------


def test_list_face_groups_counts_free_faces_and_picks_the_best_cover(conn):
    ana = person(conn, "Ana")
    photo, (a, b) = add_face_photo(conn, (E, 0.4), (E, 0.8))
    c, d, e, taken = face_photos(conn, 4)
    group_step(conn, regroup=True, groups=((a, 0), (b, 0), (c, 0), (taken, 0), (d, 1), (e, 1)))
    db.confirm_faces(conn, ana, [taken])
    big, small = group_of(conn, a), group_of(conn, d)

    groups = db.list_face_groups(conn, FACE_MODEL)

    assert [(g.id, g.faces, g.photos, g.cover.face_id) for g in groups] == [
        (big, 3, 2, b),
        (small, 2, 2, d),
    ]
    cover = groups[0].cover
    assert (cover.photo_id, cover.model_id, cover.index) == (photo, FACE_MODEL, 1)
    assert cover.path == Path("/x/faces/p/0.jpg")
    assert cover.box == (0.1, 0.1, 0.2, 0.2)
    assert len(cover.content_hash) == 32
    assert db.list_face_groups(conn, "other") == []


def test_face_crops_keep_the_order_given_and_skip_gone_faces(conn):
    _, (a, b) = add_face_photo(conn, (E, 0.5), (E, 0.5))
    crops = db.face_crops(conn, [b, a, 9999])
    assert [(c.face_id, c.index) for c in crops] == [(b, 1), (a, 0)]
    assert db.face_crops(conn, []) == []


def test_group_suggestion_photos_carry_face_counts_and_takeout_people(conn):
    photo, (a, a2) = add_face_photo(conn, (E, 0.5), (E, 0.5))
    single, (b,) = add_face_photo(conn, (E, 0.5))
    group_step(conn, regroup=True, groups=((a, 0), (a2, 0), (b, 0)))
    file_id = conn.execute("SELECT primary_file_id FROM photos WHERE id = ?", (photo,)).fetchone()
    db.set_photo_takeout_metadata(conn, file_id[0], ["Ana", "Bo"], None, False, None)
    bo = person(conn, "Bo")
    db.add_photos_to_person(conn, bo, [single])  # a manual link is not a Takeout name
    ana = person(conn, "Ana")

    assert db.group_suggestion_photos(conn, FACE_MODEL) == {
        group_of(conn, a): [GroupPhoto(2, frozenset({ana, bo})), GroupPhoto(1, frozenset())]
    }


def test_person_faces_and_covers(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    ref_low, ref_high, auto_best, hidden = face_photos(conn, 4)
    conn.execute("UPDATE faces SET quality = 0.9 WHERE id IN (?, ?)", (ref_high, auto_best))
    db.confirm_faces(conn, ana, [ref_low, ref_high, hidden])
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    bo_ref, bo_auto = face_photos(conn, 2)
    db.confirm_faces(conn, bo, [bo_ref])
    group_step(conn, regroup=True, joins=((auto_best, ana), (bo_auto, bo)))
    conn.execute("UPDATE faces SET person_id = ?, assignment = 'auto' WHERE id = ?", (bo, bo_ref))

    listed = db.person_faces(conn, ana, FACE_MODEL)
    assert [(f.crop.face_id, f.assignment) for f in listed] == [
        (ref_high, "confirmed"),
        (ref_low, "confirmed"),
        (auto_best, "auto"),
    ]
    covers = db.cover_faces(conn, FACE_MODEL)
    assert covers[ana].face_id == ref_high  # confirmed beats a better auto face
    assert covers[bo].face_id == bo_ref  # only auto faces: the best one
    db.set_cover_face(conn, ana, hidden)
    assert db.cover_faces(conn, FACE_MODEL)[ana].face_id == ref_high  # a hidden cover is skipped
    db.set_cover_face(conn, ana, bo_auto)
    assert db.cover_faces(conn, FACE_MODEL)[ana].face_id == ref_high  # no longer theirs
    db.set_cover_face(conn, ana, auto_best)
    assert db.cover_faces(conn, FACE_MODEL)[ana].face_id == auto_best


def test_review_faces_sends_references_and_unrejected_free_faces(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    ref, bo_ref, free, rejected, hidden = face_photos(conn, 5)
    db.confirm_faces(conn, ana, [ref])
    db.confirm_faces(conn, bo, [bo_ref])
    db.reject_faces(conn, ana, [rejected])
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    sent = db.review_faces(conn, ana, FACE_MODEL)
    assert [(f.face_id, f.person_id) for f in sent] == [(ref, ana), (free, None)]


def test_review_only_targets_visible_people_with_confirmed_faces(conn):
    ana = person(conn, "Ana")
    ref, _free = face_photos(conn, 2)
    group_step(conn, regroup=True, joins=((ref, ana),))
    assert db.review_faces(conn, ana, FACE_MODEL) == []
    db.confirm_faces(conn, ana, [ref])
    db.set_person_hidden(conn, ana, True)
    assert db.review_faces(conn, ana, FACE_MODEL) == []


def test_review_omits_hidden_groups_and_groups_rejected_for_the_person(conn):
    ana = person(conn, "Ana")
    ref, a, b, c, d, e, f, free = face_photos(conn, 8)
    db.confirm_faces(conn, ana, [ref])
    group_step(conn, regroup=True, groups=((a, 0), (b, 0), (c, 1), (d, 1), (e, 2), (f, 2)))
    db.set_group_hidden(conn, group_of(conn, a), True)
    db.reject_group(conn, group_of(conn, c), ana)
    db.reject_faces(conn, ana, [e])

    assert [v.face_id for v in db.review_faces(conn, ana, FACE_MODEL)] == [ref, free]


def test_review_does_not_name_a_group_that_changed_since_the_preview(conn):
    ana = person(conn, "Ana")
    ref, a, b = face_photos(conn, 3)
    db.confirm_faces(conn, ana, [ref])
    group_step(conn, regroup=True, groups=((a, 0), (b, 0)))
    (crop,) = db.face_crops(conn, [a])
    suggestion = db.FaceSuggestion(crop, (a, b), group_of(conn, a))
    db.hide_faces(conn, [b])

    assert db.save_face_review(conn, ana, FACE_MODEL, [suggestion], []) == 0
    assert face_state(conn, a) == (None, None, suggestion.group_id)


# --- the viewer's faces -------------------------------------------------------------------


def test_photo_faces_lists_unhidden_faces_left_to_right(conn):
    ana, bo = person(conn, "Ana"), person(conn, "Bo")
    photo, (right, left, middle, hidden, unnamed) = add_face_photo(conn, *[(E, 0.5)] * 5)
    for face_id, x in ((right, 0.7), (left, 0.1), (middle, 0.4), (hidden, 0.2), (unnamed, 0.5)):
        conn.execute("UPDATE faces SET box_x = ? WHERE id = ?", (x, face_id))
    conn.execute("UPDATE faces SET hidden = 1 WHERE id = ?", (hidden,))
    db.confirm_faces(conn, ana, [left])
    group_step(conn, regroup=True, joins=((middle, ana),))
    db.confirm_faces(conn, bo, [right])
    db.set_person_hidden(conn, bo, True)  # a hidden person shows as Unnamed
    add_face_photo(conn, (E, 0.5), model_id="other")

    faces = db.photo_faces(conn, photo, FACE_MODEL)

    assert faces == [
        db.PhotoFace(left, (0.1, 0.1, 0.2, 0.2), ana, "Ana", "confirmed"),
        db.PhotoFace(middle, (0.4, 0.1, 0.2, 0.2), ana, "Ana", "auto"),
        db.PhotoFace(unnamed, (0.5, 0.1, 0.2, 0.2), None, None, None),
        db.PhotoFace(right, (0.7, 0.1, 0.2, 0.2), None, None, None),
    ]
    assert db.photo_faces(conn, photo, "other") == []


def test_hide_faces_takes_the_face_out_of_its_person_group_and_photo(conn):
    ana = person(conn, "Ana")
    photo, (named, other) = add_face_photo(conn, (E, 0.5), (E, 0.5))
    grouped, kept = face_photos(conn, 2)
    db.confirm_faces(conn, ana, [named])
    group_step(conn, regroup=True, groups=((grouped, 0), (kept, 0)))
    assert (photo, ana) in face_links(conn)

    db.hide_faces(conn, [named, grouped])

    assert face_state(conn, named) == (None, None, None)
    assert face_state(conn, grouped) == (None, None, None)
    assert (photo, ana) not in face_links(conn)
    assert [f.face_id for f in db.photo_faces(conn, photo, FACE_MODEL)] == [other]
    assert db.person_faces(conn, ana, FACE_MODEL) == []
    assert [g.faces for g in db.list_face_groups(conn, FACE_MODEL)] == [1]
    for regroup in (True, False):
        sent = {f.face_id for f in db.grouping_faces(conn, FACE_MODEL, regroup)}
        assert not sent & {named, grouped}


# --- face links and delete all face data --------------------------------------------------


def test_redetecting_a_photo_drops_its_face_links(conn):
    ana = person(conn, "Ana")
    photo, (f,) = add_face_photo(conn, (E, 0.5))
    db.confirm_faces(conn, ana, [f])
    with db.transaction(conn):
        db.save_detected(conn, FACE_MODEL, [])  # nothing saved, nothing changed
    assert face_links(conn) == {(photo, ana)}
    db.sync_face_links(conn, [photo])
    assert face_links(conn) == {(photo, ana)}
    conn.execute("DELETE FROM faces WHERE id = ?", (f,))
    db.sync_face_links(conn, [photo])
    assert face_links(conn) == set()


def test_delete_all_face_data_after_grouping_keeps_takeout_and_manual_people(conn):
    photo, (a,) = add_face_photo(conn, (E, 0.5))
    other, (b, c) = add_face_photo(conn, (E, 0.5), (E, 0.5))
    file_id = conn.execute("SELECT primary_file_id FROM photos WHERE id = ?", (photo,)).fetchone()
    db.set_photo_takeout_metadata(conn, file_id[0], ["Ana"], None, False, None)
    ana, bo, cy = person(conn, "Ana"), person(conn, "Bo"), person(conn, "Cy")
    db.add_photos_to_person(conn, bo, [other])
    db.confirm_faces(conn, ana, [a])
    db.confirm_faces(conn, cy, [b])
    group_step(conn, regroup=True, joins=((c, bo),))

    with db.transaction(conn):
        assert db.delete_all_face_data(conn) == ["Cy"]

    links = {tuple(r) for r in conn.execute("SELECT photo_id, person_id, origin FROM photo_people")}
    assert links == {(photo, ana, "takeout"), (other, bo, "manual")}


def test_person_meant_by_finds_a_name_an_alias_and_people_without_photos(conn):
    ana = person(conn, "Ana")
    db.rename_person(conn, ana, "Anna")
    bo = person(conn, "Bo")
    db.set_person_hidden(conn, bo, True)
    gone = person(conn, "Cy")
    db.delete_person(conn, gone)

    assert db.person_meant_by(conn, " anna ").id == ana  # own name, any case, trimmed
    assert db.person_meant_by(conn, "ANA").id == ana  # alias of the old name
    found = db.person_meant_by(conn, "bo")  # hidden and no visible photos
    assert (found.id, found.hidden, found.photo_count) == (bo, True, 0)
    assert db.person_meant_by(conn, "Cy") is None  # a deleted person's alias means nobody
    assert db.person_meant_by(conn, "Dee") is None
