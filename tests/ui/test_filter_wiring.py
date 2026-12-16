"""The filter bar in the main window: filtered grid, counts, and scan rows (PRD §8.7)."""

import os
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QMessageBox, QPushButton, QToolButton  # noqa: E402

from imagory import db, paths  # noqa: E402
from imagory.media import VIDEO_FORMAT  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.grid import photo_matches, view_queries  # noqa: E402
from imagory.ui.grid_layout import month_label  # noqa: E402
from tests.imaging import make_image  # noqa: E402


def snapshot(folder):
    return {
        p.relative_to(folder): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(folder.rglob("*"))
    }


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)


def open_window(qtbot):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    window = mw.MainWindow(root, conn)
    qtbot.addWidget(window)
    window.resize(900, 700)
    window.show()
    return window, conn


@pytest.fixture
def photos_dir(tmp_path):
    src = tmp_path / "pics"
    for i in range(6):
        make_image(src / "beach" / f"b{i}.jpg", (32, 24), taken=f"2020:01:{i + 1:02} 10:00:00")
    for i in range(4):
        make_image(src / "city" / f"c{i}.jpg", (32, 24), taken=f"2021:05:{i + 1:02} 10:00:00")
    return src


def wait_loaded(qtbot, window):
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)


def test_filter_bar_drives_grid_counts_and_status(qtbot, photos_dir):
    before = snapshot(photos_dir)
    window, conn = open_window(qtbot)
    window.resize(1600, 700)
    assert not window.filter_bar.search_box.isVisible()  # nothing to filter yet
    window.source_actions.add_source(photos_dir)
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    assert window.filter_bar.search_box.isVisible()
    assert window.header.filter_button.isVisible()
    assert not window.filter_bar.isVisible()  # the chip row shows only with a filter on
    assert len(window.photos) == 10
    assert window.header.count.text() == "10 photos"

    window.filter_bar._text.setText("beach")
    window.filter_bar._debounce.stop()
    window.filter_bar._emit_if_changed()
    wait_loaded(qtbot, window)
    assert len(window.photos) == 6
    assert all("beach" in p.relative_path for p in window.photos)
    assert [month_label(k) for k in window.grid.grid_layout.month_keys] == ["January 2020"]
    assert window.header.count.text() == "6 of 10 photos"
    assert window.filter_bar.isVisible()  # the "beach" chip

    window.filter_bar._text.setText("nothing-like-this")
    window.filter_bar._emit_if_changed()
    assert window.photos == []
    assert "No photos match" in window.grid._empty_text
    assert window.no_results.isVisible()
    assert window.filter_bar._clear.isHidden()  # the empty state offers the same action
    window.no_results.button.click()  # Clear filters
    wait_loaded(qtbot, window)
    assert window.filter_bar.filter().is_empty and len(window.photos) == 10
    assert not window.no_results.isVisible()

    window.filter_bar.clear()
    wait_loaded(qtbot, window)
    assert window.photos == db.grid_photos(conn)
    assert window.header.count.text() == "10 photos"
    window.close()
    conn.close()
    assert snapshot(photos_dir) == before


def test_removing_a_filtered_source_resets_the_filter(qtbot, photos_dir):
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos_dir)
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    window.filter_bar.set_filter(db.PhotoFilter(source_ids=frozenset({source.id})))
    assert len(window.photos) == 10
    window.source_actions.remove_source(source.id)
    assert window.photos == []
    assert window.current_filter().is_empty
    window.close()
    conn.close()


def test_failed_query_offers_retry_with_the_same_filters(qtbot, photos_dir, monkeypatch):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos_dir)
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    window.filter_bar.set_filter(db.PhotoFilter(text="beach"))
    before = window.current_filter()
    query = window.grid_source.rows_query

    def fail(*_args):
        raise sqlite3.OperationalError("Temporary test error")

    monkeypatch.setattr(window.grid_source, "rows_query", fail)
    window.reload_grid()
    assert window.no_results.isVisible()
    assert window.no_results.title.text() == "Could not load the photos"
    assert window.no_results.button.text() == "Retry"
    monkeypatch.setattr(window.grid_source, "rows_query", query)
    window.no_results.button.click()
    assert window.current_filter() == before
    assert len(window.photos) == 6 and not window.no_results.isVisible()
    window.close()
    conn.close()


