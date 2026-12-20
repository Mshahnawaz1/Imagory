"""The face pages wired into the main window with the fake helper: the Unnamed groups tab,
naming, Takeout chips, hide and unhide, the person's Faces section, Choose cover face,
Review suggestions end to end, and the lock while results are applied (offscreen Qt)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from imagory import db  # noqa: E402
from imagory.faces import extension  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.people_page import GROUPS_TAB, PEOPLE_TAB  # noqa: E402
from imagory.ui.person_faces import ReviewSuggestionsDialog  # noqa: E402
from tests.fake_faces_helper import FAKE_MODEL, command  # noqa: E402
from tests.imaging import make_image  # noqa: E402
from tests.ui import test_faces_run as run  # noqa: E402
from tests.ui.test_people_ui import tag  # noqa: E402

# The fixtures of the face run tests: the fake extension, message boxes, a scanned library.
fake_extension, boxes, before, window = run.fake_extension, run.boxes, run.before, run.window

pytestmark = pytest.mark.usefixtures("qapp")

MODEL = FAKE_MODEL.id


@pytest.fixture
def photos(tmp_path):
    """Two people with three photos each (two groups), three others, nobody and bad."""
    src = tmp_path / "photos"
    for k in (1, 2):
        make_image(src / f"person-{k}.jpg", color=(k * 30, 10, 10))
        make_image(src / f"person-{k}-b.jpg", color=(k * 30, 100, 10))
        make_image(src / f"person-{k}-c.jpg", color=(k * 30, 150, 10))
    for k in (3, 4, 5):
        make_image(src / f"person-{k}.jpg", color=(k * 30, 10, 10))
    make_image(src / "nobody.jpg", color=(10, 200, 10))
    make_image(src / "bad.jpg", color=(10, 10, 200))
    return src


@pytest.fixture
def faced(window, qtbot):
    """The window after a face run and its group step: two groups of three faces."""
    window.faces.start(run.source(window))
    run.wait_run(window, qtbot)
    assert [g.faces for g in groups(window)] == [3, 3]
    return window


def groups(window) -> list[db.FaceGroup]:
    return db.list_face_groups(window.conn, MODEL)


def group_of(window, name: str) -> db.FaceGroup:
    """The group of the photos named ``person-<k>*``: it holds those photos' faces."""
    for group in groups(window):
        rows = window.conn.execute(
            "SELECT f.relative_path FROM faces fa JOIN files f ON f.photo_id = fa.photo_id "
            "WHERE fa.group_id = ?",
            (group.id,),
        )
        if all(r[0].startswith(name) for r in rows):
            return group
    raise AssertionError(name)


def group_faces(window, group: db.FaceGroup) -> list[int]:
    rows = window.conn.execute("SELECT id FROM faces WHERE group_id = ? ORDER BY id", (group.id,))
    return [r[0] for r in rows]


def open_page(window):
    """The Unnamed groups tab of the People page."""
    window.show_people_page()
    window.people_page.show_tab(GROUPS_TAB)
    return window.face_groups.page


def tile_of(window, group: db.FaceGroup):
    return next(t for t in window.face_groups.page.tiles() if t.group.id == group.id)


def person(window, name: str) -> db.Person:
    return next(p for p in db.list_people(window.conn) if p.name == name)


def select_tile(strip, index: int) -> None:
    strip.tiles()[index].clicked.emit(Qt.KeyboardModifier.NoModifier)


def show_person(window, qtbot, person_id: int) -> None:
    window.refresh_sidebar()  # the person filter learns of people made since
    window.show_person(person_id)
    qtbot.waitUntil(lambda: window.grid_source.complete)


def test_the_unnamed_groups_tab_counts_and_lists_the_groups(window, qtbot):
    page = open_page(window)
    assert page.empty.isVisible()
    assert window.people_page.tabs.tabText(GROUPS_TAB) == "Unnamed groups  0"
    window.faces.start(run.source(window))
    run.wait_run(window, qtbot)

    assert window.people_page.tabs.tabText(GROUPS_TAB) == "Unnamed groups  2"
    assert window.pages.currentIndex() == mw.PAGE_PEOPLE and page.isVisible()
    assert sorted(t.group.faces for t in page.tiles()) == [3, 3]
    assert not window.face_groups.strip.isVisible()
    assert window.sidebar.rows["people"].isChecked()
    window.sidebar.rows["photos"].click()  # leaving the page shows the grid again
    assert window.pages.currentWidget() is window.grid_page


