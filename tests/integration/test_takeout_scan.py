"""Takeout sidecars wired into the scan: dates, location, Trash, edited copies, report."""

import json
import logging
import os
from datetime import UTC, datetime

import pytest
from PIL import Image

from imagory import db, paths, sources, thumbs
from imagory.media import VIDEO_FORMAT
from imagory.scanner import Scanner
from tests.imaging import make_image
from tests.integration.test_scan import snapshot
from tests.video import make_video

TS = datetime(2018, 6, 15, 12, 0, 0, tzinfo=UTC)
YEAR = "Google Photos/Photos from 2018"


def write_sidecar(path, when=TS, title=None, lat=0.0, lon=0.0):
    data = {
        "title": title or path.name.split(".json")[0],
        "photoTakenTime": {"timestamp": str(int(when.timestamp()))},
        "geoData": {"latitude": lat, "longitude": lon},
    }
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def takeout_dir(tmp_path):
    year = tmp_path / "Takeout" / YEAR
    make_image(year / "IMG_1.jpg", color=(1, 2, 3), gps=(10.0, 20.0))  # Takeout wins
    write_sidecar(year / "IMG_1.jpg.supplemental-metadata.json", lat=48.5, lon=2.25)
    make_image(year / "IMG_1-edited.jpg", color=(9, 9, 9))  # no sidecar of its own
    make_image(year / "IMG_2.jpg", color=(4, 5, 6), taken="2018:06:15 14:30:00", gps=(5.0, 6.0))
    # JSON 12:00Z, EXIF 14:30: a zone offset. geoData 0/0: location removed in Google Photos
    write_sidecar(year / "IMG_2.jpg.json")
    make_image(year / "IMG_3.jpg", color=(7, 8, 9))  # no sidecar: mtime
    write_sidecar(year / "orphan.jpg.json")
    trash = tmp_path / "Takeout" / "Google Photos" / "Trash"
    make_image(trash / "gone.jpg", color=(50, 60, 70))
    write_sidecar(trash / "gone.jpg.json")
    return tmp_path / "Takeout"


@pytest.fixture
def lib(library):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    yield root, conn
    conn.close()


def run_scan(conn, root, src_dir, type="takeout"):
    source = db.create_source(conn, str(src_dir), "T", type)
    Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()
    return source


def file_row(conn, source, rel):
    return tuple(
        conn.execute(
            "SELECT f.taken_at_local, f.taken_at_utc, f.date_source, f.sidecar_relative_path, "
            "p.latitude, p.longitude FROM files f JOIN photos p ON p.id = f.photo_id "
            "WHERE f.source_id = ? AND f.relative_path = ?",
            (source.id, rel),
        ).fetchone()
    )


STABLE_COLUMNS = (
    "SELECT id, relative_path, taken_at_local, taken_at_utc, date_source, "
    "sidecar_relative_path FROM files ORDER BY id"
)


def count(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_takeout_scan_dates_location_trash(takeout_dir, lib, caplog):
    root, conn = lib
    before = snapshot(takeout_dir)
    with caplog.at_level(logging.INFO):
        source = run_scan(conn, root, takeout_dir)
    assert snapshot(takeout_dir) == before

    local, utc, how, sidecar, lat, lon = file_row(conn, source, f"{YEAR}/IMG_1.jpg")
    assert how == "takeout_json" and utc == "2018-06-15T12:00:00Z"
    assert sidecar == f"{YEAR}/IMG_1.jpg.supplemental-metadata.json"
    assert (lat, lon) == (48.5, 2.25)

    # edited copy: separate photo, dated and located from the original's sidecar
    local, utc, how, sidecar, lat, lon = file_row(conn, source, f"{YEAR}/IMG_1-edited.jpg")
    assert how == "takeout_json" and utc == "2018-06-15T12:00:00Z"
    assert sidecar == f"{YEAR}/IMG_1.jpg.supplemental-metadata.json"
    assert (lat, lon) == (48.5, 2.25)

    # JSON and EXIF within 24 h: EXIF wall clock kept, JSON UTC kept
    local, utc, how, _, lat, lon = file_row(conn, source, f"{YEAR}/IMG_2.jpg")
    assert (local, utc, how) == ("2018-06-15T14:30:00", "2018-06-15T12:00:00Z", "takeout_json")
    assert (lat, lon) == (None, None)  # EXIF GPS does not bring back a removed location

    row = file_row(conn, source, f"{YEAR}/IMG_3.jpg")
    assert row[2] == "mtime" and row[3] is None

    # Trash is skipped
    assert count(conn, "SELECT COUNT(*) FROM files WHERE relative_path LIKE '%Trash%'") == 0
    assert count(conn, "SELECT COUNT(*) FROM photos") == 4

    assert "Takeout sidecars: 3 matched, 1 images without a sidecar, 1 unused sidecars" in (
        caplog.text
    )
    assert "orphan.jpg.json" in caplog.text


def test_plain_source_ignores_sidecars(takeout_dir, lib):
    root, conn = lib
    source = run_scan(conn, root, takeout_dir, type="plain")
    row = file_row(conn, source, f"{YEAR}/IMG_1.jpg")
    assert row[2] == "mtime" and row[3] is None
    assert row[4:] == (10.0, 20.0)  # the file's own EXIF location
    # plain sources do not skip Trash
    assert count(conn, "SELECT COUNT(*) FROM files WHERE relative_path LIKE '%Trash%'") == 1


def test_favorite_choices_survive_takeout_metadata_reimport(tmp_path, lib):
    root, conn = lib
    src = tmp_path / "Takeout"
    year = src / YEAR
    imported = year / "imported.jpg"
    local = year / "local.jpg"
    make_image(imported, color=(10, 20, 30))
    make_image(local, color=(30, 40, 50))
    (year / "imported.jpg.json").write_text(
        json.dumps({"title": imported.name, "favorited": True}), encoding="utf-8"
    )
    before = snapshot(src)
    source = run_scan(conn, root, src)
    assert snapshot(src) == before
    favorites = db.PhotoFilter(favorites_only=True)
    photos = {p.relative_path: p.photo_id for p in db.grid_photos(conn)}
    assert [p.relative_path for p in db.filtered_grid_photos(conn, favorites)] == [
        f"{YEAR}/imported.jpg"
    ]

    db.set_photo_favorite(conn, photos[f"{YEAR}/imported.jpg"], False)
    db.set_photo_favorite(conn, photos[f"{YEAR}/local.jpg"], True)
    for file in (imported, local):
        stat = file.stat()
        os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns - 2_000_000_000))
    before = snapshot(src)
    Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()
    assert snapshot(src) == before
    assert not db.photo_info(conn, photos[f"{YEAR}/imported.jpg"]).favorite
    assert db.photo_info(conn, photos[f"{YEAR}/local.jpg"]).favorite
    assert [p.relative_path for p in db.filtered_grid_photos(conn, favorites)] == [
        f"{YEAR}/local.jpg"
    ]


