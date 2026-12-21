"""Integration tests: scan generated fixture folders into a temporary library (PRD §7.5)."""

import os
from pathlib import Path

import pytest

from imagory import db, paths, sources, thumbs
from imagory.metadata import CameraInfo
from imagory.scanner import Scanner
from tests.imaging import make_image


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """Every file and folder under ``root`` with its size and modified time."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            st = p.stat()
            snap[p.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
    return snap


@pytest.fixture
def source_dir(tmp_path):
    src = tmp_path / "photos"
    make_image(src / "2019" / "a.jpg", (300, 200), taken="2019:01:31 23:59:59")
    make_image(src / "2019" / "b.JPG", (200, 300), taken="2019:02:01 10:00:00", orientation=6)
    make_image(src / "2020" / "c.png", (120, 80))
    make_image(src / "2020" / "deep" / "d.gif", (50, 50))
    make_image(src / "e.heic", (64, 64))
    (src / "notes.txt").write_text("not a photo")
    (src / "raw.dng").write_bytes(b"\x00" * 10)
    make_image(src / ".hidden" / "skip.jpg")
    return src


@pytest.fixture
def lib(library):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    yield root, conn
    conn.close()


def thumb_of(conn, root, source, rel):
    """The thumbnail path of a file row, keyed by its content hash."""
    (content_hash,) = conn.execute(
        "SELECT content_hash FROM files WHERE source_id = ? AND relative_path = ?",
        (source.id, rel),
    ).fetchone()
    return thumbs.thumb_path(paths.thumbs_dir(root), content_hash)


def scan(conn, source, root, **kwargs):
    scanner = Scanner(conn, source, paths.thumbs_dir(root), root, workers=2, **kwargs)
    return scanner, scanner.run()


def test_unicode_paths_survive_scan_and_rescan(tmp_path, lib):
    root, conn = lib
    folder = tmp_path / "旅行写真"
    relative = "São Paulo/चाय ☕.jpg"
    make_image(folder / relative)
    before = snapshot(folder)
    source = db.create_source(conn, str(folder), folder.name)

    _, first = scan(conn, source, root)
    assert first.counts.added == 1
    assert thumb_of(conn, root, source, relative).is_file()
    assert snapshot(folder) == before

    _, second = scan(conn, source, root)
    assert second.counts.unchanged == 1
    assert [photo.relative_path for photo in db.grid_photos(conn)] == [relative]
    assert snapshot(folder) == before


def test_full_scan_rescan_modify_delete(source_dir, lib):
    root, conn = lib
    before = snapshot(source_dir)
    source = db.create_source(conn, str(source_dir), source_dir.name)

    _, summary = scan(conn, source, root)
    c = summary.counts
    assert summary.status == "completed"
    assert (c.found, c.added, c.updated, c.unchanged, c.missing, c.errors) == (5, 5, 0, 0, 0, 0)
    assert c.skipped_by_ext == {".dng": 1, ".txt": 1}

    rows = {r["relative_path"]: r for r in conn.execute("SELECT * FROM files")}
    assert set(rows) == {"2019/a.jpg", "2019/b.JPG", "2020/c.png", "2020/deep/d.gif", "e.heic"}
    assert all(r["status"] == "ok" and len(r["content_hash"]) == 32 for r in rows.values())
    assert rows["2019/a.jpg"]["taken_at_local"] == "2019-01-31T23:59:59"
    assert rows["2019/a.jpg"]["date_source"] == "exif"
    assert rows["2020/c.png"]["date_source"] == "mtime"
    photo = conn.execute(
        "SELECT p.* FROM photos p JOIN files f ON f.id = p.primary_file_id "
        "WHERE f.relative_path = '2019/b.JPG'"
    ).fetchone()
    assert (photo["width"], photo["height"], photo["format"]) == (300, 200, "JPEG")
    assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 5
    for rel in rows:
        assert thumb_of(conn, root, source, rel).exists()
    grid = db.grid_photos(conn)
    # Newest first: mtime-dated files (today) come before the 2019 EXIF dates.
    assert [p.relative_path for p in grid][-2:] == ["2019/b.JPG", "2019/a.jpg"]
    assert snapshot(source_dir) == before

    # A second scan with no changes processes nothing.
    _, summary = scan(conn, source, root)
    c = summary.counts
    assert (c.added, c.updated, c.unchanged, c.missing, c.errors) == (0, 0, 5, 0, 0)

    # Modify one file and delete another: 1 updated and 1 missing.
    make_image(source_dir / "2020" / "c.png", (240, 160), color=(0, 0, 255))
    (source_dir / "2019" / "a.jpg").unlink()
    _, summary = scan(conn, source, root)
    c = summary.counts
    assert (c.added, c.updated, c.unchanged, c.missing, c.errors) == (0, 1, 3, 1, 0)
    status = dict(conn.execute("SELECT relative_path, status FROM files").fetchall())
    assert status["2019/a.jpg"] == "missing"
    assert "2019/a.jpg" not in [p.relative_path for p in db.grid_photos(conn)]
    width = conn.execute(
        "SELECT p.width FROM photos p JOIN files f ON f.id = p.primary_file_id "
        "WHERE f.relative_path = '2020/c.png'"
    ).fetchone()[0]
    assert width == 240

    # A missing file that reappears goes back to ok without being reprocessed.
    make_image(source_dir / "2019" / "a.jpg", (300, 200), taken="2019:01:31 23:59:59")
    _, summary = scan(conn, source, root)
    c = summary.counts
    # The re-created file has a new mtime, so it counts as updated.
    assert (c.added, c.updated, c.missing) == (0, 1, 0)
    assert conn.execute("SELECT COUNT(*) FROM files WHERE status = 'ok'").fetchone()[0] == 5
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 5

    runs = db.scan_runs(conn, source.id)
    assert [r["status"] for r in runs] == ["completed"] * 4
    assert runs[2]["updated"] == 1 and runs[2]["missing"] == 1


def test_reappearing_unchanged_file_returns_to_ok(source_dir, lib, tmp_path):
    root, conn = lib
    source = db.create_source(conn, str(source_dir), "photos")
    scan(conn, source, root)
    moved = tmp_path / "aside.jpg"
    os.replace(source_dir / "2019" / "a.jpg", moved)
    assert scan(conn, source, root)[1].counts.missing == 1
    os.replace(moved, source_dir / "2019" / "a.jpg")  # same size and mtime
    c = scan(conn, source, root)[1].counts
    assert (c.added, c.updated, c.unchanged, c.missing) == (0, 0, 5, 0)
    assert len(db.grid_photos(conn)) == 5


def test_corrupt_image_is_counted_and_scan_continues(source_dir, lib):
    root, conn = lib
    (source_dir / "broken.jpg").write_bytes(b"\xff\xd8\xff garbage")
    (source_dir / "empty.png").write_bytes(b"")
    before = snapshot(source_dir)
    source = db.create_source(conn, str(source_dir), "photos")
    _, summary = scan(conn, source, root)
    c = summary.counts
    assert summary.status == "completed"
    assert (c.found, c.added, c.errors) == (7, 5, 2)
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 5
    assert snapshot(source_dir) == before


def test_cancel_then_resume(tmp_path, lib):
    root, conn = lib
    src = tmp_path / "many"
    for i in range(40):
        make_image(src / f"img{i:03}.jpg", (32, 32), color=(i * 5, 0, 0))
    before = snapshot(src)
    source = db.create_source(conn, str(src), "many")

    scanner = Scanner(
        conn, source, paths.thumbs_dir(root), root, workers=1, commit_batch=4, worker_batch=2
    )

    def stop_early(progress):
        if progress.phase == "processing" and progress.processed >= 8:
            scanner.cancel()

    scanner._progress = stop_early
    first = scanner.run()
    assert first.status == "cancelled"
    committed = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    assert committed == first.counts.added
    assert 8 <= committed < 40

    _, second = scan(conn, source, root)
    assert second.status == "completed"
    assert second.counts.added == 40 - committed
    assert second.counts.unchanged == committed
    assert second.counts.updated == 0
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 40
    assert conn.execute("SELECT COUNT(DISTINCT relative_path) FROM files").fetchone()[0] == 40
    assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 40
    statuses = [r["status"] for r in db.scan_runs(conn, source.id)]
    assert statuses == ["cancelled", "completed"]
    assert snapshot(src) == before


def test_library_inside_source_is_skipped(tmp_path, monkeypatch):
    src = tmp_path / "photos"
    make_image(src / "a.jpg")
    monkeypatch.setenv("IMAGORY_LIBRARY", str(src / "ImagoryLib"))
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(src), "photos")
    scan(conn, source, root)
    # Thumbnails now exist inside the source; a rescan must not pick them up.
    c = scan(conn, source, root)[1].counts
    assert (c.found, c.added, c.unchanged) == (1, 0, 1)
    conn.close()


def test_missing_source_folder_fails_cleanly(tmp_path, lib):
    root, conn = lib
    source = db.create_source(conn, str(tmp_path / "nope"), "nope")
    with pytest.raises(FileNotFoundError):
        scan(conn, source, root)
    assert [r["status"] for r in db.scan_runs(conn, source.id)] == ["failed"]


def test_two_sources_with_the_same_paths_stay_apart(source_dir, tmp_path, lib):
    root, conn = lib
    other = tmp_path / "other"
    make_image(other / "2019" / "a.jpg", (40, 30), color=(0, 200, 0), taken="2018:05:05 05:05:05")
    before = snapshot(source_dir), snapshot(other)
    first = db.create_source(conn, str(source_dir), "photos")
    second = db.create_source(conn, str(other), "other")
    scan(conn, first, root)
    c = scan(conn, second, root)[1].counts
    assert (c.found, c.added, c.missing) == (1, 1, 0)  # the first source's rows are not its

    grid = db.grid_photos(conn)
    assert len(grid) == 6
    same = [p for p in grid if p.relative_path == "2019/a.jpg"]
    assert sorted(p.source_id for p in same) == [first.id, second.id]
    a_first = thumb_of(conn, root, first, "2019/a.jpg")
    a_second = thumb_of(conn, root, second, "2019/a.jpg")
    assert a_first != a_second and a_first.exists() and a_second.exists()

    # Rescanning one source never marks the other's files missing.
    assert scan(conn, first, root)[1].counts.missing == 0
    assert len(db.grid_photos(conn)) == 6
    assert (snapshot(source_dir), snapshot(other)) == before


def test_remove_source_deletes_its_rows_and_thumbnails_only(source_dir, tmp_path, lib):
    root, conn = lib
    other = tmp_path / "other"
    make_image(other / "x.jpg")
    before = snapshot(source_dir)
    first = db.create_source(conn, str(source_dir), "photos")
    second = db.create_source(conn, str(other), "other")
    scan(conn, first, root)
    scan(conn, second, root)
    first_thumbs = [thumb_of(conn, root, first, r) for r in ("2019/a.jpg", "e.heic")]
    x_thumb = thumb_of(conn, root, second, "x.jpg")
    sources.remove_source(conn, paths.thumbs_dir(root), first.id)
    assert [s.id for s in db.list_sources(conn)] == [second.id]
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
    assert db.scan_runs(conn, first.id) == []
    assert not any(t.exists() for t in first_thumbs)
    assert x_thumb.exists()
    assert [p.relative_path for p in db.grid_photos(conn)] == ["x.jpg"]
    assert snapshot(source_dir) == before


def test_relocated_source_finds_its_files_again(source_dir, tmp_path, lib):
    root, conn = lib
    source = db.create_source(conn, str(source_dir), "photos")
    scan(conn, source, root)
    ids = dict(conn.execute("SELECT relative_path, id FROM files").fetchall())
    moved = tmp_path / "moved" / "photos"
    moved.parent.mkdir()
    os.replace(source_dir, moved)  # same sizes and mtimes, like a changed drive letter

    # The old folder is gone: the scan fails without marking anything missing.
    with pytest.raises(FileNotFoundError):
        scan(conn, source, root)
    assert conn.execute("SELECT COUNT(*) FROM files WHERE status = 'missing'").fetchone()[0] == 0

    assert sources.relocation_matches(conn, source.id, moved) == (5, 5)
    db.relocate_source(conn, source.id, str(moved))
    source = db.get_source(conn, source.id)
    c = scan(conn, source, root)[1].counts
    assert (c.added, c.updated, c.unchanged, c.missing) == (0, 0, 5, 0)
    assert dict(conn.execute("SELECT relative_path, id FROM files").fetchall()) == ids


def test_on_added_reports_each_committed_photo(source_dir, lib):
    root, conn = lib
    source = db.create_source(conn, str(source_dir), source_dir.name)
    batches: list[list[db.GridPhoto]] = []
    scan(conn, source, root, commit_batch=2, worker_batch=1, on_added=batches.append)
    assert len(batches) > 1  # reported per commit, not only at the end
    reported = sorted(p.relative_path for batch in batches for p in batch)
    assert reported == sorted(p.relative_path for p in db.grid_photos(conn))

    # A rescan with nothing new reports nothing.
    batches.clear()
    scan(conn, source, root, on_added=batches.append)
    assert batches == []


def test_burst_order_and_offset_from_gps_time(tmp_path, lib):
    root, conn = lib
    src = tmp_path / "photos"
    for name, subsec in (("1.jpg", "1"), ("2.jpg", "25"), ("3.jpg", "9")):
        make_image(
            src / name, color=(int(name[0]), 0, 0), taken="2019:01:31 23:59:59", subsec=subsec
        )
    make_image(src / "gps.jpg", taken="2020:06:01 12:00:00", gps_utc="2020:06:01 10:03:00")
    before = snapshot(src)
    source = db.create_source(conn, str(src), src.name)
    scan(conn, source, root)

    # Grid order is newest first, so the burst's last shot comes first.
    assert [p.relative_path for p in db.grid_photos(conn)] == ["gps.jpg", "3.jpg", "2.jpg", "1.jpg"]
    row = conn.execute(
        "SELECT taken_at_local, exif_taken_at FROM files WHERE relative_path = '2.jpg'"
    ).fetchone()
    assert tuple(row) == ("2019-01-31T23:59:59.250", "2019-01-31T23:59:59.250")
    row = conn.execute(
        "SELECT taken_at_local, taken_at_utc, exif_offset FROM files "
        "WHERE relative_path = 'gps.jpg'"
    ).fetchone()
    assert tuple(row) == ("2020-06-01T12:00:00", "2020-06-01T10:00:00Z", "+02:00")
    assert snapshot(src) == before


def test_scan_stores_exif_camera_info_for_plain_and_takeout_sources(tmp_path, lib):
    root, conn = lib
    camera = CameraInfo("Canon", "Canon EOS 80D", "EF 50mm", 1.8, 0.008, 400, 50.0, 80)
    src = tmp_path / "photos"
    make_image(src / "a.jpg", camera=camera)
    make_image(src / "plain.jpg", color=(5, 5, 5))
    before = snapshot(src)
    for kind in ("plain", "takeout"):
        source = db.create_source(conn, str(src), kind, kind)
        scan(conn, source, root)
    assert snapshot(src) == before

    def camera_of(rel):
        row = conn.execute(
            "SELECT p.camera_make, p.camera_model, p.lens_model, p.f_number, p.exposure_time, "
            "p.iso, p.focal_length, p.focal_length_35mm FROM files f "
            "JOIN photos p ON p.id = f.photo_id WHERE f.relative_path = ?",
            (rel,),
        ).fetchone()
        return CameraInfo(*row)

    assert camera_of("a.jpg") == camera
    assert camera_of("plain.jpg") == CameraInfo()
    photo_id = conn.execute("SELECT photo_id FROM files WHERE relative_path = 'a.jpg'").fetchone()[
        0
    ]
    assert db.photo_info(conn, photo_id).camera == camera