def test_people_opens_without_building_group_tiles(faced):
    faced.sidebar.rows["people"].click()
    page = faced.people_page
    groups_page = faced.face_groups.page
    assert faced.pages.currentIndex() == mw.PAGE_PEOPLE
    assert page.tabs.tabText(GROUPS_TAB) == "Unnamed groups  2"
    assert not groups_page.tiles()

    page.show_tab(GROUPS_TAB)
    tiles = groups_page.tiles()
    assert len(tiles) == 2
    page.show_tab(PEOPLE_TAB)
    page.show_tab(GROUPS_TAB)
    assert groups_page.tiles() == tiles


def test_naming_a_group_with_a_new_name(faced, boxes):
    window = faced
    group = group_of(window, "person-1")
    open_page(window)

    window.face_groups.page.nameEntered.emit([group.id], "Ana")

    ana = person(window, "Ana")
    assert boxes["question"] == []
    assert [g.id for g in groups(window)] == [group_of(window, "person-2").id]
    assert [f.assignment for f in db.person_faces(window.conn, ana.id, MODEL)] == ["confirmed"] * 3
    assert [t.group.faces for t in window.face_groups.page.tiles()] == [3]
    assert window.activity.message() == "Named 1 group “Ana”."
    assert window.people_page.tabs.tabText(GROUPS_TAB) == "Unnamed groups  1"


def test_a_join_confirmed_after_edits_locked_changes_nothing(faced, monkeypatch):
    db.find_or_create_person(faced.conn, "Ana")

    def yes_but_locked(*_args):  # a group step started writing while the box was open
        faced.faces._applying = True
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", yes_but_locked)
    faced.face_groups.name_groups([groups(faced)[0].id], "Ana")

    faced.faces._applying = False
    assert len(groups(faced)) == 2


def test_naming_a_group_with_an_existing_name_asks_first(faced, boxes, monkeypatch):
    window = faced
    tag(window.conn, "nobody.jpg", "Ana")  # people are listed once they have a photo
    ana = person(window, "Ana").id
    group = group_of(window, "person-1")
    open_page(window)
    answers = iter([QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: next(answers)))

    window.face_groups.page.nameEntered.emit([group.id], "ana")
    assert len(groups(window)) == 2  # cancelled
    window.face_groups.page.nameEntered.emit([group.id], "ana")

    assert len(groups(window)) == 1
    assert len(db.person_faces(window.conn, ana, MODEL)) == 3
    assert person_names(window) == ["Ana"]


def test_naming_a_group_with_an_alias_or_a_photoless_name_asks_first(faced, monkeypatch):
    window = faced
    tag(window.conn, "nobody.jpg", "Ana")
    db.rename_person(window.conn, person(window, "Ana").id, "Anna")  # "Ana" is an alias now
    db.find_or_create_person(window.conn, "Bo")  # no visible photos
    asked = []

    def question(parent, title, text, *rest):
        asked.append(text)
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    group = group_of(window, "person-1")

    window.face_groups.name_groups([group.id], "ana")
    window.face_groups.name_groups([group.id], "BO")

    assert asked == ["Join this group to “Anna”?", "Join this group to “Bo”?"]
    assert len(groups(window)) == 2 and person_names(window) == ["Anna"]


def test_a_group_step_refreshes_the_pages_when_its_results_are_written(faced):
    window = faced
    seen = []
    window.faces.changed.connect(lambda: seen.append(window.faces.applying))

    window.faces._on_applying(True)
    assert seen == []
    window.faces._on_applying(False)
    assert seen == [False]


