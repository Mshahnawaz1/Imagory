"""The Settings page (docs/ui-revamp.md §6.6): one scrolling page of cards.

The window wires the signals. The theme is saved by the window (``set_theme``); this page saves
the font itself (``preferences``) and only reports the change, so the window just applies it.
The page opens the licences file and copies the data folder path on its own, and never touches
the database."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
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
from imagory.ui.icons import button_icon
from imagory.ui.popups import ChoiceBox

LICENCES_FILE = "THIRD_PARTY_LICENSES.txt"
THEME_LABELS = {theme.SYSTEM: "System", theme.LIGHT_MODE: "Light", theme.DARK_MODE: "Dark"}
PRIVACY_PROMISE = (
    "Scanning and browsing leave your originals in place. Moving files to trash requires "
    "your confirmation. Imagory makes no network connections."
)
WINDOW_SHORTCUTS = (
    (QKeySequence.StandardKey.Open, "Add source"),
    (QKeySequence.StandardKey.Refresh, "Rescan all"),
    ("Ctrl+B", "Collapse or expand the sidebar"),
    ("Ctrl+,", "Settings"),
    ("Ctrl+Q", "Quit"),
)
SHORTCUTS = (
    (
        "Photo grid",
        (
            ("Arrows, Home, End", "Move between photos; with Shift, select"),
            ("Enter", "Open the photo or video preview"),
            ("Ctrl+Space", "Select or unselect the photo"),
            ("Ctrl+A", "Select all"),
            ("Esc", "Clear the selection"),
            ("Ctrl+Plus, Ctrl+Minus, Ctrl+scroll", "Larger or smaller thumbnails"),
            ("Ctrl+0", "Default thumbnail size"),
            ("I", "Show or hide the photo details"),
        ),
    ),
    (
        "Photo viewer",
        (
            ("Left, Right", "Previous or next photo"),
            ("Plus, Minus, 0", "Zoom in, zoom out, fit"),
            ("I", "Show or hide the photo details"),
            ("F", "Show or hide face boxes"),
            ("E", "Edit a still photo"),
            ("Space", "Play the video in the preview"),
            ("Esc, Backspace", "Back to the photos"),
        ),
    ),
    (
        "Trash",
        (
            ("Ctrl+A", "Select all trashed files"),
            ("Esc", "Clear the selection"),
        ),
    ),
    (
        "Video player",
        (
            ("Space", "Play or pause when the player has focus"),
            ("Esc", "Close playback"),
        ),
    ),
)


def licences_path() -> Path:
    """The bundled licences file: in the bundle's resources, or at the repository root."""
    bundled = paths.resource_path(LICENCES_FILE)
    return bundled if bundled.is_file() else Path(__file__).resolve().parents[2] / LICENCES_FILE


