"""Offscreen smoke tests for the main window: choose folder, scan, grid, viewer, reopen."""

import os
from datetime import UTC, datetime
from pathlib import Path
from shutil import copy2

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAccessible, QDesktopServices  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from imagory import db, paths, thumbs  # noqa: E402
from imagory.scanner import ScanSummary  # noqa: E402
from imagory.ui import grid, info_panel  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.dialogs import ResultPanel  # noqa: E402
from imagory.ui.main_window import (
    scan,  # noqa: E402
    source_actions,  # noqa: E402
)
from imagory.ui.main_window import window as main_window  # noqa: E402
from imagory.ui.sources_page import TYPE_NAMES, scanned_text  # noqa: E402
from imagory.ui.trash_page import TrashPage  # noqa: E402
from tests.destructive import answer_destructive  # noqa: E402
from tests.imaging import make_image  # noqa: E402
from tests.video import make_video  # noqa: E402


@pytest.fixture
def no_dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[1:]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[1:]))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)

    def record(_parent, title, message, sections, **_kwargs):
        text = "\n\n".join(
            "\n".join(
                (
                    section.heading,
                    section.details,
                    *(f"{key}: {value}" for key, value in section.counts),
                )
            )
            for section in sections
        )
        shown.append((title, f"{message}\n\n{text}"))

    monkeypatch.setattr(scan, "open_result_dialog", record)
    monkeypatch.setattr(main_window, "open_result_dialog", record)
    return shown


@pytest.fixture
def photos(tmp_path):
    src = tmp_path / "photos"
    make_image(src / "old.jpg", (400, 300), taken="2001:01:01 00:00:00")
    make_image(src / "new.jpg", (300, 400), taken="2024:06:01 12:00:00")
    make_image(src / "mid.png", (100, 100))
    os.utime(src / "mid.png", ns=(1_300_000_000 * 10**9,) * 2)  # 2011
    return src


def open_window(qtbot):
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    window = mw.MainWindow(root, conn)
    qtbot.addWidget(window)
    window.show()
    return window, conn


def wait_scan(qtbot, window):
    qtbot.waitUntil(lambda: not window.scanning, timeout=60_000)


def open_scan_result(window):
    button = window.activity.result_button
    assert button.isVisible() and button.text() == "View scan results"
    button.click()


def test_trash_selected_photo(qtbot, photos, no_dialogs, monkeypatch):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    root = window.library_root
    original = photos / window.photos[0].relative_path
    content = original.read_bytes()

    assert not window.trash_action.isEnabled()
    window.grid.toggle(0)
    assert window.trash_action in window.selection_more.menu().actions()
    assert window.trash_action.isEnabled()
    asked = answer_destructive(monkeypatch, main_window, confirmed=False)
    window.trash_action.trigger()
    assert str(paths.trash_dir(root)) in asked[0][1]
    assert original.exists() and not paths.trash_dir(root).exists()

    answer_destructive(monkeypatch, main_window)
    window.trash_action.trigger()
    qtbot.waitUntil(lambda: not window.trashing)
    assert not original.exists()
    assert (paths.trash_dir(root) / f".trash-{original.name}").read_bytes() == content
    assert len(window.photos) == 2
    assert window.activity.message() == "1 file moved to trash."
    window.sidebar.rows["trash"].click()
    page = window.trash_page
    name = f".trash-{original.name}"
    assert page.item(0) == name
    qtbot.waitUntil(lambda: page.previews.cached(name) is not None)
    assert not page.restore_button.isEnabled()
    page.files.click(0, Qt.KeyboardModifier.NoModifier)
    assert page.restore_button.isEnabled()
    page.set_restore_allowed(False)
    assert not page.restore_button.isEnabled()
    assert "current library task" in page.restore_hint.text()
    page.set_restore_allowed(True)

    legacy = paths.trash_dir(root) / ".trash-legacy.jpg"
    legacy.write_bytes(content)
    qtbot.waitUntil(lambda: page.files.count() == 2)
    assert page.selected_for_restore() == [name]
    page.files.select_all()
    assert page.restore_button.isEnabled() and page.selected_for_restore() == [name]
    assert page.restore_totals.text() == "2 selected, 1 with a saved location"
    assert "will stay in Trash" in page.restore_hint.text()
    original.write_bytes(b"Existing destination")
    page.restore_button.click()
    qtbot.waitUntil(lambda: not window.busy, timeout=60_000)
    assert original.read_bytes() == b"Existing destination"
    assert (paths.trash_dir(root) / name).read_bytes() == content
    assert "Check the results before trying again" in page.restore_hint.text()
    assert window.activity.result_button.text() == "View restore results"
    assert page.restore_results.isVisible()
    page.restore_results.click()
    assert "A file already exists" in no_dialogs[-1][1]
    original.unlink()
    page.restore_button.click()
    qtbot.waitUntil(lambda: not window.busy, timeout=60_000)
    assert original.read_bytes() == content and not (paths.trash_dir(root) / name).exists()
    assert page.files.count() == 1 and page.item(0) == legacy.name and len(window.photos) == 3
    assert not page.restore_button.isEnabled()
    assert page.restore_results.isHidden()
    window.close()
    conn.close()