def test_name_these_names_every_selected_group(faced):
    window = faced
    page = open_page(window)
    page.nameEntered.emit([g.id for g in groups(window)], "Twins")

    assert groups(window) == []
    assert len(db.person_faces(window.conn, person(window, "Twins").id, MODEL)) == 6
    assert window.people_page.tabs.tabText(GROUPS_TAB) == "Unnamed groups  0"
    assert page.empty.isVisible() or not page.tiles()


def test_a_takeout_chip_appears_and_yes_names_the_group(faced):
    window = faced
    for path in ("person-1.jpg", "person-1-b.jpg", "person-1-c.jpg"):
        tag(window.conn, path, "Ana")
    window.refresh_sidebar()
    page = open_page(window)
    ana = person(window, "Ana")
    group = group_of(window, "person-1")
    other = group_of(window, "person-2")
    assert tile_of(window, group).suggestion == (ana.id, "Ana")
    assert tile_of(window, other).suggestion is None

    tile_of(window, group).yes.click()

    assert len(db.person_faces(window.conn, ana.id, MODEL)) == 3
    assert [t.group.id for t in page.tiles()] == [other.id]


def test_no_to_a_chip_remembers_it_is_not_them(faced):
    window = faced
    for path in ("person-1.jpg", "person-1-b.jpg", "person-1-c.jpg"):
        tag(window.conn, path, "Ana")
    window.refresh_sidebar()
    open_page(window)
    ana = person(window, "Ana")
    group = group_of(window, "person-1")

    tile_of(window, group).no.click()

    assert db.group_rejected_people(window.conn, MODEL)[group.id] == {ana.id}
    assert len(groups(window)) == 2 and db.person_faces(window.conn, ana.id, MODEL) == []
    assert tile_of(window, group).suggestion is None  # excluded now


def test_a_hidden_person_is_never_suggested(faced):
    window = faced
    for path in ("person-1.jpg", "person-1-b.jpg", "person-1-c.jpg"):
        tag(window.conn, path, "Ana")
    db.set_person_hidden(window.conn, person(window, "Ana").id, True)
    open_page(window)
    assert tile_of(window, group_of(window, "person-1")).suggestion is None


def test_hide_and_unhide_a_group(faced):
    window = faced
    page = open_page(window)
    group = group_of(window, "person-1")

    page.hideRequested.emit([group.id])
    assert [g.hidden for g in groups(window) if g.id == group.id] == [True]
    assert [t.group.id for t in page.hidden.flow.tiles] == [group.id]

    page.unhideRequested.emit(group.id)
    assert [g.hidden for g in groups(window)] == [False, False]
    assert page.hidden.flow.tiles == []


def test_the_person_section_rejects_faces_and_sets_the_cover(faced, qtbot):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    ids = group_faces(window, group_of(window, "person-1"))
    db.confirm_faces(window.conn, ana, ids)
    window.refresh_sidebar()

    show_person(window, qtbot, ana)
    strip = window.face_groups.strip
    assert strip.isVisible() and [t.crop.face_id for t in strip.tiles()] == ids
    assert strip.reject_button.text() == "Not Ana"
    assert window.people.avatar.cover.face_id == ids[0]  # the best face, until one is chosen

    window.face_groups.use_as_cover(ids[2])
    assert window.people.avatar.cover.face_id == ids[2]
    assert window.people.with_covers()[0][1].face_id == ids[2]

    select_tile(strip, 0)
    window.face_groups.reject_faces(strip.selected_ids())
    assert [t.crop.face_id for t in strip.tiles()] == ids[1:]
    assert db.face_counts(window.conn, MODEL).faces == 9  # the face is kept, to be placed

    window.show_person(person(window, "Ana").id)
    other = db.find_or_create_person(window.conn, "Bo")
    show_person(window, qtbot, other)
    assert not strip.isVisible()  # no faces, no strip


