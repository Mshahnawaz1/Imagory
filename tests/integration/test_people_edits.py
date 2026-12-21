"""Editing people (PRD §8.9): rename, merge, hide, delete, add and remove photos, and the two
resets back to the Takeout names. Later Takeout names must respect every edit."""

from __future__ import annotations

import pytest

from imagory import db
from tests.integration.test_people_db import add_photo, add_source, person_id


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "imagory.db")
    yield c
    c.close()


@pytest.fixture
def lib(conn):
    """Two sources. Photo a (source 1) has Anna and Bo, b (source 1) has Anna, c (source 2)
    has Anna. Returns photo ids and the file ids to feed Takeout names through."""
    s1, s2 = add_source(conn, "One"), add_source(conn, "Two")
    a, fa = add_photo(conn, s1, [("a.jpg", "ok")])
    b, fb = add_photo(conn, s1, [("b.jpg", "ok")])
    c, fc = add_photo(conn, s2, [("c.jpg", "ok")])
    takeout(conn, fa, "Anna", "Bo")
    takeout(conn, fb, "Anna")
    takeout(conn, fc, "Anna")
    return {"a": a, "b": b, "c": c, "fa": fa, "fb": fb, "fc": fc, "s1": s1, "s2": s2}


def takeout(conn, file_id, *names):
    db.set_photo_takeout_metadata(conn, file_id, names, None, False, None)


def people(conn):
    return {p.name: p.photo_count for p in db.list_people(conn)}


def photos_of(conn, name):
    return {
        r[0]
        for r in conn.execute(
            "SELECT pp.photo_id FROM photo_people pp JOIN people pe ON pe.id = pp.person_id "
            "WHERE pe.name = ?",
            (name,),
        )
    }


def test_rename_keeps_takeout_names_on_the_person(conn, lib):
    anna = person_id(conn, "Anna")
    db.rename_person(conn, anna, "Anna Smith")
    takeout(conn, lib["fa"], "anna")  # a later scan reads the old name again
    assert people(conn) == {"Anna Smith": 3, "Bo": 1}
    assert person_id(conn, "Anna Smith") == anna


def test_rename_to_an_existing_name_asks_to_merge(conn, lib):
    with pytest.raises(db.PersonExistsError) as err:
        db.rename_person(conn, person_id(conn, "Bo"), "anna")
    assert err.value.person_id == person_id(conn, "Anna")
    db.rename_person(conn, person_id(conn, "Bo"), "BO")  # a case change is not a clash
    assert "BO" in people(conn)
    with pytest.raises(db.PersonNameError):
        db.rename_person(conn, person_id(conn, "BO"), "  ")


def test_merge_moves_photos_and_names(conn, lib):
    bo, anna = person_id(conn, "Bo"), person_id(conn, "Anna")
    db.merge_people(conn, anna, bo)
    assert people(conn) == {"Bo": 3}
    s3 = add_source(conn, "Three")
    d, fd = add_photo(conn, s3, [("d.jpg", "ok")])
    takeout(conn, fd, "Anna")
    assert photos_of(conn, "Bo") == {lib["a"], lib["b"], lib["c"], d}
    assert person_id(conn, "Bo") == bo


def test_hidden_people_are_listed_but_not_shown_on_photos_or_found(conn, lib):
    db.set_person_hidden(conn, person_id(conn, "Bo"), True)
    assert [(p.name, p.hidden) for p in db.list_people(conn)] == [("Anna", False), ("Bo", True)]
    assert [p.name for p in db.people_for_photo(conn, lib["a"])] == ["Anna"]
    found = {g.photo_id for g in db.filtered_grid_photos(conn, db.PhotoFilter(text="bo"))}
    assert found == set()


def test_delete_keeps_the_name_from_coming_back(conn, lib):
    db.delete_person(conn, person_id(conn, "Anna"))
    takeout(conn, lib["fb"], "Anna")
    assert people(conn) == {"Bo": 1}
    assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 3
    # Typing the name again by hand brings the person back.
    anna = db.find_or_create_person(conn, "anna")
    takeout(conn, lib["fc"], "Anna")
    assert photos_of(conn, "anna") == {lib["c"]}
    assert person_id(conn, "anna") == anna


def test_removed_photo_is_not_linked_again(conn, lib):
    anna = person_id(conn, "Anna")
    assert db.remove_photos_from_person(conn, anna, [lib["a"], lib["a"]]) == 1
    takeout(conn, lib["fa"], "Anna")
    assert photos_of(conn, "Anna") == {lib["b"], lib["c"]}
    # Adding it by hand undoes the removal.
    assert db.add_photos_to_person(conn, anna, [lib["a"], lib["b"]]) == 1
    assert photos_of(conn, "Anna") == {lib["a"], lib["b"], lib["c"]}


def test_removing_a_photo_drops_every_link_to_the_person(conn, lib):
    anna = person_id(conn, "Anna")
    db.add_photos_to_person(conn, anna, [lib["a"]])  # now linked by Takeout and by hand
    db.remove_photos_from_person(conn, anna, [lib["a"]])
    assert lib["a"] not in photos_of(conn, "Anna")


def test_merge_keeps_removals_where_the_target_had_no_link(conn, lib):
    bo, anna = person_id(conn, "Bo"), person_id(conn, "Anna")
    db.remove_photos_from_person(conn, anna, [lib["c"]])
    db.remove_photos_from_person(conn, bo, [lib["a"]])
    db.merge_people(conn, anna, bo)
    takeout(conn, lib["fc"], "Anna")
    assert photos_of(conn, "Bo") == {lib["a"], lib["b"]}  # a came with Anna; c stays removed


def test_reset_source_restores_its_removed_links_through_current_names(conn, lib):
    anna = person_id(conn, "Anna")
    db.rename_person(conn, anna, "Anna Smith")
    db.remove_photos_from_person(conn, anna, [lib["a"], lib["c"]])
    db.reset_source_people(conn, lib["s1"])
    assert photos_of(conn, "Anna Smith") == {lib["a"], lib["b"]}  # c is in source 2
    db.delete_person(conn, person_id(conn, "Bo"))
    db.reset_source_people(conn, lib["s1"])
    assert "Bo" not in people(conn)  # deleting is not per source


def test_reset_all_undoes_name_edits_and_keeps_manual_links(conn, lib):
    anna, bo = person_id(conn, "Anna"), person_id(conn, "Bo")
    db.rename_person(conn, anna, "Anna Smith")
    db.rename_person(conn, anna, "A. Smith")
    db.set_person_hidden(conn, anna, True)
    db.remove_photos_from_person(conn, anna, [lib["b"]])
    carl = db.find_or_create_person(conn, "Carl")
    db.add_photos_to_person(conn, carl, [lib["a"]])
    db.merge_people(conn, bo, carl)
    db.reset_all_people(conn)
    assert people(conn) == {"Anna": 3, "Bo": 1, "Carl": 1}
    assert person_id(conn, "Anna") == anna  # renamed back, same person
    assert person_id(conn, "Carl") == carl  # a merge is split back; the target keeps its id
    assert not any(p.hidden for p in db.list_people(conn))


def test_reset_all_brings_back_deleted_people(conn, lib):
    db.delete_person(conn, person_id(conn, "Bo"))
    db.reset_all_people(conn)
    assert people(conn) == {"Anna": 3, "Bo": 1}
