"""Editing people (PRD §8.9): the People menu, the sidebar's person menu, and the per-source
reset. Like albums, every edit is locked while a scan or a cleanup runs, and also while a group
step writes its results (``window.people_locked``)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog, QMenu, QMessageBox

from imagory import db

if TYPE_CHECKING:
    from imagory.ui.main_window.window import MainWindow

_YES, _CANCEL = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Cancel


def _plural(n: int) -> str:
    return f"{n:,} photo" if n == 1 else f"{n:,} photos"


class PeopleController:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.add_action = QAction("Add to person…", window)
        self.add_action.setStatusTip("Tag the selected photos with a person")
        self.add_action.triggered.connect(self.add_selection_interactive)
        self.remove_action = QAction("Remove from person", window)
        self.remove_action.setStatusTip("Untag the selected photos from the person shown")
        self.remove_action.triggered.connect(self.remove_selection)
        self.reset_all_action = QAction("Reset all people to Takeout…", window)
        self.reset_all_action.setStatusTip("Undo every edit of the people named in Takeout")
        self.reset_all_action.triggered.connect(self.reset_all_interactive)
        self.show_all_action = QAction("Show all people", window)
        self.show_all_action.setStatusTip("A page with every person")
        self.show_all_action.triggered.connect(window.show_people_page)

    # --- state --------------------------------------------------------------------------

    def person(self, person_id: int | None) -> db.Person | None:
        if person_id is None:
            return None
        return next((p for p in db.list_people(self.window.conn) if p.id == person_id), None)

    def shown_person(self) -> db.Person | None:
        """The person the grid is filtered to, if any."""
        return self.person(self.window.filter_bar.filter().person_id)

    def cover(
        self, person_id: int, faces: Mapping[int, db.FaceCrop] | None = None
    ) -> db.FaceCrop | db.GridPhoto | None:
        """The person's cover face, else their newest visible photo. ``faces`` is
        ``face_groups.covers()``, passed in when many covers are wanted."""
        faces = self.window.face_groups.covers() if faces is None else faces
        if person_id in faces:
            return faces[person_id]
        rows = db.filtered_grid_photos(self.window.conn, db.PhotoFilter(person_id=person_id), 1)
        return rows[0] if rows else None

    def with_covers(self) -> list[tuple[db.Person, db.FaceCrop | db.GridPhoto | None]]:
        faces = self.window.face_groups.covers()
        return [(p, self.cover(p.id, faces)) for p in db.list_people(self.window.conn)]

    def update_actions(self) -> None:
        idle = not self.window.people_locked
        selected = idle and self.window.grid.selected_count() > 0
        self.add_action.setEnabled(selected)
        self.remove_action.setEnabled(selected and self.shown_person() is not None)
        self.reset_all_action.setEnabled(idle)
        self.show_all_action.setEnabled(not self.window.scanning)
        self.window.person_bar.set_actions_enabled(idle)

    # --- menus --------------------------------------------------------------------------

    def fill_menu(self, menu: QMenu) -> None:
        """The People menu: photo actions, then the shown person's actions."""
        menu.clear()
        menu.addAction(self.show_all_action)
        menu.addSeparator()
        menu.addAction(self.add_action)
        menu.addAction(self.remove_action)
        person = self.shown_person()
        if person is not None:
            menu.addSeparator()
            self._add_person_actions(menu, person)
        menu.addSeparator()
        menu.addAction(self.reset_all_action)

    def person_menu(self, person_id: int) -> QMenu:
        """The edit menu of a person in the sidebar or on the People page."""
        menu = QMenu(self.window)
        person = self.person(person_id)
        if person is not None:
            self._add_person_actions(menu, person)
        return menu

    def person_actions(self, person: db.Person) -> list[tuple[str, Callable[[], None]]]:
        """The edits of one person, for the menus and the person bar."""
        edits = [
            ("Rename…", self.rename_interactive),
            ("Merge with…", self.merge_interactive),
            ("Unhide" if person.hidden else "Hide", self.toggle_hidden),
            ("Delete…", self.delete_interactive),
        ]
        if person.id in self.window.face_groups.covers():  # the person has faces to pick from
            edits.insert(2, ("Choose cover face…", self.window.face_groups.choose_cover))
        return [(text, lambda _checked=False, s=slot: s(person)) for text, slot in edits]

    def _add_person_actions(self, menu: QMenu, person: db.Person) -> None:
        idle = not self.window.people_locked
        for text, slot in self.person_actions(person):
            action = menu.addAction(text)
            action.setEnabled(idle)
            action.triggered.connect(slot)

    # --- photo actions ------------------------------------------------------------------

    def add_selection_interactive(self) -> None:
        window = self.window
        ids = window.selected_photo_ids()
        if window.people_locked or not ids:
            return
        names = sorted((p.name for p in db.list_people(window.conn)), key=str.casefold)
        name, ok = QInputDialog.getItem(
            window, "Add to person", f"Add {_plural(len(ids))} to:", names, -1, True
        )
        if not ok or not name.strip():
            return
        person_id = db.find_or_create_person(window.conn, name)
        added = db.add_photos_to_person(window.conn, person_id, ids)
        self.changed(f"Added {_plural(added)} to “{name.strip()}”.")

    def remove_selection(self) -> None:
        window = self.window
        ids, person = window.selected_photo_ids(), self.shown_person()
        if window.people_locked or not ids or person is None:
            return
        removed = db.remove_photos_from_person(window.conn, person.id, ids)
        self.changed(f"Removed {_plural(removed)} from “{person.name}”.")

    # --- person actions -----------------------------------------------------------------

    def rename_interactive(self, person: db.Person) -> None:
        window = self.window
        if window.people_locked:
            return
        name, ok = QInputDialog.getText(window, "Rename person", "Name:", text=person.name)
        if not ok or not name.strip() or name.strip() == person.name:
            return
        try:
            db.rename_person(window.conn, person.id, name)
        except db.PersonExistsError as exc:
            target = self.person(exc.person_id)
            if target is not None:
                self._confirm_merge(person, target)
            return
        self.changed()

    def merge_interactive(self, person: db.Person) -> None:
        window = self.window
        if window.people_locked:
            return
        others = sorted(
            (p for p in db.list_people(window.conn) if p.id != person.id),
            key=lambda p: p.name.casefold(),
        )
        if not others:
            return
        name, ok = QInputDialog.getItem(
            window,
            "Merge people",
            f"Merge “{person.name}” into:",
            [p.name for p in others],
            0,
            False,
        )
        target = next((p for p in others if p.name == name), None)
        if ok and target is not None:
            self._confirm_merge(person, target)

    def _confirm_merge(self, person: db.Person, target: db.Person) -> None:
        answer = QMessageBox.question(
            self.window,
            "Merge people",
            f"Merge “{person.name}” into “{target.name}”?\n\n"
            f"All photos of “{person.name}” move to “{target.name}”, and Takeout's "
            f"“{person.name}” will be added there too. Your photos are not affected.",
            _YES | _CANCEL,
            _CANCEL,
        )
        if answer != _YES:
            return
        db.merge_people(self.window.conn, person.id, target.id)
        if self.window.filter_bar.filter().person_id == person.id:
            self.window.show_person(target.id)
        self.changed()

    def toggle_hidden(self, person: db.Person) -> None:
        if self.window.people_locked:
            return
        db.set_person_hidden(self.window.conn, person.id, not person.hidden)
        self.changed()

    def delete_interactive(self, person: db.Person) -> None:
        window = self.window
        if window.people_locked:
            return
        answer = QMessageBox.question(
            window,
            "Delete person",
            f"Delete “{person.name}”?\n\n"
            f"“{person.name}” is removed from {_plural(person.photo_count)} and won't come "
            "back from Takeout on later scans. Your photos are not affected.",
            _YES | _CANCEL,
            _CANCEL,
        )
        if answer != _YES:
            return
        db.delete_person(window.conn, person.id)
        self.changed()

    # --- resets -------------------------------------------------------------------------

    def reset_source_interactive(self, source: db.Source) -> None:
        window = self.window
        if window.people_locked:
            return
        answer = QMessageBox.question(
            window,
            "Reset people",
            f"Put back the Takeout people of the photos in “{source.label}”?\n\n"
            "Photos you removed from a person get that person again. Renamed, merged, "
            "hidden and deleted people stay as they are; use People > Reset all people to "
            "Takeout for those.",
            _YES | _CANCEL,
            _CANCEL,
        )
        if answer == _YES:
            db.reset_source_people(window.conn, source.id)
            self.changed()

    def reset_all_interactive(self) -> None:
        window = self.window
        if window.people_locked:
            return
        answer = QMessageBox.question(
            window,
            "Reset all people to Takeout",
            "Undo every edit of the people named in Takeout?\n\n"
            "Renamed people get their Takeout names back, merged people are separated, "
            "and hidden, deleted and removed ones return. People and photos you added by "
            "hand stay. This can't be undone.",
            _YES | _CANCEL,
            _CANCEL,
        )
        if answer == _YES:
            db.reset_all_people(window.conn)
            self.changed()

    def changed(self, message: str | None = None) -> None:
        window = self.window
        window.refresh_sidebar()  # also drops a gone person's filter, redraws People page
        window.reload_grid()
        window.refresh_viewer()
        if message:
            window.statusBar().showMessage(message, 5000)