def test_choose_cover_face_uses_the_selected_face(faced, qtbot):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    ids = group_faces(window, group_of(window, "person-1"))
    db.confirm_faces(window.conn, ana, ids)
    window.refresh_sidebar()
    show_person(window, qtbot, ana)
    strip = window.face_groups.strip

    labels = [text for text, _slot in window.people.person_actions(person(window, "Ana"))]
    assert "Choose cover face…" in labels
    assert not strip.expanded
    window.face_groups.choose_cover(person(window, "Ana"))  # nothing selected
    assert "click one face" in window.activity.message()
    assert strip.expanded

    select_tile(strip, 1)
    window.face_groups.choose_cover(person(window, "Ana"))
    assert window.people.avatar.cover.face_id == ids[1]


def test_the_section_scrolls_with_the_photos_and_counts_suggestions(faced, qtbot):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    ones = group_faces(window, group_of(window, "person-1"))
    db.confirm_faces(window.conn, ana, ones[:1])
    window.refresh_sidebar()
    show_person(window, qtbot, ana)
    grid, strip = window.grid, window.face_groups.strip

    assert strip.parentWidget() is grid.viewport() and not strip.expanded
    assert grid.visual_rect(0).top() > strip.geometry().bottom()
    qtbot.waitUntil(lambda: "to review" in strip.header_button.text(), timeout=run.WAIT)
    assert strip.header_button.text() == "Faces  ·  1 face  ·  1 suggestion to review"

    top = grid.visual_rect(0).top()
    strip.header_button.click()
    qtbot.waitUntil(lambda: grid.visual_rect(0).top() > top)  # the photos move down
    assert grid.visual_rect(0).top() > strip.geometry().bottom()

    db.confirm_faces(window.conn, ana, ones[1:])
    window.people.changed()  # an edit counts again
    qtbot.waitUntil(lambda: strip.header_button.text().endswith("no suggestions"), timeout=run.WAIT)

    window.sidebar.rows["photos"].click()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    assert not strip.isVisible()
    assert grid.visual_rect(0).top() == top - strip_space(window, ana, qtbot)


def strip_space(window, person_id, qtbot) -> int:
    """The height the collapsed section takes above a person's photos."""
    show_person(window, qtbot, person_id)
    window.face_groups.strip.set_expanded(False)
    window.grid.fit_top_widget()
    space = window.grid.visual_rect(0).top()
    window.sidebar.rows["photos"].click()
    qtbot.waitUntil(lambda: window.grid_source.complete)
    return space - window.grid.visual_rect(0).top()


def wait_review(window, qtbot) -> ReviewSuggestionsDialog:
    qtbot.waitUntil(lambda: bool(window.findChildren(ReviewSuggestionsDialog)))
    dialog = window.findChildren(ReviewSuggestionsDialog)[0]
    qtbot.waitUntil(lambda: bool(dialog.tiles()), timeout=run.WAIT)
    return dialog


@pytest.mark.parametrize("accept", [True, False])
def test_review_suggestions_end_to_end(faced, qtbot, accept):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    group = group_of(window, "person-1")
    ones = group_faces(window, group)
    db.confirm_faces(window.conn, ana, ones[:1])
    # One member matches Ana, but the answer still applies to the entire group.
    other_face = group_of(window, "person-2").cover.face_id
    window.conn.execute(
        "UPDATE faces SET embedding = (SELECT embedding FROM faces WHERE id = ?) WHERE id = ?",
        (other_face, ones[2]),
    )
    window.refresh_sidebar()
    show_person(window, qtbot, ana)

    window.face_groups.strip.review_button.click()
    dialog = wait_review(window, qtbot)

    (tile,) = dialog.tiles()
    assert tile.crop.face_id == ones[1]
    assert tile.suggestion.face_ids == tuple(ones[1:])
    assert tile.count_text == "2 faces"
    tile.cycle()  # Yes
    if not accept:
        tile.cycle()  # No
    dialog.done_button.click()

    assert [f.crop.face_id for f in db.person_faces(window.conn, ana, MODEL)] == (
        ones if accept else ones[:1]
    )
    assert any(g.id == group.id for g in groups(window)) is not accept
    rejected = window.conn.execute(
        "SELECT face_id FROM face_rejections WHERE person_id = ? ORDER BY face_id", (ana,)
    )
    assert [r[0] for r in rejected] == ([] if accept else ones[1:])
    qtbot.waitUntil(
        lambda: window.face_groups.strip.header_button.text().endswith("no suggestions"),
        timeout=run.WAIT,
    )
    qtbot.waitUntil(lambda: window.face_groups.similar is None, timeout=run.WAIT)
    if not accept:
        window.faces.start(run.source(window), regroup=True)
        run.wait_run(window, qtbot)
        assert [f.crop.face_id for f in db.person_faces(window.conn, ana, MODEL)] == ones[:1]
        assert not set(ones[1:]) & {
            face.face_id for face in db.review_faces(window.conn, ana, MODEL)
        }


