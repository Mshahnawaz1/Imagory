"""Editing people from the window (PRD §8.9): the People menu, the sidebar's person menu, the
grid's photo actions, and the resets."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from imagory import db  # noqa: E402
from imagory.ui import main_window as mw  # noqa: E402
from imagory.ui.sidebar import KIND_ROLE  # noqa: E402
from imagory.ui.sources_dialog import SourcesDialog  # noqa: E402
from tests.ui import test_people_ui as people_ui  # noqa: E402

# The window with six photos, and no stray dialogs, from the People view tests.
window = people_ui.window
no_dialogs = people_ui.no_dialogs
person_items, tag, wait_loaded = people_ui.person_items, people_ui.tag, people_ui.wait_loaded


@pytest.fixture
def answers(monkeypatch):
    """Answer every question with Yes, and the name dialogs from ``answers["name"]``."""
    state = {"name": ""}
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (state["name"], True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (state["name"], True))
    return state


def names(window):
    return sorted(p.name for p in db.list_people(window.conn))


def shown(window, qtbot, name):
    person = next(p for p in db.list_people(window.conn) if p.name == name)
    window.show_person(person.id)
    wait_loaded(qtbot, window)
    return person


def test_add_selection_to_a_new_person(window, qtbot, answers):
    window.grid.click(0, Qt.KeyboardModifier.NoModifier)
    window.grid.click(1, Qt.KeyboardModifier.ShiftModifier)
    answers["name"] = " Dana "
    window.people.add_action.trigger()
    assert [(p.name, p.photo_count) for p in db.list_people(window.conn)] == [("Dana", 2)]
    assert [i.text() for i in person_items(window)] == ["Dana   2"]


def test_remove_selection_from_the_shown_person(window, qtbot, answers):
    tag(window.conn, "0.jpg", "Anna")
    tag(window.conn, "1.jpg", "Anna")
    window.refresh_sidebar()
    shown(window, qtbot, "Anna")
    assert len(window.photos) == 2
    window.grid.click(0, Qt.KeyboardModifier.NoModifier)
    assert window.people.remove_action.isEnabled()
    window.people.remove_action.trigger()
    wait_loaded(qtbot, window)
    assert len(window.photos) == 1


def test_rename_onto_an_existing_name_merges_and_follows(window, qtbot, answers):
    tag(window.conn, "0.jpg", "Anna")
    tag(window.conn, "1.jpg", "Bo")
    window.refresh_sidebar()
    bo = shown(window, qtbot, "Bo")
    answers["name"] = "anna"
    window.people.rename_interactive(bo)
    assert names(window) == ["Anna"]
    anna = db.list_people(window.conn)[0]
    assert window.filter_bar.filter().person_id == anna.id
    assert len(window.photos) == 2


def test_person_menu_hide_and_delete(window, qtbot, answers):
    tag(window.conn, "0.jpg", "Anna")
    tag(window.conn, "1.jpg", "Bo")
    window.refresh_sidebar()
    bo = next(p for p in db.list_people(window.conn) if p.name == "Bo")
    menu = window.people.person_menu(bo.id)
    assert [a.text() for a in menu.actions()] == ["Rename “Bo”…", "Merge with…", "Hide", "Delete…"]
    menu.actions()[2].trigger()
    assert [i.text() for i in person_items(window)] == ["Anna   1"]
    lst = window.sidebar._list
    assert "hidden" in [lst.item(i).data(KIND_ROLE) for i in range(lst.count())]
    shown(window, qtbot, "Anna")
    window.people.delete_interactive(db.list_people(window.conn)[0])
    assert window.filter_bar.filter().person_id is None
    assert names(window) == ["Bo"]


def test_reset_from_the_sources_dialog(window, qtbot, answers):
    source = window.sources[0]
    db.set_source_type(window.conn, source.id, "takeout")
    window.sources_updated()
    tag(window.conn, "0.jpg", "Anna")
    anna = db.list_people(window.conn)[0]
    db.remove_photos_from_person(window.conn, anna.id, [window.photos[0].photo_id])
    dialog = SourcesDialog(window)
    qtbot.addWidget(dialog)
    dialog.table.selectRow(0)
    assert dialog.reset_people_button.isVisibleTo(dialog)
    dialog.reset_people_button.click()
    assert [(p.name, p.photo_count) for p in db.list_people(window.conn)] == [("Anna", 1)]


def test_people_edits_are_locked_while_busy(window, monkeypatch, answers):
    tag(window.conn, "0.jpg", "Anna")
    window.refresh_sidebar()
    window.grid.click(0, Qt.KeyboardModifier.NoModifier)
    assert window.people.add_action.isEnabled()
    monkeypatch.setattr(mw.MainWindow, "cleaning", property(lambda self: True))
    window.update_actions()
    assert not window.people.add_action.isEnabled()
    assert not window.people.reset_all_action.isEnabled()
    menu = window.people.person_menu(db.list_people(window.conn)[0].id)
    assert not any(a.isEnabled() for a in menu.actions())