def test_scan_rows_follow_the_filter(qtbot, photos_dir, tmp_path):
    window, conn = open_window(qtbot)
    window.filter_bar.set_filter(db.PhotoFilter(text="city"))
    window.source_actions.add_source(photos_dir)
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    assert len(window.photos) == 4
    assert all("city" in p.relative_path for p in window.photos)
    window.close()
    conn.close()


def photo(path, taken, source_id=1):
    return db.GridPhoto(1, source_id, path, 4, 3, "JPEG", taken, "exif")


def test_photo_matches_agrees_with_the_filter_fields():
    p = photo("Trips/Beach/IMG_1.jpg", "2020-01-05T10:00:00")
    assert photo_matches(db.PhotoFilter(), p)
    assert photo_matches(db.PhotoFilter(text="beach img"), p)
    assert not photo_matches(db.PhotoFilter(text="city"), p)
    assert photo_matches(db.PhotoFilter(date_from="2020-01-05", date_to="2020-01-05"), p)
    assert not photo_matches(db.PhotoFilter(date_from="2020-01-06"), p)
    assert not photo_matches(db.PhotoFilter(date_to="2020-01-04"), p)
    assert not photo_matches(db.PhotoFilter(date_from="2020-01-01"), photo("a.jpg", None))
    assert photo_matches(db.PhotoFilter(source_ids=frozenset({1})), p)
    assert not photo_matches(db.PhotoFilter(source_ids=frozenset({2})), p)
    assert photo_matches(db.PhotoFilter(folder=(1, "trips/beach")), p)
    assert not photo_matches(db.PhotoFilter(folder=(1, "Trips/Bea")), p)
    assert not photo_matches(db.PhotoFilter(missing=True), p)
    assert not photo_matches(db.PhotoFilter(has_duplicates=True), p)
    assert not photo_matches(db.PhotoFilter(album_id=1), p)


def test_view_queries_use_plain_queries_for_the_empty_filter():
    rows, counts, accepts = view_queries(db.PhotoFilter())
    assert counts is db.day_counts and accepts is None
    _rows, counts, accepts = view_queries(db.PhotoFilter(text="x"))
    assert counts is not db.day_counts and accepts is not None


def test_search_and_filter_button_sit_in_the_header(qtbot):
    window, _conn = open_window(qtbot)
    slot = window.header.search_slot.layout()
    assert slot.indexOf(window.filter_bar.search_box) >= 0
    assert window.header.filter_button.menu() is not None
    assert window.add_to_album_action not in window.photos_menu.actions()
    window.filter_bar.missing_action.trigger()
    assert window.filter_bar.filter().missing


def test_filter_button_counts_active_filters(qtbot, photos_dir):
    window, _conn = open_window(qtbot)
    window.source_actions.add_source(photos_dir)
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)
    button = window.header.filter_button
    assert button.text() == "Filter"
    window.filter_bar.set_filter(db.PhotoFilter(text="beach", missing=True))
    assert button.text() == "Filter (2)"
    window.filter_bar.clear()
    assert button.text() == "Filter"