def test_review_suggestions_shows_a_failure_in_the_dialog(faced, qtbot, monkeypatch):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    db.confirm_faces(window.conn, ana, group_faces(window, group_of(window, "person-1"))[:1])
    show_person(window, qtbot, ana)
    monkeypatch.setattr(extension, "helper_command", lambda i: command("garbage"))

    window.face_groups.strip.review_button.click()
    qtbot.waitUntil(lambda: bool(window.findChildren(ReviewSuggestionsDialog)))
    dialog = window.findChildren(ReviewSuggestionsDialog)[0]
    qtbot.waitUntil(lambda: not dialog.busy.text().startswith("Looking"), timeout=run.WAIT)

    assert dialog.busy.isVisible() and dialog.busy.text() and not dialog.tiles()
    dialog.reject()


def test_review_suggestions_without_the_extension_says_so(faced, qtbot, boxes, monkeypatch):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    db.confirm_faces(window.conn, ana, group_faces(window, group_of(window, "person-1"))[:1])
    show_person(window, qtbot, ana)
    monkeypatch.setattr(extension, "installed", lambda root: None)

    window.face_groups.strip.review_button.click()

    assert window.findChildren(ReviewSuggestionsDialog) == []
    assert window.face_groups.similar is None
    assert "needs the face recognition extension" in boxes["information"][-1][1]


def test_every_edit_is_off_while_results_are_applied(faced, qtbot):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    ones = group_faces(window, group_of(window, "person-1"))
    db.confirm_faces(window.conn, ana, ones[:2])
    page = open_page(window)
    group = group_of(window, "person-2")
    window.faces._on_applying(True)
    assert window.people_locked

    assert not page.actions_enabled and not page.name_these.isEnabled()
    assert not any(t.name_box.isEnabled() or t.yes.isEnabled() for t in page.tiles())
    page.nameEntered.emit([group.id], "Bo")
    page.hideRequested.emit([group.id])
    page.suggestionAnswered.emit(group.id, ana, True)
    assert [g.hidden for g in groups(window)] == [False, False] and person_names(window) == ["Ana"]

    show_person(window, qtbot, ana)
    strip = window.face_groups.strip
    assert not strip.review_button.isEnabled() and not strip.reject_button.isEnabled()
    window.face_groups.reject_faces(ones[:1])
    window.face_groups.use_as_cover(ones[1])
    window.face_groups.review_suggestions()
    assert len(db.person_faces(window.conn, ana, MODEL)) == 2
    assert window.findChildren(ReviewSuggestionsDialog) == []
    assert not window.people.rename_action.isEnabled()

    window.faces._on_applying(False)
    assert strip.review_button.isEnabled() and page.actions_enabled


def person_names(window) -> list[str]:
    return [p.name for p in db.list_people(window.conn)]


def test_the_people_page_uses_face_covers(faced, qtbot):
    window = faced
    ana = db.find_or_create_person(window.conn, "Ana")
    bo = db.find_or_create_person(window.conn, "Bo")
    ones = group_faces(window, group_of(window, "person-1"))
    db.confirm_faces(window.conn, ana, ones)
    db.add_photos_to_person(window.conn, bo, [window.photos[0].photo_id])

    window.show_people_page()

    covers = {t.person.name: t.cover for t in window.people_page.tiles()}
    assert isinstance(covers["Ana"], db.FaceCrop)
    assert isinstance(covers["Bo"], db.GridPhoto)  # no faces: the newest photo, as before