def test_saved_copy_can_be_rescanned_and_focused_in_photos(qtbot, photos, no_dialogs):
    output = photos / "edited.jpg"
    make_image(output, (30, 20), taken="1990:01:01 00:00:00")
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    original_index = next(
        i for i, photo in enumerate(window.photos) if photo.relative_path == "new.jpg"
    )
    window.open_viewer(original_index)
    qtbot.waitUntil(window.viewer.edit_button.isVisible)
    window.viewer.edit_button.click()
    editor = window.viewer._editor
    qtbot.waitUntil(editor.save_button.isEnabled)
    editor.transforms[1].click()
    output.unlink()  # The exported filename has an older database record until the rescan.
    editor.export(output, "JPEG")
    button = editor.library_copy_button
    qtbot.waitUntil(button.isVisible)
    assert button.text() == "Rescan source"
    button.click()
    assert window.scanning and not button.isEnabled()
    wait_scan(qtbot, window)
    assert button.text() == "Show in Photos" and button.isEnabled()
    button.click()
    assert not window.viewer.isVisible()
    assert window.photos[window.grid.current_index()].relative_path == output.name
    window.close()
    conn.close()


def test_trash_tiles_are_named_and_expose_focus_and_selection(qtbot, tmp_path):
    (tmp_path / "first.jpg").touch()
    (tmp_path / "second.mp4").touch()
    page = TrashPage(tmp_path)
    qtbot.addWidget(page)
    page.resize(600, 400)
    page.show()
    page.refresh()
    tiles = page.files
    tiles.setFocus()
    qtbot.waitUntil(tiles.hasFocus)
    tiles.set_current_index(0)
    tiles.select_indexes([1])
    interface = QAccessible.queryAccessibleInterface(tiles)
    assert interface.role() == QAccessible.Role.List
    assert interface.childCount() == 2
    first, second = interface.child(0), interface.child(1)
    assert first.text(QAccessible.Text.Name) == "first.jpg"
    assert second.text(QAccessible.Text.Name) == "second.mp4"
    assert interface.focusChild() == first and first.state().focused
    assert not first.state().selected and second.state().selected
    center = first.rect().center()
    assert interface.childAt(center.x(), center.y()) == first
    tile_id = QAccessible.uniqueId(first)
    page.deleteLater()
    qtbot.waitUntil(lambda: QAccessible.accessibleInterface(tile_id) is None)


def test_trash_sorts_by_move_time(qtbot, tmp_path):
    folder = tmp_path / "trash"
    folder.mkdir()
    origins = tmp_path / ".trash-origins"
    origins.mkdir()
    older, newer, unrecorded = ".trash-b.jpg", ".trash-z.jpg", ".trash-a.jpg"
    for name, modified in [(older, 300), (newer, 100), (unrecorded, 400)]:
        file = folder / name
        file.touch()
        os.utime(file, (modified, modified))
    for name, moved in [(older, 500), (newer, 600)]:
        record = origins / name
        record.touch()
        os.utime(record, (moved, moved))

    page = TrashPage(folder)
    qtbot.addWidget(page)
    page.refresh()

    assert [page.item(i) for i in range(page.files.count())] == [newer, older, unrecorded]


def test_trash_sidebar_lists_files_and_reflects_manual_deletion(qtbot, monkeypatch):
    window, conn = open_window(qtbot)
    row = window.sidebar.rows["trash"]
    page = window.trash_page
    folder = paths.trash_dir(window.library_root)
    row.click()
    assert not row.icon().isNull()
    assert row.isChecked() and window.pages.currentIndex() == mw.PAGE_TRASH
    assert window.header.title.text() == "Trash"
    assert page.files.count() == 0 and page.files.isVisible()
    assert row.count.text() == "0"
    assert not page.open_button.isEnabled() and not folder.exists()

    folder.mkdir()
    clip = make_video(folder / ".trash-video.avi")
    old_photo = make_image(folder / ".trash-Photo.jpg", (400, 180), orientation=6)
    (folder / "subfolder").mkdir()
    row.click()
    assert window.header.count.text() == "2 files"
    assert row.count.text() == "2"
    assert [page.item(i) for i in range(page.files.count())] == [
        ".trash-Photo.jpg",
        ".trash-video.avi",
    ]
    qtbot.waitUntil(lambda: page.previews.cached(old_photo.name) is not None)
    qtbot.waitUntil(lambda: page.previews.cached(clip.name) is not None, timeout=15_000)
    preview = page.previews.cached(old_photo.name)
    assert preview.height() > preview.width()
    first, second = (page.files.visual_rect(i) for i in range(2))
    assert first.width() == first.height() == second.width() == second.height()
    assert first.top() == second.top() and first.right() < second.left()
    assert page.files.viewport().height() >= page.height() - page.select_all_button.height() - 20
    page.files.click(0, Qt.KeyboardModifier.NoModifier)
    assert not page.restore_button.isEnabled()
    assert "no saved source location" in page.restore_hint.text()

    opened = []
    monkeypatch.setattr(info_panel, "is_wsl", lambda: False)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    page.open_button.click()
    assert [Path(path) for path in opened] == [folder]

    commands = []
    windows_path = r"\\wsl.localhost\Ubuntu\Imagory data\trash"
    monkeypatch.setattr(info_panel, "_wsl_windows_path", lambda _folder: windows_path)
    monkeypatch.setattr(info_panel.subprocess, "Popen", commands.append)
    page.open_button.click()
    assert commands == [["explorer.exe", windows_path]]

    clip.unlink()
    qtbot.waitUntil(lambda: page.files.count() == 1)
    assert window.header.count.text() == "1 file"
    assert row.count.text() == "1"
    assert page.files.selected_indexes() == [0]

    window.sidebar.rows["photos"].click()
    assert window.pages.currentIndex() == mw.PAGE_EMPTY and not page.open_button.isVisible()
    window.close()
    conn.close()