def test_videos_filter_updates_grid_count_and_chip(qtbot, tmp_path):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(tmp_path), "Media")
    for name, fmt in (
        ("clip.mp4", VIDEO_FORMAT),
        ("animation.webp", "WEBP"),
        ("still.jpg", "JPEG"),
    ):
        record = db.FileRecord(
            name, 1, 0, 4, 3, fmt, "2020-01-05T10:00:00", "filename", content_hash=fmt
        )
        db.insert_file(conn, source.id, record, db.utc_now())
        if fmt in (VIDEO_FORMAT, "JPEG"):
            backup = replace(record, relative_path=f"backup-{name}")
            db.insert_file(conn, source.id, backup, db.utc_now())

    window = mw.MainWindow(root, conn)
    qtbot.addWidget(window)
    window.show()
    wait_loaded(qtbot, window)
    form = window.header.filter_button.menu().actions()[0].defaultWidget()
    dropdown = form.findChild(QToolButton, "filter-show-only")
    assert dropdown.text() == "All items"
    videos, duplicates, _ = dropdown.menu().actions()
    sidebar = window.sidebar.rows
    assert sidebar["videos"].count.text() == "1"
    sidebar["videos"].click()
    wait_loaded(qtbot, window)
    assert [item.relative_path for item in window.photos] == ["clip.mp4"]
    assert sidebar["videos"].isChecked()
    assert window.header.title.text() == "Videos"
    assert window.header.count.text() == "1 video"
    assert window.header.filter_button.text() == "Filter (1)"
    assert dropdown.text() == "Videos"
    assert photo_matches(window.current_filter(), window.photos[0])
    assert not photo_matches(window.current_filter(), photo("still.jpg", None))
    duplicates.trigger()
    wait_loaded(qtbot, window)
    assert dropdown.text() == "Videos, Duplicates"
    assert window.current_filter() == db.PhotoFilter(videos_only=True, has_duplicates=True)
    assert {item.relative_path for item in window.photos} == {"clip.mp4", "backup-clip.mp4"}
    assert window.header.count.text() == "2 copies"
    window.show_settings()
    sidebar["duplicates"].click()
    wait_loaded(qtbot, window)
    assert window.current_filter() == db.PhotoFilter(has_duplicates=True)
    assert sidebar["duplicates"].isChecked()
    assert window.header.title.text() == "Duplicates"
    assert {item.relative_path for item in window.photos} == {
        "clip.mp4",
        "backup-clip.mp4",
        "still.jpg",
        "backup-still.jpg",
    }
    assert sidebar["videos"].count.text() == "1"
    sidebar["photos"].click()
    wait_loaded(qtbot, window)
    assert window.current_filter().is_empty
    assert sidebar["photos"].isChecked()
    assert len(window.photos) == 3
    window.filter_bar.set_filter(db.PhotoFilter(videos_only=True, text="animation"))
    wait_loaded(qtbot, window)
    assert window.photos == []
    assert window.no_results.title.text() == "No videos match these filters"
    window.filter_bar.set_filter(db.PhotoFilter(videos_only=True))

    (chip,) = [
        button
        for button in window.filter_bar.findChildren(QPushButton)
        if button.accessibleName() == "Remove filter: Videos"
    ]
    chip.click()
    wait_loaded(qtbot, window)
    assert not videos.isChecked()
    assert dropdown.text() == "All items"
    assert sidebar["photos"].isChecked()
    assert len(window.photos) == 3
    assert window.header.count.text() == "3 items"
    window.close()
    conn.close()


def test_unfiltered_video_library_counts_videos(qtbot, tmp_path):
    window, conn = open_window(qtbot)
    source = db.create_source(conn, str(tmp_path), "Video library")
    record = db.FileRecord("clip.avi", 1, 0, 4, 3, VIDEO_FORMAT, None, None)
    db.insert_file(conn, source.id, record, db.utc_now())
    window.sources_updated()
    window.reload_grid()
    assert window.header.title.text() == "All photos"
    assert window.header.count.text() == "1 video"
    window.close()
    conn.close()


