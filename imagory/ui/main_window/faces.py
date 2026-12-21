"""Face runs from the main window: Find faces, Pause, Retry failed, Low impact, Re-group, and
Delete all face data (docs/face-recognition.md, "User
experience"). Every run that isn't paused ends with a group step.

A scan never runs beside a face run: Scan pauses the run, scans once it has stopped, and then
resumes it. Cleanup can't start during a run, and a run can't start during a scan or cleanup.
People edits are locked while a group step writes its results (``applying``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMessageBox

from imagory import db
from imagory.faces import extension, grouping, pipeline
from imagory.ui.faces_section import FacesSection, counts_text
from imagory.ui.faces_thread import (
    ACTIVE_MODEL,
    FIRST_RUN_DONE,
    LOW_IMPACT,
    FacesThread,
    helper_threads,
)
from imagory.ui.people_page import GROUPS_TAB, PEOPLE_TAB

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from imagory.ui.main_window.window import MainWindow
    from imagory.ui.settings_page import SettingsPage


def progress_text(counts: db.FaceCounts) -> str:
    return f"{counts.done + counts.errors:,} of {counts.photos:,} photos"


def grouping_text(result: grouping.GroupingResult) -> str:
    parts = []
    if result.grouped:
        faces = "1 face" if result.grouped == 1 else f"{result.grouped:,} faces"
        groups = "1 group" if result.groups == 1 else f"{result.groups:,} groups"
        parts.append(f"{faces} in {groups}")
    if result.joined:
        parts.append(f"{result.joined:,} recognised as people you named")
    return f"Grouping faces done: {', '.join(parts)}." if parts else "Grouping faces done."


class FacesController(QObject):
    """Runs one face thread at a time and shows it in the sidebar's activity item."""

    changed = Signal()  # a run started, ended, was asked to pause, or wrote its group results
    progressed = Signal(object)  # db.FaceCounts

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.thread: FacesThread | None = None
        self.counts: db.FaceCounts | None = None  # the running run's latest counts
        self.grouping = False  # the running run has reached its group step
        self._applying = False
        self.source_id: int | None = None  # the source of the running or last run
        self.paused_source_id: int | None = None
        self._resume = False  # resume the run once the scan that paused it has ended
        self._failed_run = False
        self._then: Callable[[], None] | None = None  # the scan waiting for the run to stop
        self.section: FacesSection | None = None  # the Face recognition card's body

    def attach(self, settings_page: SettingsPage) -> None:
        """Fill the Settings page's Face recognition card."""
        self.section = FacesSection(self.window.library_root, self)
        settings_page.faces_body.addWidget(self.section)

    def show_section(self) -> None:
        """Go to Settings › Face recognition."""
        self.window.show_settings()
        self.window.settings_page.show_faces_card()

    def update_people_status(self, *_args: object) -> None:
        """Keep the People page's next action aligned with the current face run."""
        page = self.window.people_page
        ready = self.ready() is not None
        page.set_face_setup(ready)
        in_groups = page.tabs.currentIndex() == GROUPS_TAB
        if self.thread is not None:
            if self.grouping:
                page.set_face_status("Grouping faces…")
            elif self.thread.pause_requested:
                page.set_face_status("Pausing face recognition…")
            else:
                page.set_face_status("Finding faces…", "Pause", self.pause)
        elif ready and (blocked := self.blocked_reason()) is not None:
            page.set_face_status(blocked)
        elif ready and self.paused_source_id in self.window.sources_by_id:
            page.set_face_status("Face recognition is paused.", "Resume", self.resume)
        elif ready and self._failed_run:
            page.set_face_status(
                "The last face run stopped with a problem.",
                "Open face recognition settings",
                self.show_section,
            )
        elif page.group_count() and not in_groups:
            count = page.group_count()
            groups = "1 group" if count == 1 else f"{count:,} groups"
            page.set_face_status(f"{groups} ready to name.", "Review groups", page.review_groups)
        elif (
            ready
            and self.source_id in self.window.sources_by_id
            and self.counts
            and self.counts.errors
        ):
            errors = self.counts.errors
            files = "one photo" if errors == 1 else f"{errors:,} photos"
            page.set_face_status(
                f"Could not read {files} during face recognition.",
                "Retry failed photos",
                self.retry_last_source,
            )
        elif ready and not page.group_count():
            page.set_face_status(
                "Run face recognition for a source to find groups to review.",
                "Choose a source",
                self.show_section,
            )
        elif not ready and in_groups and not page.group_count() and not page.hint.isVisibleTo(page):
            page.set_face_status(
                "The face recognition extension is needed to find groups.",
                "Set up face recognition",
                self.show_section,
            )
        else:
            page.set_face_status("")

    def resume(self) -> None:
        self.start(self.paused_source_id)

    def retry_last_source(self) -> None:
        if self.source_id is not None:
            self.retry_failed(self.source_id)

    # --- state --------------------------------------------------------------------------

    @property
    def running(self) -> bool:
        return self.thread is not None

    @property
    def applying(self) -> bool:
        """A group step is writing its results; the window locks people edits meanwhile."""
        return self._applying

    @property
    def first_run_done(self) -> bool:
        return db.get_setting(self.window.conn, FIRST_RUN_DONE) is not None

    def ready(self) -> tuple[extension.Installed, str] | None:
        """The installed extension and the library's face model, if a run can use them: the
        model the face data comes from, else the extension's first."""
        inst = extension.installed(self.window.library_root)
        if inst is None or not extension.entry_exists(inst):
            return None
        active = db.get_setting(self.window.conn, ACTIVE_MODEL)
        if active is not None:
            return inst, active
        return (inst, inst.manifest.models[0].id) if inst.manifest.models else None

    @staticmethod
    def thresholds(inst: extension.Installed, model_id: str) -> Mapping[str, float]:
        """The model's grouping thresholds from its entry in the extension, if it has one."""
        entry = next((m for m in inst.manifest.models if m.id == model_id), None)
        return {} if entry is None else entry.thresholds

    def blocked_reason(self) -> str | None:
        """Why a run can't start now, or None."""
        if self.window.scanning:
            return "Finding faces can start once the scan has finished."
        if self.window.cleaning:
            return "Finding faces can start once the cleanup has finished."
        if self.window.trashing:
            return "Finding faces can start once the files have been moved to trash."
        return None

    @property
    def low_impact(self) -> bool:
        return db.get_setting(self.window.conn, LOW_IMPACT) == "1"

    def set_low_impact(self, on: bool) -> None:
        db.set_setting(self.window.conn, LOW_IMPACT, "1" if on else "0")

    # --- runs ---------------------------------------------------------------------------

    def start(self, source_id: int | None = None, *, regroup: bool = False) -> None:
        """Find faces in one source, or explicitly re-group faces across the library."""
        if self.running or self.window.closing or self.blocked_reason() is not None:
            return
        if not regroup and source_id is None:
            return
        ready = self.ready()
        if ready is None:
            return
        inst, model_id = ready
        conn = self.window.conn
        if db.get_setting(conn, ACTIVE_MODEL) is None:
            db.set_setting(conn, ACTIVE_MODEL, model_id)
        thread = FacesThread(
            self.window.library_root,
            extension.helper_command(inst),
            model_id,
            source_id,
            helper_threads(self.low_impact),
            self.thresholds(inst, model_id),
            regroup,
            self.window,
        )
        thread.progressed.connect(self._on_progress)
        thread.succeeded.connect(self._on_succeeded)
        thread.grouping.connect(self._on_grouping)
        thread.applying.connect(self._on_applying)
        thread.grouped.connect(self._on_grouped)
        thread.failed.connect(self._on_failed)
        thread.finished.connect(self._on_thread_finished)
        self.thread = thread
        self._failed_run = False
        self.grouping = regroup
        if not regroup:
            self.source_id = source_id
        self.counts = None
        self.window.activity.clear_result("faces")
        self.window.activity.start(
            "faces",
            "Grouping faces" if regroup else "Finding faces",
            "Grouping faces…" if regroup else "Finding faces: starting…",
            cancel=None if regroup else self.pause,
            cancel_tip="Pause finding faces",
            summary=self.show_section,
        )
        self.window.update_actions()
        self.changed.emit()
        thread.start()

    def retry_failed(self, source_id: int) -> None:
        """Forget the source's photos that couldn't be read, and start a run that tries them
        again."""
        ready = self.ready()
        if self.running or ready is None or self.blocked_reason() is not None:
            return
        with db.transaction(self.window.conn):
            db.clear_face_errors(self.window.conn, ready[1], source_id)
        self.start(source_id)

    def pause(self) -> bool:
        """Request a pause and report whether the worker accepted it."""
        if self.thread is None or not self.thread.pause():
            return False
        self.window.activity.set_cancel_enabled("faces", False)
        self._show("Finding faces: pausing…")
        self.changed.emit()
        return True

    def pause_for_scan(self, then: Callable[[], None]) -> None:
        """Pause the run, call ``then`` (the scan) once it has stopped, and resume the run
        after that scan, unless the user had paused it already."""
        assert self.thread is not None
        self._then = then
        self._resume = self.pause()
        if self._resume:
            self._show("Finding faces: pausing for the scan…")

    def after_scan(self) -> None:
        """After every scan: resume the run it paused."""
        if self.window.closing or self.running:
            return
        if self.window.busy:  # another scan or a cleanup followed; try again after it
            return
        resume, self._resume = self._resume, False
        if resume and self.source_id is not None:
            self.start(self.source_id)

    def face_only_people(self) -> list[str]:
        """The names Delete all face data would delete with the faces."""
        return [name for _, name in db.face_only_people(self.window.conn)]

    def after_delete(self) -> None:
        """Delete all face data has run: show the people that are left."""
        self.paused_source_id = None
        self._failed_run = False
        self.counts = None
        self.window.activity.clear_result("faces")
        self.window.refresh_sidebar()
        self.window.reload_grid()

    def stop(self) -> None:
        """Kill the helper and wait for the thread (the window is closing)."""
        self._then = None
        if self.thread is not None:
            self.thread.kill()
            self.thread.wait()
        if self.section is not None:
            self.section.wait_for_job()

    # --- thread signals -----------------------------------------------------------------

    def _show(self, text: str) -> None:
        self.window.activity.update("faces", detail=text)

    def _on_progress(self, counts: db.FaceCounts) -> None:
        self.counts = counts
        self.window.activity.update("faces", counts.done + counts.errors, counts.photos)
        if self.thread is not None and not self.thread.pause_requested:
            self._show(f"Finding faces: {progress_text(counts)}")
        self.progressed.emit(counts)

    def _on_succeeded(self, result: pipeline.RunResult) -> None:
        if result.stopped:
            self.paused_source_id = self.source_id
        else:
            if self.paused_source_id == self.source_id:
                self.paused_source_id = None
            db.set_setting(self.window.conn, FIRST_RUN_DONE, "1")
        if self.window.closing or self._then is not None:
            return  # the scan that paused it reports instead
        counts = self.counts
        if result.stopped:
            text = "Finding faces paused"
            if counts is not None:
                text += f" at {progress_text(counts)}"
            text += ". Select Resume in Settings › Face recognition to carry on."
        else:
            text = "Finding faces done."
            if counts is not None:
                text += f" {counts_text(counts)}"
        self.window.show_message(text)

    def _on_grouping(self) -> None:
        self.grouping = True
        self.window.activity.update("faces", 0, 0, name="Grouping faces")
        self._show("Grouping faces…")
        self.window.activity.set_cancel_enabled("faces", False)
        self.changed.emit()

    def _on_applying(self, applying: bool) -> None:
        self._applying = applying
        self.window.update_actions()  # people edits follow the lock
        if not applying and not self.window.closing:
            self.changed.emit()  # the results are written: show them now, not when the run ends

    def _on_grouped(self, result: grouping.GroupingResult) -> None:
        if not self.window.closing and self._then is None:
            tab = GROUPS_TAB if result.groups else PEOPLE_TAB
            self.window.activity.show_result(
                "View face results",
                grouping_text(result),
                lambda: self._show_results(tab),
                job="faces",
            )

    def _show_results(self, tab: int) -> None:
        self.window.show_people_page()
        page = self.window.people_page
        if tab == GROUPS_TAB:
            page.review_groups()
        else:
            page.show_tab(tab)

    def _on_failed(self, message: str) -> None:
        self._resume = False
        self._failed_run = True
        if self.window.closing:
            return
        title = "Grouping faces" if self.grouping else "Finding faces"
        self.window.show_message(
            f"{title} stopped with a problem. Details are in the log (Settings > Open log folder)."
        )
        QMessageBox.warning(
            self.window,
            f"{title} stopped",
            f"{message}\n\nDetails are in the log (Settings > Open log folder).",
        )

    def _on_thread_finished(self) -> None:
        if self.thread is not None:
            self.thread.deleteLater()
        self.thread = None
        self.grouping = False
        then, self._then = self._then, None
        self.window.activity.end("faces")
        self.window.update_actions()
        self.changed.emit()
        if then is not None and not self.window.closing:
            then()