def test_keyboard_playback_returns_to_the_video_tile(qtbot, tmp_path):
    original = make_video(tmp_path / "camera" / "clip.avi")
    before = original.read_bytes(), original.stat().st_mtime_ns
    window, conn = open_window(qtbot)
    window.source_actions.add_source(original.parent)
    wait_scan(qtbot, window)
    window.activateWindow()
    window.grid.setFocus()
    qtbot.waitUntil(window.grid.hasFocus)
    window.grid.set_current_index(0)
    qtbot.keyClick(window.grid, Qt.Key.Key_Return)
    qtbot.waitUntil(window.viewer.isActiveWindow)
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    playback = window.viewer._playback
    assert playback is not None
    qtbot.waitUntil(playback.isActiveWindow)
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    qtbot.waitUntil(window.viewer.play_button.hasFocus)
    qtbot.keyClick(window.viewer.play_button, Qt.Key.Key_Escape)
    qtbot.waitUntil(window.grid.hasFocus)
    assert window.grid.current_index() == 0
    assert before == (original.read_bytes(), original.stat().st_mtime_ns)
    window.close()
    conn.close()


def test_trashing_video_closes_playback_only_for_the_file_being_moved(
    qtbot, tmp_path, no_dialogs, monkeypatch
):
    original = make_video(tmp_path / "camera" / "clip.avi")
    backup = tmp_path / "backup" / "copy.avi"
    backup.parent.mkdir()
    copy2(original, backup)
    window, conn = open_window(qtbot)
    for folder in (original.parent, backup.parent):
        window.source_actions.add_source(folder)
        wait_scan(qtbot, window)

    window.filter_bar.set_filter(db.PhotoFilter(has_duplicates=True))
    qtbot.waitUntil(lambda: window.grid_source.complete)
    positions = {row.relative_path: index for index, row in enumerate(window.photos)}
    window.open_viewer(positions[original.name])
    qtbot.keyClick(window.viewer, Qt.Key.Key_Space)
    assert window.viewer.playback_path == original

    answer_destructive(monkeypatch, main_window)
    window.grid.select_indexes([positions[backup.name]])
    window.trash_action.trigger()
    qtbot.waitUntil(lambda: not window.trashing)
    assert not backup.exists() and original.exists()
    assert window.viewer.playback_path == original

    window.filter_bar.clear()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    window.grid.toggle(0)
    window.trash_action.trigger()
    assert window.viewer.playback_path is None
    qtbot.waitUntil(lambda: not window.trashing)
    assert not original.exists()
    window.close()
    conn.close()


def test_duplicate_copy_grid_selects_and_trashes_only_extra_files(
    qtbot, photos, tmp_path, no_dialogs, monkeypatch
):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    copies = tmp_path / "copies"
    copies.mkdir()
    for name, original in (
        ("new-backup.jpg", "new.jpg"),
        ("new-extra.jpg", "new.jpg"),
        ("old-backup.jpg", "old.jpg"),
    ):
        copy2(photos / original, copies / name)
    window.source_actions.add_source(copies)
    wait_scan(qtbot, window)
    assert len(window.photos) == 3 and window.select_all_action.text() == "Select all"

    window.thumbnails.wait()
    thumbs.clear_thumbs(window.thumbs_root)
    window.grid_source.first_page = 2
    copy_source = next(source for source in window.sources if source.root_path == str(copies))
    window.filter_bar.set_filter(
        db.PhotoFilter(has_duplicates=True, source_ids=frozenset({copy_source.id}))
    )
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert window.select_all_action.text() == "Select all duplicates"
    window.select_all_action.trigger()
    assert [window.photos[i].relative_path for i in window.grid.selected_indexes()] == [
        "new-extra.jpg"
    ]

    window.filter_bar.set_filter(db.PhotoFilter(has_duplicates=True))
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert window.header.count.text() == "5 copies"
    assert [photo.relative_path for photo in window.photos] == [
        "new.jpg",
        "new-backup.jpg",
        "new-extra.jpg",
        "old.jpg",
        "old-backup.jpg",
    ]
    qtbot.waitUntil(
        lambda: all(window.thumbnails.cached(photo.grid_key) for photo in window.photos)
    )
    assert str(copies) in window.grid_source.tooltip(1)
    window.open_viewer(1)
    assert window.viewer._path == copies / "new-backup.jpg"
    window.viewer.close()
    assert window.grid.current_index() == 1

    window.select_all_action.trigger()
    assert window.grid.selected_indexes() == [1, 2, 4]
    asked = answer_destructive(monkeypatch, main_window)
    window.trash_action.trigger()
    qtbot.waitUntil(lambda: not window.trashing)
    assert "Only the selected copies" in asked[0][1]
    assert not window.photos and not list(copies.iterdir())
    assert (photos / "new.jpg").exists() and (photos / "old.jpg").exists()
    assert {path.name for path in paths.trash_dir(window.library_root).iterdir()} == {
        ".trash-new-backup.jpg",
        ".trash-new-extra.jpg",
        ".trash-old-backup.jpg",
    }
    window.sidebar.rows["photos"].click()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert len(window.photos) == 3
    window.close()
    conn.close()


