"""The Settings page (docs/ui-revamp.md §6.6): one scrolling page of cards.

The window wires the signals. The theme is saved by the window (``set_theme``); this page saves
the font itself (``preferences``) and only reports the change, so the window just applies it.
The page opens the licences file and copies the data folder path on its own, and never touches
the database."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from imagory import __version__, paths, preferences
from imagory.ui import theme
from imagory.ui.fonts import FONT_CHOICES

LICENCES_FILE = "THIRD_PARTY_LICENSES.txt"
THEME_LABELS = {theme.SYSTEM: "System", theme.LIGHT_MODE: "Light", theme.DARK_MODE: "Dark"}
SHORTCUTS = (
    ("Add source", "Ctrl+O"),
    ("Rescan all", "F5"),
    ("Settings", "Ctrl+,"),
    ("Quit", "Ctrl+Q"),
    ("Collapse sidebar", "Ctrl+B"),
)
PRIVACY_PROMISE = (
    "Imagory only reads your photos and never changes, moves, or deletes them. "
    "It makes no network connections."
)


def licences_path() -> Path:
    """The bundled licences file: in the bundle's resources, or at the repository root."""
    bundled = paths.resource_path(LICENCES_FILE)
    return bundled if bundled.is_file() else Path(__file__).resolve().parents[2] / LICENCES_FILE


def _button(text: str, variant: str = "secondary") -> QPushButton:
    button = QPushButton(text)
    button.setProperty("variant", variant)
    return button


class SettingsPage(QWidget):
    themeChanged = Signal(str)
    fontChanged = Signal(str)
    openDataFolderRequested = Signal()
    manageSourcesRequested = Signal()
    openLogFolderRequested = Signal()
    faceRecognitionRequested = Signal()

    def __init__(self, library_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.library_root = library_root
        prefs = preferences.load()

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(24, 16, 24, 24)
        column.setSpacing(16)
        title = QLabel("Settings")
        title.setObjectName("page-title")
        column.addWidget(title)
        column.addWidget(self._appearance_card(prefs))
        column.addWidget(self._faces_card())
        column.addWidget(self._library_card())
        column.addWidget(self._about_card())
        column.addStretch(1)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    # --- cards --------------------------------------------------------------------------

    def _card(self, heading: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setProperty("card", True)
        body = QVBoxLayout(card)
        body.setContentsMargins(16, 12, 16, 16)
        body.setSpacing(10)
        label = QLabel(heading)
        label.setObjectName("card-heading")
        body.addWidget(label)
        return card, body

    def _appearance_card(self, prefs: preferences.Prefs) -> QFrame:
        card, body = self._card("Appearance")
        row = QHBoxLayout()
        row.addWidget(QLabel("Theme"))
        self.theme_radios = QButtonGroup(self)
        self.theme_buttons: dict[str, QRadioButton] = {}
        for mode, text in THEME_LABELS.items():
            radio = QRadioButton(text)
            radio.toggled.connect(lambda on, m=mode: on and self.themeChanged.emit(m))
            self.theme_radios.addButton(radio)
            self.theme_buttons[mode] = radio
            row.addWidget(radio)
        row.addStretch(1)
        self.set_theme_mode(prefs.theme)
        body.addLayout(row)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("Font"))
        self.font_combo = QComboBox()
        self.font_combo.addItems(FONT_CHOICES)
        if prefs.font in FONT_CHOICES:
            self.font_combo.setCurrentText(prefs.font)
        self.font_combo.activated.connect(self._font_chosen)
        font_row.addWidget(self.font_combo)
        font_row.addStretch(1)
        body.addLayout(font_row)
        return card

    def _faces_card(self) -> QFrame:
        card, body = self._card("Face recognition")
        self.faces_body = body  # K1 fills this card
        body.addWidget(QLabel("Runs on this PC. Nothing is uploaded."))
        button = _button("Open face recognition…")
        button.clicked.connect(self.faceRecognitionRequested)
        body.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def _library_card(self) -> QFrame:
        card, body = self._card("Library")
        body.addWidget(QLabel("Data folder"))
        row = QHBoxLayout()
        self.folder_edit = QLineEdit(str(self.library_root))
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setAccessibleName("Data folder")
        row.addWidget(self.folder_edit, 1)
        self.copy_button = _button("Copy")
        self.copy_button.clicked.connect(self.copy_folder_path)
        row.addWidget(self.copy_button)
        open_button = _button("Open folder")
        open_button.clicked.connect(self.openDataFolderRequested)
        row.addWidget(open_button)
        body.addLayout(row)
        sources = _button("Manage sources ›", "ghost")
        sources.clicked.connect(self.manageSourcesRequested)
        body.addWidget(sources, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def _about_card(self) -> QFrame:
        card, body = self._card("About")
        version = QLabel(f"Imagory {__version__}")
        version.setObjectName("card-subheading")
        body.addWidget(version)
        for text in (PRIVACY_PROMISE, "Released under the MIT licence."):
            line = QLabel(text)
            line.setWordWrap(True)
            body.addWidget(line)

        shortcuts = QGridLayout()
        for row, (action, keys) in enumerate(SHORTCUTS):
            shortcuts.addWidget(QLabel(action), row, 0)
            shortcuts.addWidget(QLabel(keys), row, 1)
        shortcuts.setColumnStretch(2, 1)
        body.addLayout(shortcuts)

        buttons = QHBoxLayout()
        log_button = _button("Open log folder")
        log_button.clicked.connect(self.openLogFolderRequested)
        buttons.addWidget(log_button)
        self.licences_button = _button("Third-party licences")
        self.licences_button.clicked.connect(self.open_licences)
        buttons.addWidget(self.licences_button)
        buttons.addStretch(1)
        body.addLayout(buttons)
        return card

    # --- actions ------------------------------------------------------------------------

    def set_theme_mode(self, mode: str) -> None:
        """Show ``mode`` as chosen, without reporting a change."""
        radio = self.theme_buttons[theme.normalize_mode(mode)]
        radio.blockSignals(True)
        radio.setChecked(True)
        radio.blockSignals(False)

    def _font_chosen(self, _index: int) -> None:
        family = self.font_combo.currentText()
        preferences.save(replace(preferences.load(), font=family))
        self.fontChanged.emit(family)

    def copy_folder_path(self) -> None:
        QApplication.clipboard().setText(self.folder_edit.text())

    def open_licences(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(licences_path())))