def test_takeout_scan_indexes_video_and_webp(takeout_dir, lib, qapp):
    root, conn = lib
    year = takeout_dir / YEAR
    video = make_video(year / "movie.AVI")
    sidecar = f"{video.name}.supplemental-metadata.json"
    write_sidecar(year / sidecar, title=video.name, lat=48.5, lon=2.25)
    make_video(year / "VID_20180616_120000.avi", color=(20, 30, 100))
    make_video(year / "undated.avi", color=(30, 40, 140))
    make_image(year / "picture.WebP", fmt="WEBP")
    (year / "broken.mp4").write_bytes(b"\x00" * 10)
    before = snapshot(takeout_dir)

    source = run_scan(conn, root, takeout_dir)

    movie = file_row(conn, source, f"{YEAR}/{video.name}")
    assert movie[1:] == ("2018-06-15T12:00:00Z", "takeout_json", f"{YEAR}/{sidecar}", 48.5, 2.25)
    assert file_row(conn, source, f"{YEAR}/VID_20180616_120000.avi")[:3] == (
        "2018-06-16T12:00:00",
        None,
        "filename",
    )
    assert file_row(conn, source, f"{YEAR}/undated.avi")[:3] == (None, None, None)
    grid = {p.relative_path: p for p in db.grid_photos(conn)}
    assert grid[f"{YEAR}/picture.WebP"].format == "WEBP"
    assert f"{YEAR}/broken.mp4" not in grid
    clip = grid[f"{YEAR}/{video.name}"]
    assert (clip.width, clip.height, clip.format) == (16, 16, VIDEO_FORMAT)
    thumb = thumbs.video_thumb_path(paths.thumbs_dir(root), clip.content_hash)
    assert not thumb.exists()
    assert (
        thumbs.ensure_thumbnail(
            takeout_dir, paths.thumbs_dir(root), clip.relative_path, clip.content_hash
        )
        == thumb
    )
    assert thumb.is_file()
    with Image.open(thumb) as poster:
        assert poster.size == (16, 16)
    assert (
        thumbs.ensure_thumbnail(
            takeout_dir, paths.thumbs_dir(root), "missing.avi", clip.content_hash
        )
        == thumb
    )

    again = Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()
    assert (again.counts.unchanged, again.counts.added, again.counts.errors) == (8, 0, 1)
    assert again.counts.found_by_ext == {".jpg": 4, ".avi": 3, ".mp4": 1, ".webp": 1}
    sources.change_source_type(conn, source.id, "plain")
    assert file_row(conn, source, f"{YEAR}/undated.avi")[2] == "mtime"
    sources.change_source_type(conn, source.id, "takeout")
    assert file_row(conn, source, f"{YEAR}/undated.avi")[:3] == (None, None, None)
    assert file_row(conn, source, f"{YEAR}/{video.name}")[1] == "2018-06-15T12:00:00Z"
    assert snapshot(takeout_dir) == before


def test_rescan_unchanged_keeps_sidecar_data(takeout_dir, lib):
    root, conn = lib
    source = run_scan(conn, root, takeout_dir)
    before = [tuple(r) for r in conn.execute(STABLE_COLUMNS)]
    summary = Scanner(conn, source, paths.thumbs_dir(root), root, workers=2).run()
    assert summary.counts.unchanged == 4 and summary.counts.added == 0
    assert [tuple(r) for r in conn.execute(STABLE_COLUMNS)] == [tuple(r) for r in before]


def test_takeout_location_wins_over_a_plain_copys_exif(takeout_dir, lib):
    root, conn = lib
    plain = run_scan(conn, root, takeout_dir, type="plain")
    assert file_row(conn, plain, f"{YEAR}/IMG_1.jpg")[4:] == (10.0, 20.0)
    takeout = run_scan(conn, root, takeout_dir)
    assert file_row(conn, takeout, f"{YEAR}/IMG_1.jpg")[4:] == (48.5, 2.25)
    # a later scan of the plain copy does not replace the Takeout location
    make_image(takeout_dir / YEAR / "IMG_1.jpg", color=(1, 2, 3), gps=(11.0, 21.0))
    Scanner(conn, plain, paths.thumbs_dir(root), root, workers=2).run()
    assert file_row(conn, takeout, f"{YEAR}/IMG_1.jpg")[4:] == (48.5, 2.25)