def test_first_launch_scan_browse_and_reopen(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    assert window.pages.currentIndex() == mw.PAGE_EMPTY
    assert not window.rescan_action.isEnabled()

    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    assert not no_dialogs
    open_scan_result(window)
    assert no_dialogs and no_dialogs[-1][0] == "Scan finished"
    assert "Added: 3" in no_dialogs[-1][1]
    assert window.pages.currentIndex() == mw.PAGE_GRID
    names = [p.relative_path for p in window.photos]
    assert names == ["new.jpg", "mid.png", "old.jpg"]

    # Thumbnails load lazily through the thread pool.
    qtbot.waitUntil(lambda: all(window.thumbnails.cached(p.photo_id) for p in window.photos))

    # Viewer: Enter opens, Right moves, Esc closes back to the same photo.
    window.grid.set_current_index(0)
    qtbot.keyClick(window.grid, Qt.Key.Key_Return)
    assert window.viewer.isWindow() and window.viewer.isVisible()
    assert window.pages.currentIndex() == mw.PAGE_GRID and window.grid.isVisible()
    qtbot.waitUntil(lambda: not window.viewer.canvas._image.isNull())
    assert window.viewer.canvas._image.size().toTuple() == (300, 400)
    qtbot.keyClick(window.viewer, Qt.Key.Key_Right)
    assert window.viewer.row == 1
    assert "mid.png" in window.viewer.status.text()
    assert "mtime" in window.viewer.status.text()
    qtbot.keyClick(window.viewer, Qt.Key.Key_Escape)
    assert not window.viewer.isVisible()
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert window.grid.current_index() == 1
    window.close()
    conn.close()

    # Later launch: grid comes straight from the database, no scan starts.
    window, conn = open_window(qtbot)
    assert not window.scanning
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert len(window.photos) == 3
    window.close()
    conn.close()


def test_rescan_result_opens_themed_source_sections(qtbot, photos, tmp_path):
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos, "Camera <backup>")
    wait_scan(qtbot, window)
    photos.rename(tmp_path / "disconnected")
    window.scan.rescan_sources([source])
    wait_scan(qtbot, window)
    open_scan_result(window)
    dialog = QApplication.activeModalWidget()
    assert dialog is not None and dialog.windowTitle() == "Scan finished with problems"
    header, source_panel = dialog.findChildren(ResultPanel)
    assert header.heading.property("tone") == "warning"
    assert source_panel.heading.text() == "Camera <backup>"
    assert "Relocate" in source_panel.details.text()
    assert source_panel.details.textFormat() == Qt.TextFormat.PlainText
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert QApplication.activeModalWidget() is None
    window.close()
    conn.close()


