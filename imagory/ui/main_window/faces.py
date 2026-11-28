"""Face runs from the main window: Find faces, Pause, Retry failed, Low impact, Re-group, the
automatic run after a scan, and Delete all face data (docs/face-recognition.md, "User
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
from imagory.ui.faces_dialog import counts_text
from imagory.ui.faces_thread import (
    ACTIVE_MODEL,
    FIRST_RUN_DONE,
    LOW_IMPACT,
    FacesThread,
    helper_threads,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from imagory.ui.main_window.window import MainWindow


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
    """Runs one face thread at a time and shows it in the status bar."""

    changed = Signal()  # a run started, ended, was asked to pause, or wrote its group results
    progressed = Signal(object)  # db.FaceCounts

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window = window
        self.thread: FacesThread | None = None
        self.counts: db.FaceCounts | None = None  # the running run's latest counts
        self.grouping = False  # the running run has reached its group step
        self._applying = False
        self._auto = False  # the run started by itself after a scan
        self._regroup = False  # the run ends with a full re-group
        self._resume = False  # resume the run once the scan that paused it has ended
        self._then: Callable[[], None] | None = None  # the scan waiting for the run to stop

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
        return None

    @property
    def low_impact(self) -> bool:
        return db.get_setting(self.window.conn, LOW_IMPACT) == "1"

    def set_low_impact(self, on: bool) -> None:
        db.set_setting(self.window.conn, LOW_IMPACT, "1" if on else "0")

    # --- runs ---------------------------------------------------------------------------

    def start(self, *, auto: bool = False, regroup: bool = False) -> None:
        """Start a run for the photos the model hasn't looked at yet, then group the faces;
        ``regroup`` makes that a full re-group (Re-group)."""
        if self.running or self.window.closing or self.blocked_reason() is not None:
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
        self._auto = auto
        self._regroup = regroup
        self.counts = None
        self._show(f"{self._title()}: starting…")
        self.window.faces_label.setVisible(True)
        self.window.faces_pause_button.setEnabled(True)
        self.window.faces_pause_button.setVisible(True)
        self.window.update_actions()
        self.changed.emit()
        thread.start()

    def retry_failed(self) -> None:
        """Forget the photos that couldn't be read, and start a run that tries them again."""
        ready = self.ready()
        if self.running or ready is None or self.blocked_reason() is not None:
            return
        with db.transaction(self.window.conn):
            db.clear_face_errors(self.window.conn, ready[1])
        self.start()

    def pause(self) -> None:
        """Stop after the current photos. A group step that has started isn't stopped."""
        if self.grouping:
            return
        if self.thread is not None and not self.thread.pause_requested:
            self.thread.pause()
            self.window.faces_pause_button.setEnabled(False)
            self._show(f"{self._title()}: pausing after the current photos…")
            self.changed.emit()

    def pause_for_scan(self, then: Callable[[], None]) -> None:
        """Pause the run, call ``then`` (the scan) once it has stopped, and resume the run
        after that scan, unless the user had paused it already."""
        assert self.thread is not None
        self._then = then
        if self.grouping:  # detection is done; the scan starts once the step ends
            return
        self._resume = not self.thread.pause_requested
        self.pause()
        self._show("Finding faces: pausing for the scan…")

    def after_scan(self, completed: bool) -> None:
        """After every scan: resume the run it paused, or, once a first run has finished,
        look at the new photos of a completed scan."""
        if self.window.closing or self.running:
            return
        if self.window.busy:  # another scan or a cleanup followed; try again after it
            return
        resume, self._resume = self._resume, False
        if resume:
            self.start(auto=self._auto, regroup=self._regroup)
        elif completed and self.first_run_done and self._has_work():
            self.start(auto=True)

    def _has_work(self) -> bool:
        ready = self.ready()
        return ready is not None and bool(db.face_work(self.window.conn, ready[1], 1))

    def face_only_people(self) -> list[str]:
        """The names Delete all face data would delete with the faces."""
        return [name for _, name in db.face_only_people(self.window.conn)]

    def after_delete(self) -> None:
        """Delete all face data has run: show the people that are left."""
        self.window.refresh_sidebar()
        self.window.reload_grid()

    def stop(self) -> None:
        """Kill the helper and wait for the thread (the window is closing)."""
        self._then = None
        if self.thread is not None:
            self.thread.kill()
            self.thread.wait()

    # --- thread signals -----------------------------------------------------------------

    def _title(self) -> str:
        return "Finding faces in new photos" if self._auto else "Finding faces"

    def _show(self, text: str) -> None:
        self.window.faces_label.setText(text)

    def _on_progress(self, counts: db.FaceCounts) -> None:
        self.counts = counts
        if self.thread is not None and not self.thread.pause_requested:
            self._show(f"{self._title()}: {progress_text(counts)}")
        self.progressed.emit(counts)

    def _on_succeeded(self, result: pipeline.RunResult) -> None:
        if not result.stopped:
            db.set_setting(self.window.conn, FIRST_RUN_DONE, "1")
        if self.window.closing or self._then is not None:
            return  # the scan that paused it reports instead
        counts = self.counts
        if result.stopped:
            text = "Finding faces paused"
            if counts is not None:
                text += f" at {progress_text(counts)}"
            text += ". Find faces (Help > Face recognition) carries on."
        else:
            text = "Finding faces done."
            if counts is not None:
                text += f" {counts_text(counts)}"
        self.window.status_label.setText(text)

    def _on_grouping(self) -> None:
        self.grouping = True
        self._show("Grouping faces…")
        self.window.faces_pause_button.setEnabled(False)
        self.changed.emit()

    def _on_applying(self, applying: bool) -> None:
        self._applying = applying
        self.window.update_actions()  # people edits follow the lock
        if not applying and not self.window.closing:
            self.changed.emit()  # the results are written: show them now, not when the run ends

    def _on_grouped(self, result: grouping.GroupingResult) -> None:
        if not self.window.closing and self._then is None:
            self.window.status_label.setText(grouping_text(result))

    def _on_failed(self, message: str) -> None:
        self._resume = False
        if self.window.closing:
            return
        title = "Grouping faces" if self.grouping else "Finding faces"
        self.window.status_label.setText(
            f"{title} stopped with a problem. Details are in the log (Help > Open log folder)."
        )
        if self._auto:  # a run the user didn't start reports only in the status bar
            return
        QMessageBox.warning(
            self.window,
            f"{title} stopped",
            f"{message}\n\nDetails are in the log (Help > Open log folder).",
        )

    def _on_thread_finished(self) -> None:
        if self.thread is not None:
            self.thread.deleteLater()
        self.thread = None
        self.grouping = False
        then, self._then = self._then, None
        self.window.faces_label.setVisible(False)
        self.window.faces_pause_button.setVisible(False)
        self.window.update_actions()
        self.changed.emit()
        if then is not None and not self.window.closing:
            then()