def test_sidebar_collections_and_pins(qtbot, tmp_path):
    window, conn = open_window(qtbot)
    source = db.create_source(conn, str(tmp_path), "Photos")
    old = db.FileRecord("old.jpg", 10, 0, 4, 3, "JPEG", None, None, content_hash="old")
    recent = replace(old, relative_path="recent.jpg", content_hash="recent")
    earlier = replace(
        old,
        relative_path="earlier.jpg",
        content_hash="earlier",
        taken_at_local="2024-01-01T00:00:00",
        date_source="exif",
    )
    db.insert_file(conn, source.id, old, "2000-05-01T00:00:00Z")
    db.insert_file(conn, source.id, replace(old, relative_path="old-copy.jpg"), db.utc_now())
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    db.insert_file(conn, source.id, earlier, yesterday)
    db.insert_file(conn, source.id, recent, db.utc_now())
    window.sources_updated()
    window.reload_grid()
    wait_loaded(qtbot, window)

    sidebar = window.sidebar.rows
    assert {
        key: sidebar[key].count.text() for key in ("favorites", "recent", "duplicates", "sources")
    } == {"favorites": "0", "recent": "2", "duplicates": "2", "sources": "1"}
    sidebar["recent"].click()
    wait_loaded(qtbot, window)
    assert sidebar["recent"].isChecked()
    assert window.header.title.text() == "Recently Added"
    assert [photo.relative_path for photo in window.photos] == ["recent.jpg", "earlier.jpg"]
    assert [photo.taken_at_local for photo in window.photos] == [None, earlier.taken_at_local]
    assert len(window.grid_source.day_counts()) == 2
    assert db.filtered_day_counts(conn, window.current_filter()) == [
        (photo.first_indexed_at[:10], 1) for photo in window.photos
    ]

    panel = window.grid_page.info
    window.grid.set_current_index(0)
    window.grid_page.info_action.trigger()
    panel.favorite_button.click()
    assert panel.favorite_button.text() == "Remove from favourites"
    assert sidebar["favorites"].count.text() == "1"
    sidebar["favorites"].click()
    wait_loaded(qtbot, window)
    assert sidebar["favorites"].isChecked()
    assert [photo.relative_path for photo in window.photos] == ["recent.jpg"]
    window.grid.set_current_index(0)
    panel.favorite_button.click()
    wait_loaded(qtbot, window)
    assert window.photos == []
    assert sidebar["favorites"].count.text() == "0"

    album_id = db.create_album(conn, "Trip")
    recent_photo = db.filtered_grid_photos(conn, db.PhotoFilter(text="recent.jpg"))[0]
    db.add_photos_to_album(conn, album_id, [recent_photo.photo_id])
    window.refresh_sidebar()
    assert sidebar["albums"].count.text() == "1"
    sidebar["albums"].click()
    tile = window.albums.page.tiles()[0]
    tile.menu().actions()[1].trigger()
    pin = f"album:{album_id}"
    assert sidebar[pin].label == "Trip"
    assert sidebar[pin].count.text() == "1"
    sidebar[pin].click()
    wait_loaded(qtbot, window)
    assert sidebar[pin].isChecked() and window.current_filter().album_id == album_id
    assert not window.current_filter().favorites_only
    window.albums.pin_action.trigger()
    assert pin not in sidebar and sidebar["albums"].isChecked()
    window.close()
    conn.close()


def test_background_filter_ignores_superseded_results(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("imagory.ui.main_window.window.BACKGROUND_FILTER_SIZE", 0)
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    source = db.create_source(conn, str(tmp_path), "Media")
    for name in ("garden.jpg", "park.jpg"):
        record = db.FileRecord(name, 1, 0, 4, 3, "JPEG", None, None)
        db.insert_file(conn, source.id, record, db.utc_now())

    started, release = Event(), Event()
    filtered_rows = db.filtered_grid_photos

    def slow_first_filter(conn, filt, limit, offset):
        if filt.text == "garden":
            rows = filtered_rows(conn, filt, limit, offset)
            started.set()
            assert release.wait(5)
            return rows
        return filtered_rows(conn, filt, limit, offset)

    monkeypatch.setattr(db, "filtered_grid_photos", slow_first_filter)
    window = mw.MainWindow(root, conn)
    qtbot.addWidget(window)
    window.show()
    try:
        window.filter_bar.set_filter(db.PhotoFilter(text="garden"))
        qtbot.waitUntil(started.is_set)
        assert window.grid_source.loading and window.photos == []
        assert not window.no_results.isVisible()
        window.filter_bar.set_filter(db.PhotoFilter(text="park"))
        release.set()
        wait_loaded(qtbot, window)
        assert [p.relative_path for p in window.photos] == ["park.jpg"]
        assert window.header.count.text() == "1 of 2 photos"

        window.filter_bar.set_filter(db.PhotoFilter(text="nothing-matches"))
        wait_loaded(qtbot, window)
        assert window.no_results.isVisible()
        assert window.header.count.text() == "0 of 2 photos"
    finally:
        release.set()
        window.close()
        conn.close()