def test_trash_select_and_clear_all_from_controls_and_keyboard(qtbot, tmp_path):
    folder = tmp_path / "trash"
    make_image(folder / ".trash-a.jpg")
    make_image(folder / ".trash-b.jpg")
    page = TrashPage(folder)
    qtbot.addWidget(page)
    page.show()
    page.refresh()
    assert page.select_all_button.isEnabled() and not page.clear_selection_button.isEnabled()
    qtbot.mouseClick(page.select_all_button, Qt.MouseButton.LeftButton)
    assert page.files.selected_indexes() == [0, 1]
    assert not page.select_all_button.isEnabled() and page.clear_selection_button.isEnabled()
    qtbot.mouseClick(page.clear_selection_button, Qt.MouseButton.LeftButton)
    assert page.files.selected_count() == 0
    page.activateWindow()
    page.files.setFocus()
    qtbot.waitUntil(page.files.hasFocus)
    qtbot.keyClick(page.files, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert page.files.selected_count() == 2
    qtbot.keyClick(page.files, Qt.Key.Key_Escape)
    assert page.files.selected_count() == 0


def test_rescan_and_missing_thumbnail_regenerates(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    window.thumbnails.wait()
    thumbs.clear_thumbs(window.thumbs_root)
    (photos / "old.jpg").unlink()
    window.scan.rescan()
    wait_scan(qtbot, window)
    open_scan_result(window)
    assert "Missing: 1" in no_dialogs[-1][1]
    assert len(window.photos) == 2
    qtbot.waitUntil(lambda: all(window.thumbnails.cached(p.photo_id) for p in window.photos))
    for p in window.photos:
        assert thumbs.thumb_path(window.thumbs_root, p.content_hash).exists()
    window.close()
    conn.close()


def test_two_sources_remove_one(qtbot, photos, tmp_path, no_dialogs):
    other = tmp_path / "other"
    make_image(other / "x.jpg", taken="2010:01:01 00:00:00")
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos, "Phone")
    wait_scan(qtbot, window)
    second = window.source_actions.add_source(other, "Camera")
    wait_scan(qtbot, window)
    assert [s.label for s in window.sources] == ["Phone", "Camera"]
    names = [p.relative_path for p in window.photos]
    assert names == ["new.jpg", "mid.png", "x.jpg", "old.jpg"]
    assert window.header.count.text() == "4 photos"  # was the status bar's "in 2 sources"
    assert window.sidebar.rows["photos"].count.text() == "4"

    # The viewer finds each photo in its own source and names the source.
    window.open_viewer(2)
    qtbot.waitUntil(lambda: not window.viewer.canvas._image.isNull())
    assert "Camera" in window.viewer.status.text()

    # Rescan all reports each source under its label.
    window.scan.rescan()
    wait_scan(qtbot, window)
    open_scan_result(window)
    assert no_dialogs[-1][0] == "Scan finished"
    assert "Phone\nFound: 3" in no_dialogs[-1][1] and "Camera\nFound: 1" in no_dialogs[-1][1]

    window.source_actions.remove_source(second.id)
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert [p.relative_path for p in window.photos] == ["new.jpg", "mid.png", "old.jpg"]
    assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 1
    assert (other / "x.jpg").exists()  # files on disk are never touched
    window.source_actions.remove_source(window.sources[0].id)
    assert window.pages.currentIndex() == mw.PAGE_EMPTY
    assert sorted(p.name for p in photos.iterdir()) == ["mid.png", "new.jpg", "old.jpg"]
    window.close()
    conn.close()


def test_unavailable_source_is_reported_and_others_scan(qtbot, photos, tmp_path, no_dialogs):
    other = tmp_path / "usb"
    make_image(other / "x.jpg")
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos, "Phone")
    wait_scan(qtbot, window)
    window.source_actions.add_source(other, "USB")
    wait_scan(qtbot, window)
    moved = tmp_path / "usb-moved"
    other.rename(moved)  # the drive letter changed
    make_image(photos / "later.jpg", color=(0, 90, 0))  # not a copy of x.jpg
    window.scan.rescan()
    wait_scan(qtbot, window)
    open_scan_result(window)
    title, text = no_dialogs[-1]
    assert title == "Scan finished with problems"
    assert "USB\nNot scanned: Folder not found" in text and "Relocate" in text
    assert "Phone\nFound: 4" in text
    assert len(window.photos) == 5  # nothing was marked missing

    usb = next(s for s in window.sources if s.label == "USB")
    window.source_actions.relocate_source(usb.id, moved)
    wait_scan(qtbot, window)
    open_scan_result(window)
    assert window.sources_by_id[usb.id].root_path == str(moved)
    assert "Unchanged: 1" in no_dialogs[-1][1] and "Missing: 0" in no_dialogs[-1][1]
    window.close()
    conn.close()


def test_rename_and_change_type(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos)
    assert (source.label, source.type, source.type_overridden) == ("photos", "plain", False)
    wait_scan(qtbot, window)
    window.source_actions.rename_source(source.id, "Holidays")
    window.source_actions.change_source_type(source.id, "takeout")
    updated = window.sources_by_id[source.id]
    assert (updated.label, updated.type, updated.type_overridden) == ("Holidays", "takeout", True)
    window.close()
    conn.close()


def test_change_type_recomputes_dates_and_reorders_grid(qtbot, tmp_path, no_dialogs, monkeypatch):
    import shutil

    from PySide6.QtWidgets import QInputDialog

    from tests.integration.test_date_recompute import make_source
    from tests.integration.test_scan import snapshot

    src_dir = make_source(tmp_path)
    before = snapshot(src_dir)
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(src_dir, source_type="plain")
    wait_scan(qtbot, window)

    def dates():
        return {p.relative_path.rsplit("/", 1)[-1]: p.date_source for p in window.photos}

    assert dates() == {
        "IMG_9.jpg": "exif",
        "IMG_20170305_101500.jpg": "filename",
        "IMG_1.jpg": "mtime",
    }

    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (TYPE_NAMES["takeout"], True))
    window.source_actions.change_type_interactive(window.sources_by_id[source.id])
    assert no_dialogs[-1][0] == "Change source type" and "2 files" in no_dialogs[-1][1]
    assert window.sources_by_id[source.id].type == "takeout"
    # Both sidecar dates are 2018-06-15, newer than the 2017 filename date: grid reordered.
    assert dates() == {
        "IMG_1.jpg": "takeout_json",
        "IMG_9.jpg": "takeout_json",
        "IMG_20170305_101500.jpg": "filename",
    }
    assert window.photos[-1].relative_path.endswith("IMG_20170305_101500.jpg")
    assert snapshot(src_dir) == before

    # Back to plain, then to Takeout with the folder unplugged: warned, nothing changes.
    window.source_actions.change_source_type(source.id, "plain")
    shutil.rmtree(src_dir)
    window.source_actions.change_type_interactive(window.sources_by_id[source.id])
    assert no_dialogs[-1][0] == "Change source type" and "not available" in no_dialogs[-1][1]
    assert window.sources_by_id[source.id].type == "plain"
    assert dates()["IMG_9.jpg"] == "exif"
    window.close()
    conn.close()


