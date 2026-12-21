"""Albums in the main window: the Albums page, add and remove, album view, scan lock (PRD §8.8)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from imagory import db, paths  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from tests.imaging import make_image  # noqa: E402


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)


@pytest.fixture
def window(qtbot, tmp_path):
    src = tmp_path / "pics"
    for i in range(8):
        make_image(src / f"{i}.jpg", (32, 24), taken=f"2020:0{1 + i % 2}:{i + 1:02} 10:00:00")
    root = paths.ensure_library_dir()
    conn = db.open_database(paths.db_path(root))
    win = mw.MainWindow(root, conn)
    qtbot.addWidget(win)
    win.resize(900, 700)
    win.show()
    win.source_actions.add_source(src)
    qtbot.waitUntil(lambda: not win.scanning, timeout=60_000)
    qtbot.waitUntil(lambda: win.grid_source.complete, timeout=10_000)
    yield win
    win.close()
    conn.close()


def test_add_show_and_remove_selection(window, qtbot):
    conn = window.conn
    album_id = db.create_album(conn, "Best")
    assert not window.add_to_album_action.isEnabled()  # nothing selected

    window.grid.toggle(0)
    window.grid.click(2, Qt.KeyboardModifier.ShiftModifier)
    assert window.add_to_album_action.isEnabled()
    chosen = window.selected_photo_ids()
    assert len(chosen) == 3

    # Same effect as the dialog: the window passes the selected photo ids to it.
    db.add_photos_to_album(conn, album_id, chosen)
    album = next(a for a in db.list_albums(conn) if a.id == album_id)
    window.show_album(album)
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert sorted(p.photo_id for p in window.photos) == sorted(chosen)
    assert window.header.title.text() == "Best" and window.header.breadcrumb.isVisible()
    assert window.header.count.text() == "3 photos"

    window.grid.toggle(0)
    assert window.remove_from_album_action.isEnabled()
    removed = window.photos[0].photo_id
    window.remove_selection_from_album()
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert removed not in {p.photo_id for p in window.photos}
    assert len(window.photos) == 2
    assert len(db.grid_photos(conn)) == 8  # the photo itself stays

    window.show_album(None)
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert len(window.photos) == 8
    assert window.header.title.text() == "All photos"
    assert not window.header.breadcrumb.isVisible()


def test_album_view_combines_with_the_filter(window, qtbot):
    conn = window.conn
    album_id = db.create_album(conn, "Mix")
    db.add_photos_to_album(conn, album_id, [p.photo_id for p in window.photos])
    window.show_album(next(a for a in db.list_albums(conn) if a.id == album_id))
    window.filter_bar.set_filter(db.PhotoFilter(date_from="2020-02-01"))
    assert window.current_filter().album_id == album_id
    assert window.photos and all(p.taken_at_local >= "2020-02" for p in window.photos)
    assert len(window.photos) < 8


def test_context_menu(window):
    window.grid.toggle(1)
    menu = window.build_grid_menu()
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == [
        "Add to album…",
        "Add to person…",
        "Move to trash…",
    ]
    album_id = db.create_album(window.conn, "Trip")
    window.show_album(next(a for a in db.list_albums(window.conn) if a.id == album_id))
    texts = [a.text() for a in window.build_grid_menu().actions() if not a.isSeparator()]
    assert texts == ["Add to album…", "Remove from album", "Add to person…", "Move to trash…"]


def test_albums_page_new_open_and_back(window, qtbot, monkeypatch):
    header = window.header
    window.sidebar.rows["albums"].click()
    assert window.pages.currentIndex() == mw.PAGE_ALBUMS
    assert window.sidebar.rows["albums"].isChecked()
    assert (header.title.text(), header.count.text()) == ("Albums", "0 albums")
    assert window.albums.new_button.isVisible() and window.albums.page.empty.isVisible()
    assert not window.filter_bar.search_box.isVisible() and not header.filter_button.isVisible()

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Trip", True))
    window.albums.new_button.click()
    assert header.count.text() == "1 album" and not window.albums.page.empty.isVisible()
    [tile] = window.albums.page.tiles()
    assert tile.cover is None

    album = db.list_albums(window.conn)[0]
    db.add_photos_to_album(window.conn, album.id, [p.photo_id for p in window.photos[2:5]])
    newest = window.photos[2].photo_id
    window.refresh_sidebar()
    [tile] = window.albums.page.tiles()
    assert tile.cover.photo_id == newest

    qtbot.mouseClick(tile, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert (header.title.text(), header.breadcrumb.text()) == ("Trip", "‹ Albums")
    assert header.count.text() == "3 photos"
    assert window.albums.rename_button.isVisible() and not window.albums.new_button.isVisible()
    assert header.more_button.menu() is window.albums.album_menu
    texts = [a.text() for a in window.albums.album_menu.actions() if not a.isSeparator()]
    assert texts[-4:] == ["Select all", "Rename album…", "Pin to sidebar", "Delete album…"]

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Trip 2024", True))
    window.albums.rename_button.click()
    assert header.title.text() == "Trip 2024" and window.album.name == "Trip 2024"

    header.breadcrumb.click()
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert window.pages.currentIndex() == mw.PAGE_ALBUMS and window.album is None
    assert not window.albums.rename_button.isVisible()
    window.sidebar.rows["photos"].click()
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert window.pages.currentIndex() == mw.PAGE_GRID and len(window.photos) == 8
    assert not window.albums.new_button.isVisible()


def test_deleting_the_album_shown_returns_to_the_albums_page(window, qtbot, monkeypatch):
    album_id = db.create_album(window.conn, "Gone")
    db.add_photos_to_album(window.conn, album_id, [window.photos[0].photo_id])
    window.show_album(db.list_albums(window.conn)[0])

    def press_delete(box):
        next(b for b in box.buttons() if b.text() == "Delete album").click()

    monkeypatch.setattr(QMessageBox, "exec", press_delete)
    window.albums.delete_action.trigger()
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)
    assert db.list_albums(window.conn) == []
    assert window.pages.currentIndex() == mw.PAGE_ALBUMS and window.album is None
    assert len(db.grid_photos(window.conn)) == 8


def test_album_actions_are_disabled_while_scanning(window, monkeypatch):
    window.grid.toggle(0)
    assert window.add_to_album_action.isEnabled()
    assert window.albums.new_button.isEnabled()
    monkeypatch.setattr(mw.MainWindow, "scanning", property(lambda self: True))
    window.update_actions()
    assert not window.add_to_album_action.isEnabled()
    assert not window.remove_from_album_action.isEnabled()
    assert not window.albums.new_button.isEnabled()
    assert not window.albums.rename_action.isEnabled()
    assert not window.albums.pin_action.isEnabled()
    assert not window.albums.delete_action.isEnabled()
    assert not window.albums.page.editable
    monkeypatch.undo()
    window.update_actions()
    assert window.add_to_album_action.isEnabled()
