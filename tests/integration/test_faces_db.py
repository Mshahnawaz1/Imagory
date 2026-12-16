"""Face storage (docs/face-recognition.md, "Migration 8"): the migration, the work list,
saving results, counts, runs, and deleting all face data."""

from __future__ import annotations

import sqlite3
import struct

import pytest

from imagory import db
from imagory.faces.protocol import DetectedItem, Face
from imagory.media import VIDEO_FORMAT
from tests.fs_snapshot import assert_unchanged, snapshot

MODEL = "yunet-2023mar+sface-2021dec"


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "imagory.db")
    yield c
    c.close()


def add_source(conn, root) -> int:
    root.mkdir(parents=True, exist_ok=True)
    return db.create_source(conn, str(root), root.name, "plain").id


def add_photo(conn, source_id, *copies, content_hash=None) -> int:
    """copies: (relative_path, status) per file. Returns the photo id."""
    n = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
    content_hash = content_hash or f"h{n}"
    photo_id = conn.execute(
        "INSERT INTO photos (content_hash) VALUES (?)", (content_hash,)
    ).lastrowid
    for path, status in copies:
        conn.execute(
            "INSERT INTO files (source_id, photo_id, relative_path, size, modified_time, "
            "content_hash, status, first_seen_at, last_seen_at) "
            "VALUES (?, ?, ?, 1, 1, ?, ?, 'z', 'z')",
            (source_id, photo_id, path, content_hash, status),
        )
    db.refresh_photos(conn, [photo_id])
    return photo_id


def face(seed: float = 0.5) -> Face:
    return Face(
        box=(0.1, 0.2, 0.3, 0.4),
        landmarks=(0.15, 0.3, 0.3, 0.3, 0.22, 0.4, 0.17, 0.5, 0.28, 0.5),
        score=0.9,
        quality=seed,
        embedding=struct.pack("<4e", seed, 0.5, 0.5, 0.5),
    )


def save(conn, *items):
    with db.transaction(conn):
        db.save_detected(conn, MODEL, items)


def work_ids(conn, limit=100):
    return [w.photo_id for w in db.face_work(conn, MODEL, limit)]


def person(conn, name) -> int:
    return conn.execute("INSERT INTO people (name) VALUES (?)", (name,)).lastrowid


def link(conn, photo_id, person_id, origin):
    conn.execute(
        "INSERT INTO photo_people (photo_id, person_id, origin) VALUES (?, ?, ?)",
        (photo_id, person_id, origin),
    )


def assign(conn, photo_id, person_id):
    """Give the photo's faces to a person, with the face link (what phase 4 will do)."""
    conn.execute(
        "UPDATE faces SET person_id = ?, assignment = 'auto' WHERE photo_id = ?",
        (person_id, photo_id),
    )
    link(conn, photo_id, person_id, "face")


def rows(conn, sql, *params):
    return [tuple(r) for r in conn.execute(sql, params)]


def names(conn):
    return {r[0] for r in conn.execute("SELECT name FROM people")}


# --- migration ----------------------------------------------------------------------------


def test_new_library_has_face_schema(conn):
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"faces", "face_groups", "face_rejections", "group_rejections"} <= tables
    assert {"face_scans", "face_runs"} <= tables
    columns = {r[1] for r in conn.execute("PRAGMA table_info(people)")}
    assert "cover_face_id" in columns


def test_baseline_7_library_migrates_and_keeps_its_data(tmp_path, monkeypatch):
    path = tmp_path / "imagory.db"
    with monkeypatch.context() as m:
        m.setattr(db.schema, "MIGRATIONS", [])
        m.setattr(db.schema, "SCHEMA_VERSION", db.BASELINE_VERSION)
        old = db.open_database(path)
    s = add_source(old, tmp_path / "src")
    p = add_photo(old, s, ("a.jpg", "ok"))
    old.execute("UPDATE photos SET favorite = 1 WHERE id = ?", (p,))
    album_id = db.create_album(old, "Trip")
    ana, bo = person(old, "Ana"), person(old, "Bo")
    link(old, p, ana, "takeout")
    link(old, p, bo, "manual")
    old.execute("INSERT INTO photo_people_removed (photo_id, person_id) VALUES (?, ?)", (p, ana))
    old.execute(
        "INSERT INTO person_aliases (name, person_id, kind) VALUES ('A', ?, 'renamed')", (ana,)
    )
    assert db.schema_version(old) == 7
    old.close()

    conn = db.open_database(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    assert db.photo_info(conn, p).favorite
    assert db.list_albums(conn)[0].id == album_id
    assert db.pinned_albums(conn) == []
    assert sorted(rows(conn, "SELECT person_id, origin FROM photo_people")) == [
        (ana, "takeout"),
        (bo, "manual"),
    ]
    assert conn.execute("SELECT COUNT(*) FROM photo_people_removed").fetchone()[0] == 1
    assert conn.execute("SELECT person_id FROM person_aliases").fetchone()[0] == ana
    assert db.list_people(conn)[0].photo_count == 1
    link(conn, p, ana, "face")  # the new origin is allowed
    indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"idx_photo_people_person_id", "idx_faces_photo_id", "idx_faces_person_id"} <= indexes
    assert {"idx_faces_model_group", "idx_face_rejections_person_id"} <= indexes
    assert "idx_faces_group_id" in indexes
    assert rows(conn, "PRAGMA foreign_key_check") == []
    conn.close()

    backup = sqlite3.connect(tmp_path / "imagory.db.bak")
    assert backup.execute("PRAGMA user_version").fetchone()[0] == 7
    assert backup.execute("SELECT COUNT(*) FROM photo_people").fetchone()[0] == 2
    backup.close()