def _button(text: str, variant: str = "secondary", *, glyph: str | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setProperty("variant", variant)
    if glyph:
        button.setProperty("settings_icon", glyph)
    return button


class SettingsPage(QWidget):
    themeChanged = Signal(str)
    fontChanged = Signal(str)
    openDataFolderRequested = Signal()
    manageSourcesRequested = Signal()
    openLogFolderRequested = Signal()

    def __init__(self, library_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.library_root = library_root
        prefs = preferences.load()

        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(24, 16, 24, 24)
        column.setSpacing(16)
        column.addWidget(self._appearance_card(prefs))
        column.addWidget(self._faces_card())
        column.addWidget(self._library_card())
        column.addWidget(self._shortcuts_card())
        column.addWidget(self._about_card())
        column.addStretch(1)

        self.scroll = scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Tab goes to the controls in it
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self._tint_icons()

    def _tint_icons(self) -> None:
        t = theme.tokens()
        for button in self.findChildren(QPushButton):
            if glyph := button.property("settings_icon"):
                button.setIcon(button_icon(glyph, t.text, t.text_disabled))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(
            self, "scroll"
        ):
            self._tint_icons()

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
        self.font_combo = ChoiceBox()
        self.font_combo.setAccessibleName("Font")
        self.font_combo.addItems(FONT_CHOICES)
        if prefs.font in FONT_CHOICES:
            self.font_combo.setCurrentText(prefs.font)
        self.font_combo.activated.connect(self._font_chosen)
        font_row.addWidget(self.font_combo)
        font_row.addStretch(1)
        body.addLayout(font_row)

        size_row = QHBoxLayout()
        self.size_combo = ChoiceBox()
        self.size_combo.setAccessibleName("Interface size")
        size_label = QLabel("Interface size")
        size_label.setBuddy(self.size_combo)
        size_row.addWidget(size_label)
        for percent in preferences.INTERFACE_SIZES:
            self.size_combo.addItem(f"{percent} %", percent)
        self.size_combo.setCurrentIndex(max(0, self.size_combo.findData(prefs.interface_size)))
        self.size_combo.activated.connect(self._size_chosen)
        size_row.addWidget(self.size_combo)
        self.size_note = QLabel("Restart Imagory to apply a new interface size.")
        self.size_note.setObjectName("muted")
        self.size_note.setWordWrap(True)
        self.size_combo.setAccessibleDescription(self.size_note.text())
        size_row.addStretch(1)
        body.addLayout(size_row)
        body.addWidget(self.size_note)
        return card

    def _faces_card(self) -> QFrame:
        card, body = self._card("Face recognition")
        self.faces_card = card
        self.faces_body = body  # the face controller fills this card
        return card

    def _library_card(self) -> QFrame:
        card, body = self._card("Library")
        body.addWidget(QLabel("Data folder"))
        row = QHBoxLayout()
        self.folder_edit = QLineEdit(str(self.library_root))
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setAccessibleName("Data folder")
        row.addWidget(self.folder_edit, 1)
        self.copy_button = _button("Copy", glyph="action-copy")
        self.copy_button.clicked.connect(self.copy_folder_path)
        row.addWidget(self.copy_button)
        open_button = _button("Open folder", glyph="folder-open")
        open_button.clicked.connect(self.openDataFolderRequested)
        row.addWidget(open_button)
        body.addLayout(row)
        sources = _button("Manage sources ›", "ghost")
        sources.clicked.connect(self.manageSourcesRequested)
        body.addWidget(sources, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def _shortcuts_card(self) -> QFrame:
        card, body = self._card("Keyboard shortcuts")
        window_shortcuts = tuple(
            (QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText), what)
            for keys, what in WINDOW_SHORTCUTS
        )
        for title, rows in (("Anywhere", window_shortcuts), *SHORTCUTS):
            heading = QLabel(title)
            heading.setObjectName("card-subheading")
            body.addWidget(heading)
            grid = QGridLayout()
            grid.setHorizontalSpacing(24)
            grid.setVerticalSpacing(4)
            grid.setColumnMinimumWidth(0, 240)
            grid.setColumnStretch(1, 1)
            for row, (keys, what) in enumerate(rows):
                for column, text in enumerate((keys, what)):
                    label = QLabel(text)
                    label.setWordWrap(True)
                    grid.addWidget(label, row, column)
            body.addLayout(grid)
        return card

    def _about_card(self) -> QFrame:
        card, body = self._card("About")
        version = QLabel(f"Imagory {__version__}")
        version.setObjectName("card-subheading")
        body.addWidget(version)
        for text in (PRIVACY_PROMISE, "Released under GNU GPLv3 only."):
            line = QLabel(text)
            line.setWordWrap(True)
            body.addWidget(line)

        buttons = QHBoxLayout()
        log_button = _button("Open log folder", glyph="folder-open")
        log_button.clicked.connect(self.openLogFolderRequested)
        buttons.addWidget(log_button)
        self.licences_button = _button("Third-party licences")
        self.licences_button.clicked.connect(self.open_licences)
        buttons.addWidget(self.licences_button)
        buttons.addStretch(1)
        body.addLayout(buttons)
        return card

    def show_faces_card(self) -> None:
        self.scroll.ensureWidgetVisible(self.faces_card)

    # --- actions ------------------------------------------------------------------------

    def set_theme_mode(self, mode: str) -> None:
        """Show ``mode`` as chosen, without reporting a change."""
        radio = self.theme_buttons[theme.normalize_mode(mode)]
        radio.blockSignals(True)
        radio.setChecked(True)
        radio.blockSignals(False)

    def _size_chosen(self, _index: int) -> None:
        percent = self.size_combo.currentData()
        preferences.save(replace(preferences.load(), interface_size=percent))

    def _font_chosen(self, _index: int) -> None:
        family = self.font_combo.currentText()
        preferences.save(replace(preferences.load(), font=family))
        self.fontChanged.emit(family)

    def copy_folder_path(self) -> None:
        QApplication.clipboard().setText(self.folder_edit.text())

    def open_licences(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(licences_path())))