def test_sources_page_lists_sources(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos, "Phone")
    assert window.scanning
    window.show_sources()
    page = window.sources_page
    assert window.pages.currentWidget() is page and window.sidebar.rows["sources"].isChecked()
    assert (window.header.title.text(), window.header.count.text()) == ("Sources", "1 source")
    assert page.header_buttons.isVisible()
    card = page.cards[window.sources[0].id]
    assert list(page.cards) == [window.sources[0].id] and card.name.full_text == "Phone"
    locked = (card.remove_action, card.rescan_button, page.add_button, page.rescan_all_button)
    assert not any(c.isEnabled() for c in locked)  # not while a scan writes
    wait_scan(qtbot, window)
    assert all(c.isEnabled() for c in locked)
    assert card.counts.text() == "3 photos · 0 missing"
    assert card.scanned.text() == "Scanned just now" and card.progress.isHidden()
    assert card.path.full_text == str(photos) and card.not_found.isHidden()
    menu = card.more_button.menu()
    assert [a.text() for a in menu.actions() if a.isVisible() and not a.isSeparator()] == [
        "Rename…",
        "Change type…",
        "Relocate…",
        "Remove missing…",
        "Remove from library…",
    ]
    assert menu.defaultAction() is card.remove_action  # drawn in the error colour
    window.source_actions.rename_source(window.sources[0].id, "Phone backup")
    assert card.name.full_text == "Phone backup"
    window.sidebar.rows["photos"].click()
    assert window.pages.currentIndex() == mw.PAGE_GRID and not page.header_buttons.isVisible()
    window.close()
    conn.close()


def test_source_card_shows_the_scan_then_a_lost_folder(qtbot, photos, tmp_path, no_dialogs):
    window, conn = open_window(qtbot)
    window.show_sources()
    page = window.sources_page
    assert page.empty_label.isVisible()
    source = window.source_actions.add_source(photos, "Phone")
    assert window.pages.currentWidget() is page  # adding and scanning don't leave it
    card = page.cards[source.id]
    page.show_progress(source.id, 1, 4)
    assert not card.progress.isHidden() and card.percent.text() == "25%"
    assert card.scanned.isHidden()
    wait_scan(qtbot, window)
    assert card.progress.isHidden() and card.percent.isHidden()

    photos.rename(tmp_path / "unplugged")
    page.refresh()
    assert not card.not_found.isHidden() and not card.relocate_button.isHidden()
    assert card.scanned.isHidden()
    album_id = db.create_album(conn, "Trip")
    db.add_photos_to_album(conn, album_id, [p.photo_id for p in window.photos])
    window.show_album(next(a for a in db.list_albums(conn) if a.id == album_id))
    window.show_sources()
    window.source_actions.remove_source(source.id)  # takes the album being shown with it
    assert window.pages.currentWidget() is page and window.album is None
    assert page.cards == {} and window.header.count.text() == "0 sources"
    window.close()
    conn.close()


def test_ctrl_o_opens_the_sources_page_then_adds(qtbot, photos, no_dialogs, monkeypatch):
    window, conn = open_window(qtbot)
    added = []
    monkeypatch.setattr(
        window.source_actions,
        "add_source_interactive",
        lambda: added.append(window.pages.currentWidget()),
    )
    window.add_action.trigger()
    window.sources_page.add_button.click()
    assert added == [window.sources_page] * 2
    window.close()
    conn.close()


def test_scanned_text():
    now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    assert scanned_text(None, now) == "Never scanned"
    assert scanned_text("2026-12-04T11:59:30.123456Z", now) == "Scanned just now"
    assert scanned_text("2026-12-04T11:59:00Z", now) == "Scanned 1 minute ago"
    assert scanned_text("2026-12-04T10:00:00Z", now) == "Scanned 2 hours ago"
    assert scanned_text("2026-12-01T10:00:00Z", now) == "Scanned 3 days ago"
    assert scanned_text("2026-10-31T09:15:00Z", now) == "Scanned on 2026-10-31"


def test_add_source_dialog_shows_detection(qtbot, tmp_path):
    from imagory.takeout import Detection
    from imagory.ui.sources_page import AddSourceDialog

    folder = tmp_path / "Takeout"
    dialog = AddSourceDialog(folder, Detection("takeout", "It contains a folder."))
    qtbot.addWidget(dialog)
    assert dialog.label == "Takeout"
    assert dialog.source_type == "takeout"
    dialog.type_combo.setCurrentIndex(0)
    assert dialog.source_type == "plain"


