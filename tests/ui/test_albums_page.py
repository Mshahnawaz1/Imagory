"""The Albums page (docs/ui-revamp.md §6.4): covers, tiles, the empty state and the edits."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QMessageBox, QWidget  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui import albums as dialogs  # noqa: E402
from imagory.ui.albums_page import COVER_MIN, AlbumsPage  # noqa: E402
from imagory.ui.photo_grid import ThumbnailProvider  # noqa: E402
from imagory.ui.places_page import PlacesPage  # noqa: E402

NOW = "2024-01-01T00:00:00Z"


@pytest.fixture
def conn(tmp_path):
    c = db.open_database(tmp_path / "imagory.db")
    yield c
    c.close()


def add_photos(conn, *photos) -> list[int]:
    """Insert ``(path, taken)`` photos into one source; return their ids."""
    source = db.create_source(conn, "/photos", "Photos")
    ids = []
    for path, taken in photos:
        rec = db.FileRecord(path, 10, 1_000, 4, 3, "JPEG", taken, "exif")
        with db.transaction(conn):
            file_id = db.insert_file(conn, source.id, rec, NOW)
        row = conn.execute("SELECT photo_id FROM files WHERE id = ?", (file_id,)).fetchone()
        ids.append(row[0])
    return ids


class Covers(ThumbnailProvider):
    def thumbnail(self, index, item):
        image = QImage(320, 240, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.darkGreen)
        return QPixmap.fromImage(image)


@pytest.fixture
def page(qtbot):
    provider = Covers()
    page = AlbumsPage(provider)
    qtbot.addWidget(page)
    page.resize(900, 600)
    page.show()
    return page


def test_cover_is_the_newest_visible_photo(conn):
    old, new, undated, gone = add_photos(
        conn,
        ("old.jpg", "2001-01-01T00:00:00"),
        ("new.jpg", "2020-01-01T00:00:00"),
        ("undated.jpg", None),
        ("gone.jpg", "2024-01-01T00:00:00"),
    )
    with db.transaction(conn):
        conn.execute("UPDATE files SET status = 'missing' WHERE photo_id = ?", (gone,))
    mixed, only_undated, only_gone, empty = (db.create_album(conn, n) for n in "abcd")
    db.add_photos_to_album(conn, mixed, [old, new, undated, gone])
    db.add_photos_to_album(conn, only_undated, [undated])
    db.add_photos_to_album(conn, only_gone, [gone])

    covers = db.album_covers(conn)
    assert {album: cover.photo_id for album, cover in covers.items()} == {
        mixed: new,
        only_undated: undated,
    }
    # The same row the grid shows for it.
    assert covers[mixed] == db.filtered_grid_photos(conn, db.PhotoFilter(album_id=mixed), 1)[0]


def test_tiles_empty_state_and_layout(conn, page):
    page.set_albums([])
    assert page.empty.isVisible() and not page.grid.isVisible()
    asked = []
    page.newRequested.connect(lambda: asked.append(True))
    page.empty_button.click()
    assert asked == [True]

    for n in range(7):
        db.create_album(conn, f"Album {n}")
    page.set_albums([(a, None) for a in db.list_albums(conn)])
    assert not page.empty.isVisible() and len(page.tiles()) == 7
    page.grab()  # paints the placeholder covers
    for tile in page.tiles():
        cover = tile.cover_rect()
        assert cover.width() >= COVER_MIN and cover.height() == cover.width() * 3 // 4
        assert tile.geometry().right() < page.grid.width()
    assert page.tiles()[0].y() == page.tiles()[1].y() < page.tiles()[-1].y()
    assert page.tiles()[0].accessibleName() == "Album 0, 0 photos"


def test_places_tiles_resize_across_scrollbar_threshold(qtbot):
    parent = QWidget()
    provider = Covers(parent)
    page = PlacesPage(provider, parent)
    qtbot.addWidget(parent)
    parent.resize(500, 1100)
    parent.show()
    page.resize(500, 1100)
    page.show()
    cover = db.GridPhoto(1, 1, "cover.jpg", 4, 3, "JPEG", None, None, None)
    page.set_places([db.PlaceCollection(f"Place {n}", 1, cover) for n in range(9)])
    scrollbar = page.verticalScrollBar()
    qtbot.waitUntil(lambda: scrollbar.maximum() > 0)

    for height in range(1170, 1240):
        page.resize(500, height)
        qtbot.waitUntil(lambda: page.grid.tiles[-1].geometry().bottom() < page.grid.height())
    qtbot.waitUntil(lambda: scrollbar.maximum() == 0)

    page.resize(500, 600)
    qtbot.waitUntil(lambda: scrollbar.maximum() > 0)
    last = page.grid.tiles[-1]
    page.ensureWidgetVisible(last, 0, 0)
    assert page.viewport().rect().contains(last.mapTo(page.viewport(), last.rect().bottomLeft()))


def test_tile_opens_and_offers_rename_and_delete(conn, page, qtbot):
    [photo] = add_photos(conn, ("a.jpg", "2020-01-01T00:00:00"))
    album_id = db.create_album(conn, "Trip")
    db.add_photos_to_album(conn, album_id, [photo])
    [album] = db.list_albums(conn)
    page.set_albums([(album, db.album_covers(conn)[album_id])])
    page.grab()
    [tile] = page.tiles()
    opened, renamed, deleted = [], [], []
    page.albumRequested.connect(opened.append)
    page.renameRequested.connect(renamed.append)
    page.deleteRequested.connect(deleted.append)

    tile.clearFocus()
    assert tile.more_button.isHidden()  # until the tile is hovered or focused
    qtbot.mouseClick(tile, Qt.MouseButton.LeftButton)
    qtbot.keyClick(tile, Qt.Key.Key_Return)
    assert opened == [album, album]
    tile.setFocus()
    qtbot.waitUntil(tile.more_button.isVisible)

    menu = tile.menu()
    rename, pin, delete = menu.actions()
    assert [rename.text(), pin.text(), delete.text()] == ["Rename…", "Pin to sidebar", "Delete…"]
    rename.trigger()
    delete.trigger()
    assert renamed == [album] and deleted == [album]
    page.set_editable(False)
    assert not any(a.isEnabled() for a in tile.menu().actions())
    assert not page.empty_button.isEnabled()

    page.set_albums([(album, None)])  # a refresh keeps the focused tile focused
    qtbot.waitUntil(page.tiles()[0].hasFocus)


def test_create_and_rename(conn, qtbot, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    typed = {"name": "Trips"}
    warnings = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (typed["name"], True))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))

    assert dialogs.create_album_interactive(conn, parent) is not None
    assert dialogs.create_album_interactive(conn, parent) is None  # the name is taken
    assert "already exists" in warnings[-1]
    other = db.create_album(conn, "Other")
    album = next(a for a in db.list_albums(conn) if a.id == other)
    assert not dialogs.rename_album_interactive(conn, album, parent)  # taken too
    typed["name"] = "Pets"
    assert dialogs.rename_album_interactive(conn, album, parent)
    assert [a.name for a in db.list_albums(conn)] == ["Pets", "Trips"]


@pytest.mark.parametrize("pressed", ["Cancel", "Delete album"])
def test_delete_asks_first_and_keeps_the_photos(conn, qtbot, monkeypatch, pressed):
    parent = QWidget()
    qtbot.addWidget(parent)
    [photo] = add_photos(conn, ("a.jpg", "2020-01-01T00:00:00"))
    album_id = db.create_album(conn, "Trip")
    db.add_photos_to_album(conn, album_id, [photo])
    [album] = db.list_albums(conn)
    asked = []

    def press(box):
        asked.append(f"{box.text()} {box.informativeText()}")
        assert box.defaultButton().text().endswith("Cancel")
        next(b for b in box.buttons() if b.text().endswith(pressed)).click()

    monkeypatch.setattr(QMessageBox, "exec", press)
    deleted = dialogs.delete_album_interactive(conn, album, parent)

    assert "photos stay in your library and on disk" in asked[0]
    assert deleted == (pressed == "Delete album")
    assert len(db.list_albums(conn)) == (0 if deleted else 1)
    assert [p.photo_id for p in db.grid_photos(conn)] == [photo]
