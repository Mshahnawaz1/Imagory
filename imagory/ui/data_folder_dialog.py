"""Startup dialogs for the data folder: first-run choice and the "folder not found" prompt."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from imagory import data_folder
from imagory.ui.dialogs import set_tone, title_label
from imagory.ui.icons import app_icon

INTRO = (
    "Imagory keeps everything it knows about your photos in one folder: the library database, "
    "thumbnails, logs and cleaned Google Takeout copies. Back this folder up to keep your "
    "albums and edits. Your photos are never changed or moved."
)


def _label(text: str = "") -> QLabel:
    """Wrapped text, shown as plain text because it may hold a path."""
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _column(dialog: QDialog, heading: str) -> QVBoxLayout:
    """The dialog's layout, opening with the app icon and ``heading``."""
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 24, 24, 20)
    layout.setSpacing(12)
    logo = QLabel()
    logo.setPixmap(app_icon().pixmap(40, 40))
    layout.addWidget(logo)
    layout.addWidget(title_label(heading))
    return layout


def _fit_height(dialog: QDialog) -> None:
    """Size the dialog so wrapped labels aren't clipped (their height depends on the width)."""
    width = dialog.minimumWidth()
    dialog.resize(width, dialog.layout().totalHeightForWidth(width))


class FirstRunDialog(QDialog):
    """Choose the data folder. ``folder`` is the folder to use after ``accept``."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        suggestion: Path | None = None,
        heading: str = "Choose your Imagory folder",
        pick_folder: Callable[[QWidget, str], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Imagory")
        self.setMinimumWidth(520)
        self._pick_folder = pick_folder or (lambda p, t: QFileDialog.getExistingDirectory(p, t))
        self.folder: Path | None = None

        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.browse = QPushButton("Browse…")
        self.browse.clicked.connect(self._browse)
        self.message = _label()
        self.quit_button = QPushButton("Quit")
        self.quit_button.clicked.connect(self.reject)
        self.continue_button = QPushButton("Continue")
        self.continue_button.setDefault(True)
        self.continue_button.clicked.connect(self.accept)

        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(self.browse)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.quit_button)
        buttons.addWidget(self.continue_button)
        layout = _column(self, heading)
        layout.addWidget(_label(INTRO))
        layout.addLayout(row)
        layout.addWidget(self.message)
        layout.addSpacing(8)
        layout.addLayout(buttons)
        self.set_choice(suggestion or data_folder.default_suggestion())
        _fit_height(self)

    def _browse(self) -> None:
        chosen = self._pick_folder(self, "Choose the Imagory folder")
        if chosen:
            self.set_choice(Path(chosen))

    def set_choice(self, picked: Path) -> None:
        """Take ``picked`` (the Imagory subfolder rule applies) and show what will happen."""
        folder = data_folder.resolve_choice(picked)
        check = data_folder.check_data_folder(folder)
        self.path_edit.setText(str(folder))
        if check.error:
            text = check.error
        elif data_folder.is_library(folder):
            text = "An existing Imagory library was found here and will be used."
        elif folder != picked:
            text = f"This folder isn't empty, so Imagory will use its own subfolder: {folder.name}."
        else:
            text = "Imagory will create its files in this folder."
        if check.warning:
            text += f"\n\nWarning: {check.warning}"
        self.message.setText(text)
        set_tone(self.message, "error" if check.error else "warning" if check.warning else "")
        self.folder = None if check.error else folder
        self.continue_button.setEnabled(self.folder is not None)


class MissingFolderDialog(QDialog):
    """The saved data folder can't be found. ``choice`` is retry, choose or quit."""

    def __init__(self, folder: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Imagory")
        self.setMinimumWidth(480)
        self.choice = "quit"
        layout = _column(self, "Can't find your Imagory folder")
        path = _label(str(folder))
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        set_tone(path, "error")
        layout.addWidget(path)
        layout.addWidget(
            _label(
                "If it is on a drive that isn't connected, connect it and retry. "
                "If you moved or copied the folder, choose its new location. Nothing is "
                "created or deleted until you decide."
            )
        )
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for text, choice in (
            ("Quit", "quit"),
            ("Choose another folder…", "choose"),
            ("Retry", "retry"),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, c=choice: self._done(c))
            buttons.addWidget(button)
            if choice == "retry":
                button.setDefault(True)
                retry = button
        layout.addSpacing(8)
        layout.addLayout(buttons)
        retry.setFocus()  # or Quit takes the focus, and Enter with it
        _fit_height(self)

    def _done(self, choice: str) -> None:
        self.choice = choice
        self.accept()
