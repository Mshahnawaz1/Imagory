"""Help > Face recognition: what the optional extension is, and installing, verifying and
removing it. Slow steps run on a worker thread. This dialog makes no network calls: it only
hands the release page's address to the system browser when the user clicks."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from imagory.faces import client, extension
from imagory.ui.cleanup_wizard import format_bytes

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


class FacesDialog(QDialog):
    def __init__(self, library_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Face recognition")
        self.library_root = library_root
        self._job: _Job | None = None

        self.heading = QLabel("Face recognition extension", self)
        self.heading.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.intro = self._label(INTRO)
        self.details = self._label("")
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = self._label("")  # progress, and the result of the last action
        self.error = self._label("")
        self.error.setObjectName("error")
        self.status.hide()
        self.error.hide()

        self.download_button = QPushButton("Open download page", self)
        self.install_button = QPushButton("Install extension from file…", self)
        self.verify_button = QPushButton("Verify", self)
        self.uninstall_button = QPushButton("Uninstall", self)
        self.close_button = QPushButton("Close", self)
        self.download_button.clicked.connect(self.open_download_page)
        self.install_button.clicked.connect(self.choose_archive)
        self.verify_button.clicked.connect(self.start_verify)
        self.uninstall_button.clicked.connect(self.uninstall)
        self.close_button.clicked.connect(self.reject)
        self.action_buttons = (
            self.download_button,
            self.install_button,
            self.verify_button,
            self.uninstall_button,
        )

        row = QHBoxLayout()
        for button in self.action_buttons:
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        for widget in (self.heading, self.intro, self.details, self.status, self.error):
            layout.addWidget(widget)
        layout.addLayout(row)
        self.setMinimumWidth(540)
        self.refresh()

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
        self._set_busy_state()

    def _installed_text(self, inst: extension.Installed, missing: bool) -> str:
        text = f"Installed: version {inst.manifest.version}\n{describe_models(inst.manifest)}"
        if missing:
            text += "\n\nThe extension's program file is missing. Install it again."
        return text

    def _set_busy_state(self) -> None:
        idle = not self.busy
        for button in (*self.action_buttons, self.close_button):
            button.setEnabled(idle)
        if extension.current_platform() is None:
            self.install_button.setEnabled(False)

    def _start(self, work: Callable[[], object], message: str, on_done: Callable) -> None:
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

    def reject(self) -> None:
        if not self.busy:  # closing mid-install would destroy the running thread
            super().reject()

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
            lambda inst: self._show_status(f"Installed version {inst.manifest.version}."),
        )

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
        if not self.confirm("Uninstall extension", f"Uninstall the extension?\n\n{UNINSTALL_NOTE}"):
            return
        self._start(
            lambda: extension.uninstall(self.library_root),
            "Uninstalling…",
            lambda _result: self._show_status("The extension was uninstalled."),
        )

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes
