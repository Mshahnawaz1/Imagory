"""Settings › Face recognition: what the optional extension is; installing, verifying and removing
it; and the face run controls (Find faces, Pause, Retry failed, Low impact, Re-group, Delete all
face data), which the window's face controller carries out. Slow steps run on a worker thread.
This section makes no network calls: it only hands the release page's address to the system
browser when the user clicks."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QThread, QUrl
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from imagory import db
from imagory.faces import client, extension
from imagory.ui.cleanup_wizard import format_bytes
from imagory.ui.dialogs import StateButton, confirm_destructive
from imagory.ui.faces_thread import delete_all_face_data, read_source_counts
from imagory.ui.popups import ChoiceBox

if TYPE_CHECKING:
    from imagory.ui.main_window.faces import FacesController

log = logging.getLogger(__name__)

ARCHIVE_FILTER = "Face recognition extension (*.zip *.tar.gz)"
INTRO = (
    "Face recognition is an optional extension (about 90 MB) that finds faces in your photos "
    "so you can name the people in them. It runs on this computer only: no photo, face or name "
    "ever leaves it. Face data is stored in your Imagory folder, so a backup of that folder "
    "includes it. Imagory works fully without it."
)
UNSUPPORTED = "Face recognition is not available for this operating system or processor."
OFFICIAL_ONLY = "Download only from the official release page."
UNINSTALL_NOTE = "Face data and names stay. Only the extension program is removed."
# The real helper's time per photo at 1,024 px on a busy computer; only for the estimate.
SECONDS_PER_PHOTO = 0.4
LOW_IMPACT_TIP = (
    "Use half the processor threads, so the computer stays responsive. "
    "Takes longer. Applies from the next run."
)
SOURCE_TIP = "Faces are found in one source at a time. Pick another source and run again."
REGROUP_NOTE = "Re-group sorts all unnamed faces into groups afresh. Names you gave stay."


class _Job(QThread):
    """Runs one function off the main thread, keeping its result or an error message."""

    def __init__(self, work: Callable[[], object], on_done: Callable, parent: QWidget) -> None:
        super().__init__(parent)
        self._work = work
        self.on_done = on_done
        self.result: object = None
        self.error: str | None = None

    def run(self) -> None:
        try:
            self.result = self._work()
        except (extension.ExtensionError, client.HelperError) as exc:
            self.error = str(exc)
        except Exception as exc:  # a bug must reach the user as a message, not kill the thread
            log.exception("Face recognition extension job failed")
            self.error = f"Something went wrong: {exc}"


def describe_models(manifest: extension.Manifest) -> str:
    if not manifest.models:
        return "Models: none included yet"
    return "Models:\n" + "\n".join(f"  {m.name} ({m.licence})" for m in manifest.models)


def estimate_text(photos: int) -> str:
    """How long looking at ``photos`` photos may take, said before a run starts."""
    hours = photos * SECONDS_PER_PHOTO / 3600
    if hours < 1:
        took = "less than an hour"
    elif hours < 1.5:
        took = "about an hour"
    else:
        took = f"about {math.ceil(hours)} hours"
    return (
        f"About {photos:,} photos to look at. This can take {took}. "
        "You can keep using Imagory, and pause at any time."
    )


def counts_text(counts: db.FaceCounts) -> str:
    text = f"Faces found: {counts.faces:,} in {counts.done:,} of {counts.photos:,} photos."
    if counts.errors:
        photos = "1 photo" if counts.errors == 1 else f"{counts.errors:,} photos"
        text += f" {photos} could not be read."
    return text


def source_status(counts: db.FaceCounts) -> str:
    if counts.photos == 0:
        return "No photos to scan"
    attempted = counts.done + counts.errors
    if attempted == 0:
        return "Not scanned"
    if attempted < counts.photos:
        return f"{attempted:,} of {counts.photos:,} scanned"
    return "Scanned with errors" if counts.errors else "Scanned"


class FacesSection(QWidget):
    """The body of the Face recognition card on the Settings page."""

    def __init__(
        self, library_root: Path, faces: FacesController, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.library_root = library_root
        self.faces = faces
        self._job: _Job | None = None
        self._counts: db.FaceCounts | None = None
        self._source_counts: dict[int, db.FaceCounts] | None = None
        self._counts_pending = False

        self.intro = self._label(INTRO)
        self.details = self._label("")
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.counts = self._label("")  # faces found so far, and the estimate for the rest
        self.status = self._label("")  # progress, and the result of the last action
        self.error = self._label("")
        self.error.setObjectName("error")
        for label in (self.counts, self.status, self.error):
            label.hide()

        self.download_button = QPushButton("Open download page", self)
        self.install_button = StateButton(
            "Install extension from file…", "Install again from file…", parent=self
        )
        self.verify_button = QPushButton("Verify", self)
        self.uninstall_button = QPushButton("Uninstall", self)
        self.download_button.clicked.connect(self.open_download_page)
        self.install_button.clicked.connect(self.choose_archive)
        self.verify_button.clicked.connect(self.start_verify)
        self.uninstall_button.clicked.connect(self.uninstall)
        self.action_buttons = (
            self.download_button,
            self.install_button,
            self.verify_button,
            self.uninstall_button,
        )

        self.source_label = QLabel("Source:", self)
        self.source_box = ChoiceBox(self)
        self.source_box.setAccessibleName("Source for the face run")
        self.source_box.setToolTip(SOURCE_TIP)
        self.source_box.currentIndexChanged.connect(self._select_source)
        self.find_button = StateButton(
            "Find faces", "Pause", "Pausing…", "Resume", "Grouping…", parent=self
        )
        self.retry_button = QPushButton("Retry failed", self)
        self.low_impact = QCheckBox("Low impact", self)
        self.low_impact.setToolTip(LOW_IMPACT_TIP)
        self.low_impact.setChecked(faces.low_impact)
        self.regroup_button = QPushButton("Re-group", self)
        self.regroup_note = self._label(REGROUP_NOTE)
        self.delete_button = QPushButton("Delete all face data…", self)
        self.find_button.clicked.connect(self.find_or_pause)
        self.retry_button.clicked.connect(lambda: faces.retry_failed(self.source_id))
        self.regroup_button.clicked.connect(lambda: faces.start(regroup=True))
        self.low_impact.toggled.connect(faces.set_low_impact)
        self.delete_button.clicked.connect(self.delete_face_data)
        faces.changed.connect(self._on_run_changed)
        faces.progressed.connect(self._show_counts)
        faces.window.scan_state_changed.connect(self._set_busy_state)
        faces.window.sources_changed.connect(self._sources_changed)

        source_row = QHBoxLayout()
        source_row.addWidget(self.source_label)
        source_row.addWidget(self.source_box, 1)
        run_row = QHBoxLayout()
        for widget in (self.find_button, self.retry_button, self.low_impact):
            run_row.addWidget(widget)
        run_row.addStretch(1)
        regroup_row = QHBoxLayout()
        regroup_row.addWidget(self.regroup_button)
        regroup_row.addWidget(self.regroup_note, 1)
        row = QHBoxLayout()
        for button in self.action_buttons:
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.delete_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for widget in (self.intro, self.details, self.counts):
            layout.addWidget(widget)
        layout.addSpacing(8)  # the text, then the face run, then the extension's own buttons
        layout.addLayout(source_row)
        layout.addLayout(run_row)
        layout.addLayout(regroup_row)
        for widget in (self.status, self.error):
            layout.addWidget(widget)
        layout.addSpacing(8)
        layout.addLayout(row)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)  # no button looks highlighted just by being first
        self.refresh()
        if faces.running and faces.counts is not None:
            self._show_counts(faces.counts)

    def showEvent(self, event: QShowEvent) -> None:
        """The page stays alive between visits, so show the current state each time."""
        super().showEvent(event)
        self.refresh()
        self._load_counts()

    def _show_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _show_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def _label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setWordWrap(True)
        return label

    # --- state ----------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._job is not None

    def refresh(self) -> None:
        """Show the state on disk: not installed, installed, or installed with its program gone."""
        inst = extension.installed(self.library_root)
        missing = inst is not None and not extension.entry_exists(inst)
        unsupported = inst is None and extension.current_platform() is None
        self.intro.setVisible(inst is None)
        self.details.setVisible(inst is not None or unsupported)
        if inst is None:
            self.details.setText(UNSUPPORTED)
        else:
            self.details.setText(self._installed_text(inst, missing))
        self.download_button.setVisible(inst is None or missing)
        self.install_button.setVisible(inst is None or missing)
        self.install_button.setText(
            "Install again from file…" if missing else "Install extension from file…"
        )
        self.verify_button.setVisible(inst is not None and not missing)
        self.uninstall_button.setVisible(inst is not None)
        runnable = self.faces.ready() is not None
        self._fill_sources()
        self.source_label.setVisible(runnable)
        self.source_box.setVisible(runnable)
        self.find_button.setVisible(runnable)
        self.low_impact.setVisible(runnable)
        regroup = runnable and self.faces.first_run_done
        self.regroup_button.setVisible(regroup)
        self.regroup_note.setVisible(regroup)
        self._set_busy_state()

    @property
    def source_id(self) -> int | None:
        """The source the next run covers: the one picked in the box."""
        return self.source_box.currentData()

    def _fill_sources(self) -> None:
        """List the library's sources, keeping the pick, else the source of the last run."""
        keep = self.source_id if self.source_id is not None else self.faces.source_id
        self.source_box.blockSignals(True)  # the counts are read by the caller
        self.source_box.clear()
        for source in db.list_sources(self.faces.window.conn):
            label = source.label
            if self._source_counts is not None:
                counts = self._source_counts.get(source.id, db.FaceCounts(0, 0, 0, 0))
                label = f"{label} — {source_status(counts)}"
            self.source_box.addItem(label, source.id)
        self.source_box.setCurrentIndex(max(0, self.source_box.findData(keep)))
        self.source_box.blockSignals(False)

    def _installed_text(self, inst: extension.Installed, missing: bool) -> str:
        text = f"Installed: version {inst.manifest.version}\n{describe_models(inst.manifest)}"
        if missing:
            text += "\n\nThe extension's program file is missing. Install it again."
        return text

    def _set_busy_state(self) -> None:
        idle = not self.busy
        running = self.faces.running
        for button in self.action_buttons:
            button.setEnabled(idle)
        if extension.current_platform() is None or running:
            self.install_button.setEnabled(False)
        self.uninstall_button.setEnabled(idle and not running)  # its program is in use
        blocked = self.faces.blocked_reason()
        pausing = running and self.faces.thread.pause_requested
        grouping = running and self.faces.grouping  # a group step can't be paused
        has_source = self.source_id is not None
        can_resume = has_source and self.source_id == self.faces.paused_source_id
        self.source_box.setEnabled(idle and not running)
        if running:
            text = "Grouping…" if grouping else "Pausing…" if pausing else "Pause"
        else:
            text = "Resume" if can_resume else "Find faces"
        self.find_button.setText(text)
        self.find_button.setEnabled(
            not pausing and not grouping and (running or (idle and blocked is None and has_source))
        )
        can_change = idle and not running and blocked is None
        errors = self._counts.errors if self._counts is not None else 0
        self.retry_button.setVisible(self.find_button.isVisibleTo(self) and errors > 0)
        self.retry_button.setEnabled(can_change and has_source)
        self.regroup_button.setEnabled(can_change)
        self.low_impact.setEnabled(not running)  # a run keeps its thread count
        self.delete_button.setEnabled(can_change and has_source)
        self._show_counts_text(blocked)

    def _start(self, work: Callable[[], object], message: str, on_done: Callable) -> None:
        """Run ``work`` on a job thread. Without a ``message`` the job is quiet and keeps the
        last action's result on show."""
        if message:
            self._show_error("")
            self._show_status(message)
        job = self._job = _Job(work, on_done, self)
        job.finished.connect(self._finished)
        self._set_busy_state()
        job.start()

    def _finished(self) -> None:
        """Runs on the main thread once the job's thread has ended, so a follow-up job is safe."""
        job, self._job = self._job, None
        job.deleteLater()
        self.refresh()
        if job.error is not None:
            self._show_status("")
            self._show_error(job.error)
        else:
            job.on_done(job.result)
        if self._counts_pending and self._job is None:
            self._load_counts()

    def wait_for_job(self) -> None:
        """Let a running job finish: the window is closing, and a thread can't be destroyed
        while it runs."""
        if self._job is not None:
            self._job.wait()

    # --- actions --------------------------------------------------------------------------

    def open_download_page(self) -> None:
        QDesktopServices.openUrl(QUrl(extension.DOWNLOAD_PAGE))

    def choose_archive(self) -> None:
        name, _filter = QFileDialog.getOpenFileName(self, "Install extension", "", ARCHIVE_FILTER)
        if not name:
            return
        archive = Path(name)
        self._start(
            lambda: extension.inspect_archive(archive),
            "Checking the file…",
            lambda info: self._confirm_install(archive, info),
        )

    def _confirm_install(self, archive: Path, info: extension.ArchiveInfo) -> None:
        self._show_status("")
        text = (
            f"Install Imagory face recognition {info.manifest.version}?\n\n"
            f"{describe_models(info.manifest)}\n\n"
            f"Size when installed: {format_bytes(info.unpacked_size)}\n"
            f"File SHA-256:\n{info.archive_sha256}\n\n"
            f"{OFFICIAL_ONLY} Compare the checksum above with SHA256SUMS on that page."
        )
        if not self.confirm("Install extension", text):
            return
        self._start(
            lambda: extension.install(archive, self.library_root),
            "Installing…",
            self._installed,
        )

    def _installed(self, _inst: extension.Installed) -> None:
        self._show_status("Face recognition extension installed.")
        self._load_counts()

    def start_verify(self) -> None:
        inst = extension.installed(self.library_root)
        if inst is not None:
            self._start(lambda: extension.verify(inst), "Verifying…", self._verified)

    def _verified(self, changed: list[str]) -> None:
        if not changed:
            self._show_status("Verified: every file is as it was installed.")
            return
        self._show_status("")
        self._show_error(
            "These files are missing or changed:\n"
            + "\n".join(changed)
            + "\n\nUninstall, then install the extension again."
        )

    def uninstall(self) -> None:
        if not confirm_destructive(self, "Uninstall the extension?", UNINSTALL_NOTE, "Uninstall"):
            return
        self._start(
            lambda: extension.uninstall(self.library_root),
            "Uninstalling…",
            lambda _result: self._show_status("The extension was uninstalled."),
        )

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    # --- face runs ------------------------------------------------------------------------

    def _load_counts(self) -> None:
        """Read the counts off the main thread (slow on a large library), unless a run is
        reporting them."""
        self._counts_pending = self.busy
        if self.busy or self.faces.running or self.faces.window.closing:
            return
        ready = self.faces.ready()
        if ready is None or self.source_id is None:
            return
        model_id = ready[1]
        self._start(
            lambda: read_source_counts(self.library_root, model_id), "", self._show_source_counts
        )

    def _sources_changed(self) -> None:
        if self.isVisible():
            self._fill_sources()
            self._load_counts()

    def _show_source_counts(self, counts: dict[int, db.FaceCounts]) -> None:
        self._source_counts = counts
        self._fill_sources()
        if not self.faces.running:
            self._select_source()

    def _select_source(self) -> None:
        if self._source_counts is None or self.source_id is None:
            self._counts = None
            self._set_busy_state()
        else:
            self._show_counts(self._source_counts.get(self.source_id, db.FaceCounts(0, 0, 0, 0)))

    def _show_counts(self, counts: db.FaceCounts) -> None:
        self._counts = counts
        self._set_busy_state()

    def _show_counts_text(self, blocked: str | None) -> None:
        """The counts, then why a run can't start or how long one would take."""
        counts = self._counts
        self.counts.setVisible(counts is not None)
        if counts is None:
            return
        lines = [counts_text(counts)]
        left = counts.photos - counts.done - counts.errors
        if not self.faces.running:
            if blocked is not None:
                lines.append(blocked)
            elif left > 0:
                lines.append(estimate_text(left))
        self.counts.setText("\n".join(lines))

    def _on_run_changed(self) -> None:
        self._set_busy_state()
        if not self.faces.running:
            self._load_counts()

    def find_or_pause(self) -> None:
        if self.faces.running:
            self.faces.pause()
        else:
            self.faces.start(self.source_id)

    def delete_face_data(self) -> None:
        text = (
            "This deletes every face Imagory found and the face pictures it made. Your photos "
            "stay, and so do people from Takeout or added by you."
        )
        names = self.faces.face_only_people()
        if names:
            text += "\n\nThese people were only found through faces and will be deleted:\n"
            text += "\n".join(names)
        if not confirm_destructive(self, "Delete all face data?", text, "Delete face data"):
            return
        self._start(
            lambda: delete_all_face_data(self.library_root), "Deleting face data…", self._deleted
        )

    def _deleted(self, _names: list[str]) -> None:
        self._counts = None
        self._source_counts = None
        self._show_status("All face data was deleted.")
        self.faces.after_delete()
        self._load_counts()
