"""People on the People page and in the filter bar (PRD §8.9)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox, QPushButton  # noqa: E402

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
    for i in range(6):
        make_image(src / f"{i}.jpg", (32, 24), taken=f"2020:01:{i + 1:02} 10:00:00")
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


def tag(conn, relative_path: str, *names: str) -> None:
    file_id = conn.execute(
        "SELECT id FROM files WHERE relative_path = ?", (relative_path,)
    ).fetchone()[0]
    db.set_photo_takeout_metadata(conn, file_id, names, None, False, None)


def person_tiles(window):
    """The shown people's tiles on the People page (the sidebar lists no people)."""
    window.show_people_page()
    return window.people_page.shown.tiles


def open_person(window, tile):
    window.people_page.personRequested.emit(tile.person.id)


def chips(bar) -> list[str]:
    return [b.text() for b in bar.findChildren(QPushButton, "chip")]


def wait_loaded(qtbot, window):
    qtbot.waitUntil(lambda: window.grid_source.complete, timeout=10_000)


def test_people_section_hidden_without_people(window):
    assert person_tiles(window) == []
    assert window.filter_bar._person.isHidden()


def test_people_page_lists_people_and_a_tile_filters_grid(window, qtbot):
    tag(window.conn, "0.jpg", "Anna", "Ben")
    tag(window.conn, "1.jpg", "Anna")
    window.refresh_sidebar()

    tiles = person_tiles(window)
    assert [t.person.name for t in tiles] == ["Anna", "Ben"]  # most photos first
    assert tiles[0].person.photo_count == 2
    assert not window.filter_bar._person.isHidden()

    open_person(window, tiles[0])
    wait_loaded(qtbot, window)
    assert len(window.photos) == 2
    assert window.filter_bar.filter().person_ids == {tiles[0].person.id}
    assert window.sidebar.rows["people"].isChecked()
    assert window.header.title.text() == "Anna"
    assert window.header.count.text() == "2 photos"

    window.filter_bar.clear()
    wait_loaded(qtbot, window)
    assert len(window.photos) == 6


def test_status_text_is_singular_for_one_photo(window, qtbot):
    tag(window.conn, "0.jpg", "Cleo")
    window.refresh_sidebar()
    open_person(window, person_tiles(window)[0])
    wait_loaded(qtbot, window)
    assert window.header.count.text() == "1 photo"


def test_filter_bar_person_combo_chip_and_clear(window, qtbot):
    tag(window.conn, "2.jpg", "Cleo")
    window.refresh_sidebar()
    bar = window.filter_bar
    combo = bar._person
    assert combo.itemText(0) == "Any person"
    combo.activated.emit(1)  # as a pick in the popover
    wait_loaded(qtbot, window)
    assert bar.filter().person_ids
    assert len(window.photos) == 1
    chips = [b for b in bar.findChildren(QPushButton) if b.objectName() == "chip"]
    assert [c.text() for c in chips] == ["Cleo  ✕"]
    assert window.sidebar.rows["people"].isChecked()

    chips[0].click()
    wait_loaded(qtbot, window)
    assert not bar.filter().person_ids
    assert len(window.photos) == 6


def test_picking_more_people_adds_a_chip_each_and_narrows(window, qtbot):
    tag(window.conn, "0.jpg", "Anna", "Ben")
    tag(window.conn, "1.jpg", "Anna")
    window.refresh_sidebar()
    bar = window.filter_bar
    bar._person.activated.emit(1)  # Anna
    assert bar._person.itemText(0) == "Add another person"
    assert bar._person.count() == 2  # only Ben is left to add
    bar._person.activated.emit(1)
    wait_loaded(qtbot, window)
    assert len(window.photos) == 1
    assert chips(bar) == ["Anna  ✕", "Ben  ✕"]
    assert window.header.title.text() == "All photos"
    assert window.header.count.text() == "1 of 6 photos"

    bar.findChildren(QPushButton, "chip")[0].click()
    wait_loaded(qtbot, window)
    assert chips(bar) == ["Ben  ✕"]
    assert window.header.title.text() == "Ben"


def test_a_search_suggestion_replaces_the_text_with_its_filter(window, qtbot):
    tag(window.conn, "0.jpg", "Anna")
    tag(window.conn, "1.jpg", "Annika")
    window.conn.execute("UPDATE people SET hidden = 1 WHERE name = 'Annika'")
    window.refresh_sidebar()
    assert window.sidebar.rows["people"].count.text() == "1"
    bar = window.filter_bar
    bar.search_box.setFocus()
    qtbot.keyClicks(bar.search_box, "ann")
    popup = bar.completer.popup()
    assert popup.isVisible()
    model = bar.completer.completionModel()
    assert [model.index(r, 0).data() for r in range(model.rowCount())] == ["Anna  · person"]

    qtbot.keyClick(popup, Qt.Key.Key_Down)
    qtbot.keyClick(popup, Qt.Key.Key_Return)
    wait_loaded(qtbot, window)
    assert bar.search_box.text() == "" and chips(bar) == ["Anna  ✕"]
    assert len(window.photos) == 1


def test_person_filter_drops_when_person_disappears(window, qtbot):
    tag(window.conn, "3.jpg", "Dee")
    window.refresh_sidebar()
    open_person(window, person_tiles(window)[0])
    wait_loaded(qtbot, window)
    assert len(window.photos) == 1

    window.conn.execute("DELETE FROM photo_people")
    window.conn.commit()
    window.refresh_sidebar()
    wait_loaded(qtbot, window)
    assert not window.filter_bar.filter().person_ids
    assert person_tiles(window) == []
    assert len(window.photos) == 6


def test_people_locked_during_scan(window):
    tag(window.conn, "0.jpg", "Anna")
    window.refresh_sidebar()
    row = window.sidebar.rows["people"]
    assert row.isEnabled()
    window.scan.thread = object()  # pretend a scan runs
    try:
        window.update_actions()
        assert not row.isEnabled()
    finally:
        window.scan.thread = None
    window.update_actions()
    assert row.isEnabled()


def test_photo_matches_rejects_person_filter(window):
    from imagory.ui.grid import photo_matches

    photo = window.photos[0]
    assert photo_matches(db.PhotoFilter(), photo)
    assert not photo_matches(db.PhotoFilter(person_ids=frozenset({1})), photo)
