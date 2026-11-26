"""Dialogs for adding sources and managing the library's sources."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from imagory import db
from imagory.takeout import Detection

if TYPE_CHECKING:
    from imagory.ui.main_window import MainWindow

_NUMBER_ALIGN = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
TYPE_NAMES = {
    "plain": "Plain folder",
    "takeout": "Google Takeout export",
    "cleaned": "Cleaned Takeout (made by Imagory)",
}


def default_label(folder: Path) -> str:
    return folder.name or str(folder)


def format_scan_time(utc: str | None) -> str:
    """``2026-10-31T09:15:02.123456Z`` as ``2026-10-31 09:15`` UTC, or "Never"."""
    if not utc:
        return "Never"
    return utc[:16].replace("T", " ") + " UTC"


class TypeCombo(QComboBox):
    def __init__(self, current: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        for value in db.SOURCE_TYPES:
            self.addItem(TYPE_NAMES[value], value)
        self.setCurrentIndex(db.SOURCE_TYPES.index(current))

    @property
    def value(self) -> str:
        return self.currentData()


class AddSourceDialog(QDialog):
    """Name the new source and confirm or change its detected type."""

    def __init__(self, folder: Path, detection: Detection, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Add source")
        self.detection = detection
        self.label_edit = QLineEdit(default_label(folder), self)
        # A cleanup output is always ``cleaned``; the user can't pick another type for it.
        self.fixed_type = detection.type if detection.type not in db.SOURCE_TYPES else None
        self.type_combo = TypeCombo(detection.type if self.fixed_type is None else "plain", self)
        type_field: QWidget = self.type_combo
        if self.fixed_type is not None:
            self.type_combo.hide()
            type_field = QLabel(TYPE_NAMES[self.fixed_type], self)
        detected = QLabel(f"Detected: {TYPE_NAMES[detection.type]}. {detection.reason}", self)
        detected.setWordWrap(True)
        folder_label = QLabel(str(folder), self)
        folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        form = QFormLayout()
        form.addRow("Folder:", folder_label)
        form.addRow("Label:", self.label_edit)
        form.addRow("Type:", type_field)
        form.addRow("", detected)
        note = QLabel("Imagory only reads this folder. Your photos are never changed.", self)
        note.setWordWrap(True)

        # A Takeout folder is cleaned up first by default (PRD §8.1): its albums only come
        # into the library through a cleanup (PRD §8.10).
        self.clean_radio = QRadioButton("Clean up first (recommended)", self)
        self.clean_note = QLabel(
            "Makes a cleaned copy in new folder: Removes duplicates;"
            "Each photo maintain their original metadata."
            "The copy needs about as much free"
            "space as this folder and takes longer than a scan.",
            self,
        )
        self.clean_note.setWordWrap(True)
        self.clean_note.setContentsMargins(22, 0, 0, 4)  # under its radio button
        self.as_is_radio = QRadioButton("Add as is (scan this folder, no albums)", self)
        self.clean_radio.setChecked(True)
        self.choice = QWidget(self)
        choice_box = QVBoxLayout(self.choice)
        choice_box.setContentsMargins(0, 0, 0, 0)
        choice_box.addWidget(self.clean_radio)
        choice_box.addWidget(self.clean_note)
        choice_box.addWidget(self.as_is_radio)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        self.label_edit.textChanged.connect(
            lambda text: self.ok_button.setEnabled(bool(text.strip()))
        )
        self.type_combo.currentIndexChanged.connect(self._update_choice)
        self.clean_radio.toggled.connect(self._update_choice)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.choice)
        layout.addWidget(note)
        layout.addWidget(self.buttons)
        self._update_choice()
        self.resize(520, self.sizeHint().height())

    def _update_choice(self) -> None:
        self.choice.setVisible(self.source_type == "takeout")
        self.ok_button.setText("Continue to cleanup" if self.clean_up_first else "Add and scan")

    def _accept(self) -> None:
        if self.label:
            self.accept()

    @property
    def label(self) -> str:
        return self.label_edit.text().strip()

    @property
    def source_type(self) -> str:
        return self.fixed_type or self.type_combo.value

    @property
    def clean_up_first(self) -> bool:
        """True when the user chose to clean up this Takeout folder instead of adding it."""
        return self.source_type == "takeout" and self.clean_radio.isChecked()


class SourcesDialog(QDialog):
    """Lists the sources; its buttons call back into the main window, which owns the work."""

    COLUMNS = ("Label", "Type", "Folder", "Photos", "Missing", "Last scan")

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.window_ = window
        self.setWindowTitle("Sources")
        self.table = QTableWidget(0, len(self.COLUMNS), self)
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda _item: self._rename())

        self.add_button = QPushButton("Add…", self)
        self.rescan_button = QPushButton("Rescan", self)
        self.rename_button = QPushButton("Rename…", self)
        self.type_button = QPushButton("Change type…", self)
        self.relocate_button = QPushButton("Relocate…", self)
        self.remove_missing_button = QPushButton("Remove missing…", self)
        self.reset_people_button = QPushButton("Reset people…", self)
        self.reset_people_button.setToolTip("Put back the people Takeout named on these photos")
        self.remove_button = QPushButton("Remove…", self)
        close_button = QPushButton("Close", self)
        self.add_button.clicked.connect(window.source_actions.add_source_interactive)
        self.rescan_button.clicked.connect(self._rescan)
        self.rename_button.clicked.connect(self._rename)
        self.type_button.clicked.connect(self._change_type)
        self.relocate_button.clicked.connect(self._relocate)
        self.remove_missing_button.clicked.connect(self._remove_missing)
        self.reset_people_button.clicked.connect(self._reset_people)
        self.remove_button.clicked.connect(self._remove)
        close_button.clicked.connect(self.accept)

        buttons = QVBoxLayout()
        for button in (
            self.add_button,
            self.rescan_button,
            self.rename_button,
            self.type_button,
            self.relocate_button,
            self.remove_missing_button,
            self.reset_people_button,
            self.remove_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout = QHBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.resize(900, 360)
        self._stats: dict[int, db.SourceStats] = {}

        window.sources_changed.connect(self.refresh)
        window.scan_state_changed.connect(self._update_buttons)
        self.refresh()

    def refresh(self) -> None:
        selected = self.selected_source()
        stats = self._stats = self.window_.source_actions.source_stats()
        sources = self.window_.sources
        self.table.setRowCount(len(sources))
        for row, source in enumerate(sources):
            counts = stats.get(source.id, db.SourceStats())
            type_name = TYPE_NAMES[source.type] + (" (chosen)" if source.type_overridden else "")
            values = (
                source.label,
                type_name,
                source.root_path,
                f"{counts.photos:,}",
                f"{counts.missing:,}",
                format_scan_time(source.last_scan_at),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, source.id)
                if column in (3, 4):
                    item.setTextAlignment(_NUMBER_ALIGN)
                self.table.setItem(row, column, item)
            if selected is not None and source.id == selected.id:
                self.table.selectRow(row)
        if self.table.currentRow() < 0 and sources:
            self.table.selectRow(0)
        self._update_buttons()

    def selected_source(self) -> db.Source | None:
        items = self.table.selectedItems()
        if not items:
            return None
        source_id = items[0].data(Qt.ItemDataRole.UserRole)
        return next((s for s in self.window_.sources if s.id == source_id), None)

    def _update_buttons(self) -> None:
        has = self.selected_source() is not None
        idle = not self.window_.busy
        self.add_button.setEnabled(idle)
        # The scan thread is the only database writer while a scan runs.
        for button in (
            self.rescan_button,
            self.rename_button,
            self.type_button,
            self.relocate_button,
            self.reset_people_button,
            self.remove_button,
        ):
            button.setEnabled(has and idle)
        self.remove_missing_button.setEnabled(has and idle and self._selected_missing() > 0)
        # A cleaned source's type is fixed (PRD §8.10), so "Change type…" isn't offered.
        source = self.selected_source()
        self.type_button.setVisible(source is None or source.type in db.SOURCE_TYPES)
        # Only Takeout and cleaned sources bring people.
        self.reset_people_button.setVisible(source is not None and source.type != "plain")

    def _selected_missing(self) -> int:
        source = self.selected_source()
        return self._stats.get(source.id, db.SourceStats()).missing if source else 0

    def _rescan(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.scan.rescan_sources([source])

    def _rename(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.source_actions.rename_source_interactive(source)

    def _change_type(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.source_actions.change_type_interactive(source)

    def _relocate(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.source_actions.relocate_source_interactive(source)

    def _reset_people(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.people.reset_source_interactive(source)

    def _remove(self) -> None:
        if (source := self.selected_source()) is not None:
            self.window_.source_actions.remove_source_interactive(source)

    def _remove_missing(self) -> None:
        """Ask first: forgetting missing items is never automatic (PRD §8.2)."""
        source = self.selected_source()
        if source is None or self.window_.busy:
            return
        count = self._selected_missing()
        answer = QMessageBox.question(
            self,
            "Remove missing items",
            f"Forget the {count:,} missing files of “{source.label}”?\n\n"
            "These files were not found at the last scan, for example because they were "
            "deleted or their drive is unplugged. Photos with no other copy disappear from "
            "Imagory. Files on disk are not touched.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.window_.source_actions.remove_missing_items(source.id)
