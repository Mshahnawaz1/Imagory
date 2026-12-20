"""The face pages in the main window: the Unnamed groups tab, the Faces section above a person's
photos, Review suggestions, Choose cover face (docs/face-recognition.md, "People section"),
and the face boxes in the viewer ("Viewer").

Like people edits, every edit here is locked while a scan or a cleanup runs and while a group
step writes its results (``window.people_locked``). The widgets get their data from this
controller; they never read the database.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QInputDialog, QMenu, QMessageBox

from imagory import db
from imagory.faces import extension
from imagory.faces.suggest import suggest_person
from imagory.ui.face_crops import FaceCrops
from imagory.ui.face_groups_page import FaceGroupsPage, GroupTile
from imagory.ui.faces_thread import ACTIVE_MODEL, SimilarThread
from imagory.ui.people_page import GROUPS_TAB
from imagory.ui.person_faces import FacesStrip, ReviewSuggestionsDialog

if TYPE_CHECKING:
    from imagory.ui.main_window.window import MainWindow

_YES, _CANCEL = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Cancel


def _count(n: int, noun: str) -> str:
    return f"1 {noun}" if n == 1 else f"{n:,} {noun}s"


class FaceGroupsController:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.crops = FaceCrops(
            window.library_root, device_pixel_ratio=window.devicePixelRatioF(), parent=window
        )
        self.page = FaceGroupsPage(self.crops, window)
        self.page.nameEntered.connect(self.name_groups)
        self.page.suggestionAnswered.connect(self.answer_suggestion)
        self.page.hideRequested.connect(self.hide_groups)
        self.page.unhideRequested.connect(lambda group_id: self.hide_groups([group_id], False))
        self.strip = FacesStrip(self.crops, window)
        self.strip.rejectRequested.connect(self.reject_faces)
        self.strip.coverRequested.connect(self.use_as_cover)
        self.strip.reviewRequested.connect(self.review_suggestions)
        self.similar: SimilarThread | None = None  # the ranking behind the open review dialog
        self.counting: SimilarThread | None = None  # the ranking behind the section's count
        self._suggestions: dict[int, int | None] = {}  # person id -> suggestions, until an edit
        self._edits = 0  # a count that started before the last edit is dropped
        self._group_tiles_current = False
        window.faces.changed.connect(self.window.refresh_sidebar)

    # --- state --------------------------------------------------------------------------

    def model_id(self) -> str | None:
        """The model the library's face data comes from, else the installed extension's."""
        active = db.get_setting(self.window.conn, ACTIVE_MODEL)
        if active is not None:
            return active
        ready = self.window.faces.ready()
        return ready[1] if ready else None

    def covers(self) -> dict[int, db.FaceCrop]:
        """The face cover of every person who has faces."""
        model_id = self.model_id()
        return {} if model_id is None else db.cover_faces(self.window.conn, model_id)

    def tiles(self, groups: list[db.FaceGroup], model_id: str) -> list[GroupTile]:
        """Each group with the person its photos' Takeout names suggest, if any."""
        conn = self.window.conn
        photos = db.group_suggestion_photos(conn, model_id)
        rejected = db.group_rejected_people(conn, model_id)
        people = db.list_people(conn)
        names = {p.id: p.name for p in people}
        hidden = {p.id for p in people if p.hidden}
        tiles: list[GroupTile] = []
        for group in groups:
            excluded = rejected.get(group.id, set()) | hidden
            suggestion = suggest_person(photos.get(group.id, []), excluded)
            chip = None
            if suggestion is not None and suggestion.person_id in names:
                chip = (suggestion.person_id, names[suggestion.person_id])
            tiles.append((group, chip))
        return tiles

    # --- showing ------------------------------------------------------------------------

    def refresh(self) -> None:
        """After a face run, a group step or any edit: the groups tab (when the People page is
        shown), the Faces section and the viewer's boxes."""
        self._suggestions.clear()
        self._edits += 1
        if self.window.pages.currentWidget() is self.window.people_page:
            self.show_page()
        self.refresh_strip()
        self.refresh_viewer_faces()

    def on_tab_changed(self, tab: int) -> None:
        if tab == GROUPS_TAB and not self._group_tiles_current:
            self.show_page()

    def show_page(self) -> None:
        """Keep the group count current and build the review controls when shown."""
        model_id = self.model_id()
        groups = [] if model_id is None else db.list_face_groups(self.window.conn, model_id)
        people = self.window.people_page
        if people.tabs.currentIndex() != GROUPS_TAB:
            self._group_tiles_current = False
            people.set_group_count(sum(not group.hidden for group in groups))
            self.window.faces.update_people_status()
            return
        tiles = self.tiles(groups, model_id) if model_id else []
        names = sorted((p.name for p in db.list_people(self.window.conn)), key=str.casefold)
        self.page.set_people_names(names)
        self.page.set_groups(tiles)
        self._group_tiles_current = True

    def refresh_strip(self) -> None:
        """The faces of the person the grid shows; hidden when there are none."""
        window = self.window
        in_grid = bool(window.sources) and window.pages.currentWidget() is window.grid_page
        person = window.people.shown_person() if in_grid else None
        model_id = self.model_id()
        faces = []
        if person is not None and model_id is not None:
            faces = db.person_faces(window.conn, person.id, model_id)
        self.strip.set_person(person.name if person else "", faces)
        if any(face.assignment == "confirmed" for face in faces):
            self._show_suggestion_count(person.id)
        else:
            self.strip.set_suggestions(None)
        window.grid.fit_top_widget()

    def _show_suggestion_count(self, person_id: int) -> None:
        """Put the person's number of suggestions in the section's header. Suggestions are not
        stored, so the helper ranks them in the background, once until the next edit."""
        self.strip.set_suggestions(self._suggestions.get(person_id))
        window = self.window
        if person_id in self._suggestions or self.counting is not None:
            return
        if window.closing or window.busy or window.faces.running:
            return
        ready = window.faces.ready()
        thread = None if ready is None else self._ranking(*ready, person_id)
        if thread is None:
            return
        edits = self._edits
        thread.ranked.connect(lambda matches: self._counted(edits, person_id, len(matches)))
        thread.failed.connect(lambda _message: self._counted(edits, person_id, None))
        thread.finished.connect(self._counting_finished)
        self.counting = thread
        thread.start()

    def _counted(self, edits: int, person_id: int, count: int | None) -> None:
        if edits == self._edits:
            self._suggestions[person_id] = count

    def _counting_finished(self) -> None:
        if self.counting is not None:
            self.counting.deleteLater()
        self.counting = None
        if not self.window.closing:
            self.refresh_strip()  # shows the count, or starts on the person now shown

    def _ranking(
        self, inst: extension.Installed, model_id: str, person_id: int
    ) -> SimilarThread | None:
        """A thread that ranks the person's suggestions; None without a threshold."""
        threshold = self.window.faces.thresholds(inst, model_id).get("suggest")
        if threshold is None:
            return None
        command = extension.helper_command(inst)
        return SimilarThread(
            self.window.library_root, command, model_id, person_id, threshold, self.window
        )

    def update_actions(self) -> None:
        idle = not self.window.people_locked
        self.page.set_actions_enabled(idle)
        self.strip.set_actions_enabled(idle)

    # --- the groups tab -----------------------------------------------------------------

    def name_groups(self, group_ids: list[int], name: str) -> None:
        """Give the groups one name: a new person, or an existing one after a confirmation."""
        conn = self.window.conn
        name = name.strip()
        if self.window.people_locked or not name or not group_ids:
            return
        existing = db.person_meant_by(conn, name)
        if existing is None:
            person_id = db.find_or_create_person(conn, name)
        else:
            name = existing.name
            these = "this group" if len(group_ids) == 1 else f"these {len(group_ids)} groups"
            answer = QMessageBox.question(
                self.window,
                "Join groups",
                f"Join {these} to “{existing.name}”?",
                _YES | _CANCEL,
                _CANCEL,
            )
            if answer != _YES or self.window.people_locked:  # locked while it was asking
                return
            person_id = existing.id
        for group_id in group_ids:
            db.name_group(conn, group_id, person_id)
        self.window.people.changed(f"Named {_count(len(group_ids), 'group')} “{name}”.")

    def answer_suggestion(self, group_id: int, person_id: int, yes: bool) -> None:
        """Yes joins the group to the suggested person; No remembers it isn't them."""
        conn = self.window.conn
        if self.window.people_locked:
            return
        named = next((p for p in db.list_people(conn) if p.id == person_id), None)
        if named is None:  # deleted since the page drew
            self.window.people.changed()
            return
        if yes:
            db.name_group(conn, group_id, person_id)
            self.window.people.changed(f"Named 1 group “{named.name}”.")
        else:
            db.reject_group(conn, group_id, person_id)
            self.window.people.changed()

    def hide_groups(self, group_ids: list[int], hidden: bool = True) -> None:
        """Not a person (hide) and Unhide."""
        if self.window.people_locked:
            return
        for group_id in group_ids:
            db.set_group_hidden(self.window.conn, group_id, hidden)
        self.window.people.changed()

    # --- the person's faces -------------------------------------------------------------

    def reject_faces(self, face_ids: list[int]) -> None:
        """Not <name>: the faces leave the person."""
        person = self.window.people.shown_person()
        if self.window.people_locked or person is None or not face_ids:
            return
        db.reject_faces(self.window.conn, person.id, face_ids)
        self.window.people.changed(f"Took {_count(len(face_ids), 'face')} off “{person.name}”.")

    def use_as_cover(self, face_id: int) -> None:
        person = self.window.people.shown_person()
        if self.window.people_locked or person is None:
            return
        db.set_cover_face(self.window.conn, person.id, face_id)
        self.window.people.changed()

    def choose_cover(self, person: db.Person) -> None:
        """Choose cover face…: the face selected in the Faces section becomes the cover; with
        none selected, open the section and say how to pick one. The section holds the shown
        person's faces, so the person has to be the one shown."""
        selected = self.strip.selected_ids()
        if self.window.people.shown_person() != person or len(selected) != 1:
            self.strip.set_expanded(True)
            self.window.grid.verticalScrollBar().setValue(0)
            self.window.show_message(
                f"Open “{person.name}” and click one face in the Faces section first."
            )
            return
        self.use_as_cover(selected[0])

    # --- the viewer -------------------------------------------------------------------

    def show_viewer_faces(self, photo_id: int) -> None:
        """Give the viewer the photo's faces (none without a model)."""
        model_id = self.model_id()
        faces = [] if model_id is None else db.photo_faces(self.window.conn, photo_id, model_id)
        self.window.viewer.set_faces(faces)

    def refresh_viewer_faces(self) -> None:
        photo_id = self.window.viewer.current_photo_id()
        if self.window.viewer.isVisible() and photo_id is not None:
            self.show_viewer_faces(photo_id)

    def face_menu(self, face_id: int) -> QMenu:
        """The menu of a face box clicked in the viewer (empty if the face is gone)."""
        menu = QMenu(self.window.viewer)
        photo_id, model_id = self.window.viewer.current_photo_id(), self.model_id()
        if photo_id is None or model_id is None:
            return menu
        faces = db.photo_faces(self.window.conn, photo_id, model_id)
        face = next((f for f in faces if f.face_id == face_id), None)
        if face is None:
            return menu
        actions = [("Name this face…", self.name_face)]
        if face.person_id is not None:
            not_them = f"Not {face.name}".replace("&", "&&")
            actions.append((not_them, self.reject_face))
        actions.append(("Hide this face", self.hide_face))
        idle = not self.window.people_locked
        for text, slot in actions:
            action = menu.addAction(text)
            action.setEnabled(idle)
            action.triggered.connect(lambda _checked=False, s=slot: s(face))
        return menu

    def show_face_menu(self, face_id: int, pos: QPoint) -> None:
        menu = self.face_menu(face_id)
        if not menu.isEmpty():
            menu.exec(pos)
        menu.deleteLater()

    def name_face(self, face: db.PhotoFace) -> None:
        """Name this face…: a new person, or an existing one after a confirmation."""
        window = self.window
        if window.people_locked:
            return
        names = sorted((p.name for p in db.list_people(window.conn)), key=str.casefold)
        name, ok = QInputDialog.getItem(window.viewer, "Name this face", "Name:", names, -1, True)
        name = name.strip()
        if window.people_locked or not ok or not name:
            return
        existing = db.person_meant_by(window.conn, name)
        if existing is None:
            person_id = db.find_or_create_person(window.conn, name)
        elif existing.id == face.person_id or self._confirm_join(existing.name):
            person_id = existing.id
        else:
            return
        db.confirm_faces(window.conn, person_id, [face.face_id])
        window.people.changed(f"Named 1 face “{existing.name if existing else name}”.")

    def _confirm_join(self, name: str) -> bool:
        answer = QMessageBox.question(
            self.window.viewer, "Join face", f"Join this face to “{name}”?", _YES | _CANCEL, _CANCEL
        )
        return answer == _YES

    def reject_face(self, face: db.PhotoFace) -> None:
        """Not <name>: the face leaves its person."""
        if self.window.people_locked or face.person_id is None:
            return
        db.reject_faces(self.window.conn, face.person_id, [face.face_id])
        self.window.people.changed(f"Took 1 face off “{face.name}”.")

    def hide_face(self, face: db.PhotoFace) -> None:
        if self.window.people_locked:
            return
        db.hide_faces(self.window.conn, [face.face_id])
        self.window.people.changed("Hid 1 face.")

    # --- Review suggestions -------------------------------------------------------------

    def review_suggestions(self) -> None:
        window = self.window
        person = window.people.shown_person()
        if window.people_locked or person is None or person.hidden or self.similar is not None:
            return
        ready = window.faces.ready()
        if ready is None:
            self._message(
                "Review suggestions needs the face recognition extension. "
                "Install it in Settings › Face recognition."
            )
            return
        if window.faces.running:
            self._message("Review suggestions can start once the face run has finished.")
            return
        dialog = ReviewSuggestionsDialog(person.name, self.crops, window)
        dialog.set_busy(f"Looking for faces like {person.name}…")
        edits = self._edits

        def answered(yes: list[db.FaceSuggestion], no: list[db.FaceSuggestion]) -> None:
            nonlocal edits
            if not (yes or no):
                return
            if edits != self._edits or window.people_locked or window.faces.running:
                window.show_message("Face results changed. Reopen Review suggestions to try again.")
                return
            saved = db.save_face_review(window.conn, person.id, ready[1], yes, no)
            message = None
            if saved < len(yes) + len(no):
                message = "Some suggestions changed. Reopen Review suggestions to see them."
            window.people.changed(message)
            edits = self._edits

        dialog.answered.connect(answered)
        thread = self._ranking(*ready, person.id)
        dialog.finished.connect(lambda _result: self._review_closed(dialog))
        if thread is None:
            dialog.set_busy("The extension has no suggestion threshold. Install it again.")
        else:
            thread.ranked.connect(lambda matches: self._ranked(dialog, matches))
            thread.failed.connect(lambda message: dialog.set_busy(message))
            thread.finished.connect(self._similar_finished)
            self.similar = thread
            thread.start()
        dialog.open()

    def _ranked(self, dialog: ReviewSuggestionsDialog, matches: list[db.FaceSuggestion]) -> None:
        dialog.set_busy(None)
        dialog.set_candidates(matches)

    def _review_closed(self, dialog: ReviewSuggestionsDialog) -> None:
        """Closing the dialog stops a ranking that is still running; its message is dropped."""
        if self.similar is not None:
            self.similar.ranked.disconnect()
            self.similar.failed.disconnect()
            self.similar.kill()
        dialog.deleteLater()

    def _similar_finished(self) -> None:
        if self.similar is not None:
            self.similar.deleteLater()
        self.similar = None

    def _message(self, text: str) -> None:
        QMessageBox.information(self.window, "Review suggestions", text)

    def stop(self) -> None:
        """Kill the rankings and wait for their threads (the window is closing)."""
        for thread in (self.similar, self.counting):
            if thread is not None:
                thread.kill()
                thread.wait()