def test_add_source_dialog_offers_cleanup_for_takeout(qtbot, tmp_path):
    from imagory.takeout import Detection
    from imagory.ui.sources_page import AddSourceDialog

    dialog = AddSourceDialog(tmp_path / "Takeout", Detection("takeout", "It contains a folder."))
    qtbot.addWidget(dialog)
    assert not dialog.choice.isHidden()
    assert dialog.clean_up_first  # the default for a Takeout folder
    assert dialog.ok_button.text() == "Continue to cleanup"
    width = dialog.ok_button.sizeHint().width()
    dialog.as_is_radio.setChecked(True)
    assert not dialog.clean_up_first
    assert dialog.ok_button.text() == "Add and scan"
    assert dialog.ok_button.sizeHint().width() == width
    dialog.clean_radio.setChecked(True)
    dialog.type_combo.setCurrentIndex(0)  # plain: nothing to clean up
    assert dialog.choice.isHidden()
    assert not dialog.clean_up_first
    assert dialog.ok_button.text() == "Add and scan"

    plain = AddSourceDialog(tmp_path / "Phone", Detection("plain", "No sidecars."))
    qtbot.addWidget(plain)
    assert plain.choice.isHidden() and not plain.clean_up_first
    assert plain.ok_button.text() == "Add and scan"


def test_cancel_scan_from_ui(qtbot, tmp_path, no_dialogs):
    src = tmp_path / "many"
    for i in range(60):
        make_image(src / f"{i:03}.jpg", (64, 64))
    window, conn = open_window(qtbot)
    window.source_actions.add_source(src)
    window.scan.cancel()
    wait_scan(qtbot, window)
    open_scan_result(window)
    assert no_dialogs[-1][0] in ("Scan cancelled", "Scan finished")
    window.scan.rescan()
    wait_scan(qtbot, window)
    assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 60
    window.close()
    conn.close()


def test_summary_text():
    counts = db.ScanCounts(
        found=10,
        added=5,
        updated=1,
        unchanged=3,
        missing=2,
        errors=1,
        skipped_by_ext={".dng": 3, ".txt": 1},
        found_by_ext={".jpg": 4, ".webp": 2, ".mp4": 1, ".mov": 3},
    )
    summary = ScanSummary("completed", counts, 1)
    text = mw.summary_text(summary)
    assert (
        text.splitlines()[0]
        == "Found: 10 · Photos: 6 (.jpg 4, .webp 2) · Videos: 4 (.mov 3, .mp4 1)"
    )
    assert "Added: 5" in text and "Errors (unreadable files): 1" in text
    assert "Skipped (not supported): 4 (.dng 3, .txt 1)" in text


def test_large_grid_loads_first_page_then_rest(qtbot, tmp_path, no_dialogs, monkeypatch):
    monkeypatch.setattr(grid, "FIRST_PAGE", 5)
    src = tmp_path / "many"
    for i in range(12):
        make_image(src / f"{i:03}.jpg", (16, 16), taken=f"2020:01:{i + 1:02} 00:00:00")
    window, conn = open_window(qtbot)
    window.source_actions.add_source(src)
    wait_scan(qtbot, window)
    assert window.grid.count() == 12  # known from the month counts before the rows
    qtbot.waitUntil(lambda: window.grid_source.complete)
    expected = [p.relative_path for p in db.grid_photos(conn)]
    assert [p.relative_path for p in window.photos] == expected
    assert expected[0] == "011.jpg"
    window.close()
    conn.close()


