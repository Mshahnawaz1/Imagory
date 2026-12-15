"""The People page and a person's page header (PRD §8.9, docs/ui-revamp.md §6.3)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path  # noqa: E402

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent, QPixmap  # noqa: E402
from PySide6.QtWidgets import QInputDialog  # noqa: E402

from imagory import db, preferences  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.main_window import people as people_controller  # noqa: E402
from imagory.ui.people_page import (  # noqa: E402
    GAP,
    GROUPS_TAB,
    HIDDEN_TAB,
    TILE_HEIGHT,
    TILE_WIDTH,
    PeoplePage,
    PersonAvatar,
)
from imagory.ui.photo_grid import ThumbnailProvider  # noqa: E402
from tests.destructive import answer_destructive  # noqa: E402
from tests.ui import test_people_ui as people_ui  # noqa: E402

window = people_ui.window
no_dialogs = people_ui.no_dialogs
tag, wait_loaded = people_ui.tag, people_ui.wait_loaded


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


def menu_texts(window):
    window.people.fill_header_menu()
    return [a.text() for a in window.people.header_menu.actions()]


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


def test_people_row_opens_the_page(window):
    people_window(window)
    window.sidebar.rows["people"].click()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert window.sidebar.rows["people"].isChecked()
    assert window.header.title.text() == "People"
    assert window.header.count.text() == "2 people"
    assert not window.filter_bar.isVisible()
    assert tile_names(window) == (["Anna", "Bo"], ["Cy"])
    page = window.people_page
    assert [page.tabs.tabText(i) for i in range(3)] == [
        "People  2",
        "Unnamed groups  0",
        "Hidden  1",
    ]
    assert page.shown.isVisible() and not page.hidden.isVisible()
    page.show_tab(HIDDEN_TAB)
    assert page.hidden.isVisible() and not page.shown.isVisible()
    page.show_tab(GROUPS_TAB)
    assert window.face_groups.page.isVisible() and window.face_groups.page.empty.isVisible()
    assert not page.search_box.isEnabled()


def test_the_header_search_filters_people_by_name(window):
    people_window(window)
    window.show_people_page()
    page = window.people_page
    assert page.search_box.isVisible() and not window.filter_bar.search_box.isVisible()
    page.search_box.setText("an")
    assert tile_names(window) == (["Anna"], [])
    assert page.hidden_empty.text() == "No people match your search."
    assert page.tabs.tabText(0) == "People  2"  # the counts stay the totals
    assert window.header.count.text() == "2 people"
    window.sidebar.rows["settings"].click()
    assert not page.search_box.isVisible() and not window.filter_bar.search_box.isVisible()
    window.sidebar.rows["photos"].click()
    assert window.filter_bar.search_box.isVisible() and not page.search_box.isVisible()
    assert page.search_box.window() is window  # kept in the header, not a window of its own


def test_hint_links_to_face_recognition_and_is_dismissed_for_good(window):
    people_window(window)
    window.show_people_page()
    page = window.people_page
    assert page.hint.isVisible()  # no extension installed
    page.settingsRequested.emit()
    assert window.pages.currentIndex() == mw.PAGE_SETTINGS
    window.show_people_page()
    page.dismiss_button.click()
    assert not page.hint.isVisible() and preferences.load().people_hint_dismissed
    window.show_people_page()
    assert not page.hint.isVisible()
    page.show_tab(GROUPS_TAB)
    assert page.face_action.text() == "Set up face recognition"
    page.face_action.click()
    assert window.pages.currentIndex() == mw.PAGE_SETTINGS


def test_people_menu_opens_the_page_and_shows_newest_photo_as_cover(window):
    people_window(window)
    window.people.show_all_action.trigger()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    anna = window.people_page.shown.tiles[0]
    assert anna.cover.relative_path == "3.jpg"  # the newer of Anna's two photos


def test_tile_opens_the_person_with_a_breadcrumb_and_back_returns(window, qtbot):
    people_window(window)
    window.show_people_page()
    click(window.people_page.shown.tiles[1])  # Bo
    wait_loaded(qtbot, window)
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert [p.relative_path for p in window.photos] == ["1.jpg"]
    header = window.header
    assert header.breadcrumb.text() == "‹ People" and header.title.text() == "Bo"
    assert window.people.avatar.isVisible() and window.people.avatar.person.name == "Bo"
    assert header.title_button.isVisible()
    assert header.title_button.defaultAction() is window.people.rename_action
    assert not header.title_button.icon().isNull()
    assert header.more_button.menu() is window.people.header_menu
    assert menu_texts(window) == [
        *[a.text() for a in window.photos_menu.actions()],
        "",
        "Merge with…",
        "Hide",
        "Delete…",
    ]
    header.breadcrumb.click()
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE
    assert not window.people.avatar.isVisible() and not header.title_button.isVisible()


def test_header_edits_and_locks(window, qtbot, monkeypatch):
    people_window(window)
    bo = next(p for p in db.list_people(window.conn) if p.name == "Bo")
    window.show_person(bo.id)
    wait_loaded(qtbot, window)
    window.people.fill_header_menu()
    next(a for a in window.people.header_menu.actions() if a.text() == "Hide").trigger()
    assert next(p for p in db.list_people(window.conn) if p.name == "Bo").hidden
    assert window.header.title.text() == "Bo (hidden)"
    assert "Unhide" in menu_texts(window)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Bob", True))
    window.header.title_button.click()
    assert window.header.title.text() == "Bob (hidden)"
    window.scan.thread = object()  # pretend a scan runs
    try:
        window.update_actions()
        assert not window.people.rename_action.isEnabled()
        window.people.fill_header_menu()
        edits = window.people.header_menu.actions()[-3:]
        assert not any(a.isEnabled() for a in edits)
    finally:
        window.scan.thread = None
        window.update_actions()
    assert window.people.rename_action.isEnabled()


def test_edits_on_the_page_stay_on_the_page(window, monkeypatch):
    people_window(window)
    answer_destructive(monkeypatch, people_controller)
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
    window.sidebar.rows["photos"].click()
    assert window.pages.currentIndex() == mw.PAGE_GRID
    assert window.filter_bar.search_box.isVisible()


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
    assert window.people_page.tabs.tabText(2) == "Hidden  0"


def test_tiles_fill_rows(qtbot):
    page = PeoplePage(ColourProvider("#0000FF"))
    qtbot.addWidget(page)
    page.set_people([(db.Person(i, f"P{i}", 1), None) for i in range(9)])
    flow = page.shown
    page.show()
    page.resize(700 + 48, 800)  # 24 px padding on each side
    qtbot.waitUntil(lambda: flow.width() == 700)
    columns = flow.columns(700)
    assert columns == (700 + GAP) // (TILE_WIDTH + GAP) == 4
    assert [t.y() for t in flow.tiles[:columns]] == [0] * columns
    assert flow.tiles[columns].pos() == QPoint(0, TILE_HEIGHT + GAP)
    assert flow.heightForWidth(700) == 3 * TILE_HEIGHT + 2 * GAP
    assert flow.columns(10) == 1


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


def test_header_avatar_uses_a_face_crop_then_a_photo(qtbot):
    photos, faces = ColourProvider("#0000FF"), ColourProvider("#FF0000")
    avatar = PersonAvatar(photos, face_crops=faces)
    qtbot.addWidget(avatar)
    avatar.show()
    avatar.set_person(db.Person(1, "Ana", 3), FACE)
    assert avatar.grab().toImage().pixelColor(14, 14).red() > 200
    avatar.set_person(db.Person(1, "Ana", 3), PHOTO)
    assert avatar.grab().toImage().pixelColor(14, 14).blue() > 200
    avatar.set_person(db.Person(1, "Ana", 3), None)  # the initial: neither picture
    pixel = avatar.grab().toImage().pixelColor(14, 3)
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
