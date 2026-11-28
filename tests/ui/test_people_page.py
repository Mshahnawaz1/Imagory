"""The People page and the person bar (PRD §8.9)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path  # noqa: E402

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent, QPixmap  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.people_page import PeoplePage, PersonBar  # noqa: E402
from imagory.ui.photo_grid import ThumbnailProvider  # noqa: E402
from imagory.ui.sidebar import SECTION_ROLE  # noqa: E402
from tests.ui import test_people_ui as people_ui  # noqa: E402

window = people_ui.window
no_dialogs = people_ui.no_dialogs
tag, wait_loaded, section_header = people_ui.tag, people_ui.wait_loaded, people_ui.section_header


def people_window(window):
    """Anna on 0.jpg and 3.jpg, Bo on 1.jpg, Cy (hidden) on 2.jpg."""
    tag(window.conn, "0.jpg", "Anna")
    tag(window.conn, "3.jpg", "Anna")
    tag(window.conn, "1.jpg", "Bo")
    tag(window.conn, "2.jpg", "Cy")
    cy = next(p for p in db.list_people(window.conn) if p.name == "Cy")
    db.set_person_hidden(window.conn, cy.id, True)
    window.refresh_sidebar()
    return window


def tile_names(window):
    page = window.people_page
    return [t.person.name for t in page.shown.tiles], [t.person.name for t in page.hidden.tiles]


def click(widget):
    for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
        widget.event(
            QMouseEvent(
                kind,
                widget.rect().center().toPointF(),
                widget.mapToGlobal(widget.rect().center()).toPointF(),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )


def test_people_header_opens_the_page(window):
    people_window(window)
    sidebar = window.sidebar
    sidebar._on_arrow = False
    sidebar._on_clicked(section_header(window, "people"))
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert sidebar.is_section_expanded("people")
    assert [i.data(SECTION_ROLE) for i in sidebar._list.selectedItems()] == ["people"]
    assert not window.filter_bar.isVisible()
    assert tile_names(window) == (["Anna", "Bo"], ["Cy"])
    assert not window.people_page.hidden.isVisible()  # hidden people start closed
    window.people_page.hidden_toggle.click()
    assert window.people_page.hidden.isVisible()


def test_people_menu_opens_the_page_and_shows_newest_photo_as_cover(window):
    people_window(window)
    window.people.show_all_action.trigger()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    anna = window.people_page.shown.tiles[0]
    assert anna.cover.relative_path == "3.jpg"  # the newer of Anna's two photos


def test_tile_opens_the_person_with_a_bar_and_back_returns(window, qtbot):
    people_window(window)
    window.show_people_page()
    click(window.people_page.shown.tiles[1])  # Bo
    wait_loaded(qtbot, window)
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert [p.relative_path for p in window.photos] == ["1.jpg"]
    assert window.person_bar.isVisible()
    assert "Bo" in window.person_bar.name.text()
    assert [b.text() for b in window.person_bar.buttons] == [
        "Rename…",
        "Merge with…",
        "Hide",
        "Delete…",
    ]
    window.person_bar.backRequested.emit()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert not window.person_bar.isVisible()


def test_person_bar_edits_and_locks(window, qtbot):
    people_window(window)
    bo = next(p for p in db.list_people(window.conn) if p.name == "Bo")
    window.show_person(bo.id)
    wait_loaded(qtbot, window)
    hide = next(b for b in window.person_bar.buttons if b.text() == "Hide")
    hide.click()
    assert next(p for p in db.list_people(window.conn) if p.name == "Bo").hidden
    assert [b.text() for b in window.person_bar.buttons][2] == "Unhide"
    window.person_bar.set_actions_enabled(False)
    assert not any(b.isEnabled() for b in window.person_bar.buttons)


def test_edits_on_the_page_stay_on_the_page(window, monkeypatch):
    people_window(window)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Bob", True))
    window.show_people_page()
    bo = window.people_page.shown.tiles[1].person
    window.people.rename_interactive(bo)
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert tile_names(window) == (["Anna", "Bob"], ["Cy"])
    window.people.delete_interactive(window.people_page.shown.tiles[1].person)
    assert tile_names(window) == (["Anna"], ["Cy"])


def test_tile_menu_button_opens_the_person_menu(window, monkeypatch):
    people_window(window)
    window.show_people_page()
    shown = []

    class Menu:  # stands in for the modal QMenu
        def exec(self, pos):
            shown.append(pos)

        def deleteLater(self):
            pass

    asked = []
    monkeypatch.setattr(window.people, "person_menu", lambda pid: asked.append(pid) or Menu())
    tile = window.people_page.shown.tiles[0]
    tile.menu_button.click()
    assert asked == [tile.person.id]
    assert isinstance(shown[0], QPoint)


def test_sidebar_navigation_leaves_the_page(window):
    people_window(window)
    window.show_people_page()
    window.sidebar.allPhotosRequested.emit()
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert window.filter_bar.controls.isVisible()


def test_page_is_locked_during_scans(window):
    people_window(window)
    window.show_people_page()
    window.scan.thread = object()  # pretend a scan runs
    try:
        window.update_actions()
        assert not window.people_page.isEnabled()
        assert not window.people.show_all_action.isEnabled()
    finally:
        window.scan.thread = None
        window.update_actions()
    assert window.people_page.isEnabled()


def test_empty_page_says_how_to_add_people(window):
    window.show_people_page()
    assert window.people_page.empty.isVisible()
    assert tile_names(window) == ([], [])
    assert not window.people_page.hidden_toggle.isVisible()


def test_tiles_fill_rows():
    from imagory.ui.people_page import GAP, TILE_MAX, TILE_MIN, _TileFlow

    assert _TileFlow._columns(TILE_MIN) == (1, TILE_MIN)
    columns, side = _TileFlow._columns(1000)
    assert columns == (1000 + GAP) // (TILE_MIN + GAP)
    assert TILE_MIN <= side <= TILE_MAX
    assert columns * side + (columns - 1) * GAP <= 1000


class ColourProvider(ThumbnailProvider):
    """Hands out one flat colour pixmap and records which items it was asked for."""

    def __init__(self, colour: str) -> None:
        super().__init__()
        self.pixmap = QPixmap(64, 64)
        self.pixmap.fill(QColor(colour))
        self.asked: list[object] = []

    def thumbnail(self, index, item):
        self.asked.append(item)
        return self.pixmap


FACE = db.FaceCrop(1, 10, "m", "ab" * 8, 0, Path("p.jpg"), (0.2, 0.2, 0.6, 0.6))
PHOTO = db.GridPhoto(10, 1, "p.jpg", 64, 64, "JPEG", None, None, "cd" * 8)


def test_covers_use_the_matching_provider_and_fall_back(qtbot):
    photos, faces = ColourProvider("#0000FF"), ColourProvider("#FF0000")
    page = PeoplePage(photos, face_crops=faces)
    qtbot.addWidget(page)
    page.resize(500, 400)
    page.set_people(
        [
            (db.Person(1, "Ana", 3), FACE),
            (db.Person(2, "Bo", 2), PHOTO),
            (db.Person(3, "Cy", 1), None),
        ]
    )
    page.show()
    ana, bo, cy = page.shown.tiles
    assert ana.grab().toImage().pixelColor(ana.width() // 2, 30).red() > 200
    assert bo.grab().toImage().pixelColor(bo.width() // 2, 30).blue() > 200
    assert faces.asked and all(item is FACE for item in faces.asked)
    assert photos.asked and all(item is PHOTO for item in photos.asked)


def test_avatars_are_round(qtbot):
    photos = ColourProvider("#0000FF")
    page = PeoplePage(photos)
    qtbot.addWidget(page)
    page.resize(500, 400)
    page.set_people([(db.Person(2, "Bo", 2), PHOTO)])
    page.show()
    tile = page.shown.tiles[0]
    image = tile.grab().toImage()
    corner = image.pixelColor(2, 2)
    assert corner.blue() - corner.red() < 50  # the square's corner is outside the circle
    assert image.pixelColor(image.width() // 2, 30).blue() > 200


def test_face_cover_without_a_face_provider_shows_the_initial(qtbot):
    page = PeoplePage(ColourProvider("#0000FF"))
    qtbot.addWidget(page)
    page.set_people([(db.Person(1, "Ana", 3), FACE)])
    assert page.cover_pixmap(FACE) is None


def test_person_bar_avatar_uses_a_face_crop_then_a_photo(qtbot):
    photos, faces = ColourProvider("#0000FF"), ColourProvider("#FF0000")
    bar = PersonBar(photos, face_crops=faces)
    qtbot.addWidget(bar)
    bar.show()
    bar.set_person(db.Person(1, "Ana", 3), FACE, [])
    assert bar.avatar.grab().toImage().pixelColor(20, 20).red() > 200
    bar.set_person(db.Person(1, "Ana", 3), PHOTO, [])
    assert bar.avatar.grab().toImage().pixelColor(20, 20).blue() > 200
    bar.set_person(db.Person(1, "Ana", 3), None, [])  # the initial: neither picture
    pixel = bar.avatar.grab().toImage().pixelColor(20, 3)
    assert abs(pixel.red() - pixel.blue()) < 50  # a grey tile with a letter, no picture


def test_late_face_crops_repaint_the_tiles(qtbot):
    faces = ColourProvider("#FF0000")
    page = PeoplePage(ColourProvider("#0000FF"), face_crops=faces)
    qtbot.addWidget(page)
    page.set_people([(db.Person(1, "Ana", 3), FACE)])
    page.show()
    before = len(faces.asked)
    faces.ready.emit(0)
    qtbot.waitUntil(lambda: len(faces.asked) > before)