def test_cover_face_and_faces_follow_their_rows(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    save(conn, DetectedItem(p, (face(),)))
    ana = person(conn, "Ana")
    face_id = conn.execute("SELECT id FROM faces").fetchone()[0]
    conn.execute("UPDATE people SET cover_face_id = ? WHERE id = ?", (face_id, ana))
    assign(conn, p, ana)
    db.delete_person(conn, ana)
    assert conn.execute("SELECT person_id FROM faces").fetchone()[0] is None
    db.delete_source(conn, s)
    assert conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM face_scans").fetchone()[0] == 0


# --- work list ----------------------------------------------------------------------------


def test_work_list_takes_ok_photos_on_online_sources_and_resumes(conn, tmp_path):
    src = tmp_path / "src"
    s = add_source(conn, src)
    offline = add_source(conn, tmp_path / "gone")
    (tmp_path / "gone").rmdir()
    a = add_photo(conn, s, ("a.jpg", "ok"))
    add_photo(conn, s, ("missing.jpg", "missing"))
    add_photo(conn, offline, ("o.jpg", "ok"))
    b = add_photo(conn, s, ("sub/b.jpg", "ok"))
    c = add_photo(conn, s, ("c.jpg", "ok"))
    (src / "keep.txt").write_text("x")
    before = snapshot(src)

    work = db.face_work(conn, MODEL, 2)
    assert [w.photo_id for w in work] == [a, b]
    assert work[1].path == src / "sub" / "b.jpg"
    assert work[1].content_hash == "h3"
    ahead = db.face_work(conn, MODEL, 2, after_id=work[-1].photo_id)
    assert [w.photo_id for w in ahead] == [c]  # the next batch, queued before saving
    save(conn, DetectedItem(a, (face(),)), DetectedItem(b, ()))
    assert work_ids(conn) == [c]  # a cancelled run picks up where it stopped
    save(conn, DetectedItem(c, ()))
    assert work_ids(conn) == []
    other = [w.photo_id for w in db.face_work(conn, "other", 100)]
    assert other == [a, b, c]  # each model has its own list
    assert_unchanged(src, before)


def test_duplicates_are_one_photo_and_use_the_primary_file(conn, tmp_path):
    first, second = add_source(conn, tmp_path / "one"), add_source(conn, tmp_path / "two")
    p = add_photo(conn, first, ("x.jpg", "ok"))
    conn.execute(
        "INSERT INTO files (source_id, photo_id, relative_path, size, modified_time, "
        "content_hash, status, first_seen_at, last_seen_at) "
        "VALUES (?, ?, 'y.jpg', 1, 1, 'h0', 'ok', 'z', 'z')",
        (second, p),
    )
    db.refresh_photos(conn, [p])
    [work] = db.face_work(conn, MODEL, 10)
    assert (work.photo_id, work.path) == (p, tmp_path / "one" / "x.jpg")
    x = conn.execute("SELECT id FROM files WHERE relative_path = 'x.jpg'").fetchone()[0]
    db.mark_missing(conn, [x])
    [work] = db.face_work(conn, MODEL, 10)
    assert work.path == tmp_path / "two" / "y.jpg"


def test_face_work_and_counts_exclude_videos(conn, tmp_path):
    source = add_source(conn, tmp_path / "mixed")
    videos = add_source(conn, tmp_path / "videos")
    still = add_photo(conn, source, ("a.jpg", "ok"))
    first_clip = add_photo(conn, source, ("b.mp4", "ok"))
    second_clip = add_photo(conn, videos, ("c.mov", "ok"))
    conn.execute(
        "UPDATE photos SET format = ? WHERE id IN (?, ?)", (VIDEO_FORMAT, first_clip, second_clip)
    )

    assert work_ids(conn) == [still]
    assert db.face_work(conn, MODEL, 100, source_id=videos) == []
    assert db.face_counts(conn, MODEL) == db.FaceCounts(photos=1, done=0, errors=0, faces=0)
    assert db.face_counts(conn, MODEL, videos) == db.FaceCounts(photos=0, done=0, errors=0, faces=0)
    assert db.face_counts_by_source(conn, MODEL) == {source: db.face_counts(conn, MODEL)}


def test_a_moved_file_keeps_its_faces(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    save(conn, DetectedItem(p, (face(),)))
    file_id = conn.execute("SELECT id FROM files").fetchone()[0]
    db.update_relative_paths(conn, [(file_id, "moved/a.jpg")])
    assert work_ids(conn) == []
    assert rows(conn, "SELECT photo_id FROM faces") == [(p,)]


# --- saving -------------------------------------------------------------------------------


def test_save_detected_stores_faces_as_given(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    f = face(0.25)
    save(conn, DetectedItem(p, (f, face())))
    row = conn.execute(
        "SELECT model_id, box_x, box_y, box_w, box_h, landmarks, score, quality, embedding, "
        "person_id, assignment, group_id, hidden FROM faces ORDER BY id LIMIT 1"
    ).fetchone()
    assert tuple(row) == (
        MODEL,
        *f.box,
        "[0.15, 0.3, 0.3, 0.3, 0.22, 0.4, 0.17, 0.5, 0.28, 0.5]",
        0.9,
        0.25,
        f.embedding,
        None,
        None,
        None,
        0,
    )
    scan = conn.execute("SELECT model_id, status, face_count, error FROM face_scans").fetchone()
    assert tuple(scan) == (MODEL, "ok", 2, None)


def test_saving_twice_replaces_faces_and_their_links(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    ana = person(conn, "Ana")
    link(conn, p, ana, "manual")
    save(conn, DetectedItem(p, (face(), face())))
    assign(conn, p, ana)
    save(conn, DetectedItem(p, (face(0.75),)))
    assert rows(conn, "SELECT quality FROM faces") == [(0.75,)]
    assert rows(conn, "SELECT face_count FROM face_scans") == [(1,)]
    assert rows(conn, "SELECT origin FROM photo_people") == [("manual",)]


def test_other_models_faces_are_kept(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    with db.transaction(conn):
        db.save_detected(conn, "other", [DetectedItem(p, (face(),))])
    save(conn, DetectedItem(p, ()))
    assert rows(conn, "SELECT model_id FROM faces") == [("other",)]


def test_a_photo_deleted_during_the_batch_is_skipped(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    save(conn, DetectedItem(p + 1, (face(),)), DetectedItem(p, ()))
    assert rows(conn, "SELECT photo_id FROM face_scans") == [(p,)]


def test_errors_are_counted_and_retried(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    a = add_photo(conn, s, ("a.jpg", "ok"))
    b = add_photo(conn, s, ("b.jpg", "ok"))
    c = add_photo(conn, s, ("c.jpg", "ok"))
    add_photo(conn, s, ("gone.jpg", "missing"))
    save(
        conn,
        DetectedItem(a, (face(), face())),
        DetectedItem(b, (), error="cannot identify image file"),
    )
    assert db.face_counts(conn, MODEL) == db.FaceCounts(photos=3, done=1, errors=1, faces=2)
    assert conn.execute("SELECT error FROM face_scans WHERE photo_id = ?", (b,)).fetchone()[0] == (
        "cannot identify image file"
    )
    assert work_ids(conn) == [c]
    assert db.clear_face_errors(conn, MODEL) == 1
    assert work_ids(conn) == [b, c]
    assert db.face_counts(conn, MODEL) == db.FaceCounts(photos=3, done=1, errors=0, faces=2)
    assert db.face_counts(conn, "other") == db.FaceCounts(photos=3, done=0, errors=0, faces=0)


def test_face_runs_are_recorded(conn):
    run = db.start_face_run(conn, MODEL, "detect")
    db.finish_face_run(conn, run, "done", photos=5, faces=7, errors=1)
    row = conn.execute(
        "SELECT model_id, kind, status, photos, faces, errors, finished_at FROM face_runs"
    ).fetchone()
    assert tuple(row)[:6] == (MODEL, "detect", "done", 5, 7, 1)
    assert row["finished_at"].endswith("Z")


# --- delete all face data -----------------------------------------------------------------


def test_delete_all_face_data_keeps_takeout_and_manual_people(conn, tmp_path):
    s = add_source(conn, tmp_path / "src")
    p = add_photo(conn, s, ("a.jpg", "ok"))
    q = add_photo(conn, s, ("b.jpg", "ok"))
    save(conn, DetectedItem(p, (face(),)), DetectedItem(q, (face(),)))
    file_p = conn.execute("SELECT id FROM files WHERE photo_id = ?", (p,)).fetchone()[0]
    db.set_photo_takeout_metadata(conn, file_p, ["Ana"], None, False, None)
    ana = conn.execute("SELECT id FROM people WHERE name = 'Ana'").fetchone()[0]
    bo, cy, dee = person(conn, "Bo"), person(conn, "Cy"), person(conn, "Dee")
    ed, flo = person(conn, "Ed"), person(conn, "Flo")
    link(conn, q, bo, "manual")
    for someone in (ana, bo, cy, dee, ed, flo):
        assign(conn, q, someone)
    # Dee: the user removed one of her photos. Ed: renamed away from a Takeout name.
    conn.execute("INSERT INTO photo_people_removed (photo_id, person_id) VALUES (?, ?)", (p, dee))
    db.set_photo_takeout_metadata(conn, file_p, ["Edd"], None, False, None)
    db.merge_people(
        conn, conn.execute("SELECT id FROM people WHERE name = 'Edd'").fetchone()[0], ed
    )
    conn.execute("DELETE FROM photo_people WHERE person_id = ? AND origin = 'takeout'", (ed,))
    db.rename_person(conn, flo, "Florence")  # Flo is only an alias of a face-only person
    conn.execute("INSERT INTO face_groups (model_id, created_at) VALUES (?, 'z')", (MODEL,))
    conn.execute("INSERT INTO face_rejections SELECT id, ?, 'z' FROM faces LIMIT 1", (bo,))
    conn.execute("INSERT INTO group_rejections VALUES (1, ?)", (bo,))
    db.start_face_run(conn, MODEL, "detect")
    assert [name for _, name in db.face_only_people(conn)] == ["Cy", "Florence"]

    with db.transaction(conn):
        deleted = db.delete_all_face_data(conn)

    assert deleted == ["Cy", "Florence"]
    assert names(conn) == {"Ana", "Bo", "Dee", "Ed"}
    for table in ("faces", "face_groups", "face_rejections", "group_rejections"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    assert conn.execute("SELECT COUNT(*) FROM face_scans").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM face_runs").fetchone()[0] == 0
    links = {tuple(r) for r in conn.execute("SELECT photo_id, person_id, origin FROM photo_people")}
    assert links == {(p, ana, "takeout"), (q, bo, "manual")}
    assert rows(conn, "SELECT name FROM person_aliases") == [("Edd",)]
    assert work_ids(conn) == [p, q]


def test_delete_all_face_data_on_an_empty_library(conn):
    assert db.delete_all_face_data(conn) == []


def test_work_counts_and_retry_can_be_limited_to_one_source(conn, tmp_path):
    one, two = add_source(conn, tmp_path / "one"), add_source(conn, tmp_path / "two")
    a = add_photo(conn, one, ("a.jpg", "ok"))
    b = add_photo(conn, one, ("b.jpg", "ok"))
    c = add_photo(conn, two, ("c.jpg", "ok"))
    save(conn, DetectedItem(a, (face(),)), DetectedItem(b, (), error="bad"), DetectedItem(c, ()))

    assert [w.photo_id for w in db.face_work(conn, "other", 100, source_id=two)] == [c]
    assert db.face_counts(conn, MODEL, one) == db.FaceCounts(photos=2, done=1, errors=1, faces=1)
    assert db.face_counts(conn, MODEL, two) == db.FaceCounts(photos=1, done=1, errors=0, faces=0)
    assert db.face_counts_by_source(conn, MODEL) == {
        one: db.FaceCounts(photos=2, done=1, errors=1, faces=1),
        two: db.FaceCounts(photos=1, done=1, errors=0, faces=0),
    }

    save(conn, DetectedItem(c, (), error="bad too"))
    assert db.clear_face_errors(conn, MODEL, one) == 1  # the other source's error stays
    assert work_ids(conn) == [b]
    assert db.face_counts(conn, MODEL, two).errors == 1
