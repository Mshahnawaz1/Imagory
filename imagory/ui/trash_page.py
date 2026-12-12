"""A read-only list of the files in the library's trash folder."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget

log = logging.getLogger(__name__)


class TrashPage(QWidget):
    changed = Signal()

    def __init__(self, folder: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.folder = folder
        self.files = QListWidget(self)
        self.files.setAccessibleName("Trash files")
        self.files.setUniformItemSizes(True)
        self.message = QLabel("Trash is empty", self)
        self.message.setObjectName("muted")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)

        self.open_button = QPushButton("Open trash folder", self)
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self._open_folder)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self.refresh)
        self._read_failed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 16, 16)
        layout.addWidget(self.message, 1)
        layout.addWidget(self.files, 1)

    def refresh(self) -> None:
        """Read the directory again so changes made in the file manager appear here."""
        names: list[str] = []
        available = False
        self._read_failed = False
        try:
            if self.folder.is_symlink() or self.folder.is_junction():
                raise OSError("The trash folder is a link")
            with os.scandir(self.folder) as entries:
                names = sorted(
                    (entry.name for entry in entries if entry.is_file(follow_symlinks=False)),
                    key=lambda name: (name.casefold(), name),
                )
            available = True
        except FileNotFoundError:
            pass  # Imagory creates the folder on first use.
        except OSError as exc:
            log.warning("Could not list trash folder %s: %s", self.folder, exc)
            self._read_failed = True

        watched = str(self.folder) in self._watcher.directories()
        if available and not watched:
            self._watcher.addPath(str(self.folder))
        elif watched and not available:
            self._watcher.removePath(str(self.folder))
        self.files.clear()
        self.files.addItems(names)
        self.files.setVisible(bool(names))
        self.message.setText(
            "Could not read the trash folder." if self._read_failed else "Trash is empty"
        )
        self.message.setVisible(not names)
        self.open_button.setEnabled(available)
        self.changed.emit()

    def count_text(self) -> str:
        count = self.files.count()
        return "" if self._read_failed else f"{count:,} {'file' if count == 1 else 'files'}"

    def _open_folder(self) -> None:
        if self.folder.is_dir() and not (self.folder.is_symlink() or self.folder.is_junction()):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))
        else:
            self.refresh()