def test_back_button_and_keys_close_viewer(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    for close in (
        lambda: qtbot.mouseClick(window.viewer.back_button, Qt.MouseButton.LeftButton),
        lambda: qtbot.keyClick(window.viewer, Qt.Key.Key_Backspace),
        lambda: qtbot.mouseClick(window.viewer.canvas, Qt.MouseButton.BackButton),
        window.viewer.close,  # the native window close button uses the same close event
    ):
        window.open_viewer(2)
        assert window.viewer.isVisible()
        close()
        assert not window.viewer.isVisible()
        assert window.pages.currentIndex() == mw.PAGE_GRID
        assert window.grid.current_index() == 2
    window.close()
    conn.close()


def test_scan_batches_appear_in_grid_order_and_viewer_keeps_photo(
    qtbot, photos, no_dialogs, monkeypatch
):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    by_name = {p.relative_path: p for p in window.photos}
    # Pretend the scan had only committed mid.png so far, with the viewer open on it.
    monkeypatch.setattr(
        window.grid_source, "rows_query", lambda conn, limit, offset: [by_name["mid.png"]]
    )
    window.reload_grid()
    assert window.grid.count() == 1
    window.open_viewer(0)
    window._on_scan_added([by_name["old.jpg"], by_name["new.jpg"]])
    assert [p.relative_path for p in window.photos] == ["new.jpg", "mid.png", "old.jpg"]
    assert window.viewer.row == 1 and "mid.png" in window.viewer.status.text()
    assert "2 of 3" in window.viewer.status.text()
    window._on_scan_added([by_name["new.jpg"]])  # already shown: ignored
    assert window.grid.count() == 3
    window.close()
    assert not window.viewer.isVisible()
    conn.close()


def test_rescan_reload_keeps_open_photo(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    window.open_viewer(1)
    window.scan.rescan()
    wait_scan(qtbot, window)
    assert window.viewer.isVisible()
    assert window.viewer.photos is window.photos
    assert "mid.png" in window.viewer.status.text()
    window.close()
    conn.close()


def test_filtering_grid_keeps_preview_open_until_another_photo_is_opened(qtbot, photos, no_dialogs):
    window, conn = open_window(qtbot)
    window.source_actions.add_source(photos)
    wait_scan(qtbot, window)
    window.open_viewer(0)
    viewer = window.viewer

    window.filter_bar.set_filter(db.PhotoFilter(text="old.jpg"))
    assert [photo.relative_path for photo in window.photos] == ["old.jpg"]
    assert viewer.isVisible() and "new.jpg" in viewer.status.text()
    qtbot.keyClick(viewer, Qt.Key.Key_Right)
    assert "mid.png" in viewer.status.text()

    window.open_viewer(0)
    assert window.viewer is viewer and viewer.isVisible()
    assert viewer.photos is window.photos and "old.jpg" in viewer.status.text()
    window.close()
    conn.close()


def test_relocate_warns_when_no_photos_are_in_the_new_folder(
    qtbot, photos, tmp_path, monkeypatch, no_dialogs
):
    empty = tmp_path / "empty"
    empty.mkdir()
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos, "Phone")
    wait_scan(qtbot, window)
    shown = []
    monkeypatch.setattr(mw.SourceActions, "_pick_folder", lambda self, title, start=None: empty)

    def answer(_parent, title, text, *args):
        shown.append((title, text))
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", answer)
    window.source_actions.relocate_source_interactive(source)
    assert shown[0][0] == "Relocate source" and "None of the 3 photos" in shown[0][1]
    assert window.sources_by_id[source.id].root_path == str(photos)  # cancelled: unchanged
    assert not window.scanning

    # A folder that has the photos is relocated to without asking, then rescanned.
    moved = tmp_path / "moved"
    photos.rename(moved)
    monkeypatch.setattr(mw.SourceActions, "_pick_folder", lambda self, title, start=None: moved)
    window.source_actions.relocate_source_interactive(source)
    assert len(shown) == 1
    assert window.scanning
    wait_scan(qtbot, window)
    assert window.sources_by_id[source.id].root_path == str(moved)
    assert len(window.photos) == 3
    window.close()
    conn.close()


def test_remove_asks_first_and_says_files_are_kept(qtbot, photos, monkeypatch, no_dialogs):
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos, "Phone")
    wait_scan(qtbot, window)
    asked = answer_destructive(monkeypatch, source_actions, False)
    window.source_actions.remove_source_interactive(source)
    title, text = asked[0]
    assert title == "Remove “Phone” from Imagory?"
    assert "3 photos" in text and "Your photos on disk are not touched" in text
    assert [s.id for s in window.sources] == [source.id]  # cancelled: kept
    assert len(window.photos) == 3
    window.close()
    conn.close()


def test_remove_source_deletes_and_names_the_albums_it_empties(
    qtbot, photos, monkeypatch, no_dialogs
):
    window, conn = open_window(qtbot)
    source = window.source_actions.add_source(photos, "Phone")
    wait_scan(qtbot, window)
    album_id = db.create_album(conn, "Trip")
    db.add_photos_to_album(conn, album_id, [p.photo_id for p in window.photos])
    window.show_album(next(a for a in db.list_albums(conn) if a.id == album_id))
    asked = answer_destructive(monkeypatch, source_actions)
    window.source_actions.remove_source_interactive(source)
    assert "The album “Trip” would be left empty and will be deleted too." in asked[0][1]
    assert db.list_albums(conn) == []
    assert window.album is None  # the album being shown went with the source
    window.close()
    conn.close()


def test_sidebar_collapse_is_remembered(qtbot, tmp_path, monkeypatch):
    from imagory import preferences

    monkeypatch.setenv("IMAGORY_LIBRARY", str(tmp_path / "lib"))
    window, conn = open_window(qtbot)
    window.resize(1280, 800)
    assert not window.sidebar.collapsed
    window.sidebar_action.trigger()
    assert window.sidebar.collapsed and preferences.load().sidebar_collapsed
    window.sidebar.collapse_row.click()
    assert not window.sidebar.collapsed and not preferences.load().sidebar_collapsed
    assert window.sidebar.isVisible()  # navigation and Settings, even with no sources yet
    window.close()
    conn.close()


def test_sidebar_shortcut_is_a_window_action(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGORY_LIBRARY", str(tmp_path / "lib"))
    window, conn = open_window(qtbot)
    assert window.menuBar().actions() == []  # no menu bar, toolbar or status bar
    assert window.sidebar_action in window.actions()
    assert window.sidebar_action.shortcut().toString() == "Ctrl+B"
    window.close()
    conn.close()
