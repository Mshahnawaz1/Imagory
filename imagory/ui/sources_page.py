"""The Sources page (docs/ui-revamp.md §6.5): one compact card per source with its actions,
and the Add source dialog. The page reads through the window, and the window's controllers
do the work.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QAction, QFont, QKeySequence, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory import db
from imagory.takeout import Detection
from imagory.ui import theme
from imagory.ui.dialogs import StateButton, set_tone
from imagory.ui.fonts import role_font
from imagory.ui.icons import button_icon, icon

if TYPE_CHECKING:
    from imagory.ui.main_window import MainWindow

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


def scanned_text(utc: str | None, now: datetime) -> str:
    """How long before ``now`` the scan at ``utc`` was, in words; its date after 30 days."""
    if not utc:
        return "Never scanned"
    seconds = (now - datetime.fromisoformat(utc)).total_seconds()
    if seconds >= 30 * 86400:
        return f"Scanned on {utc[:10]}"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return f"Scanned {n} {unit}{'s' if n > 1 else ''} ago"
    return "Scanned just now"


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
        note = QLabel(self)
        note.setWordWrap(True)

        # A Takeout folder is cleaned up first by default (PRD §8.1): its albums only come
        # into the library through a cleanup (PRD §8.10).
        self.clean_radio = QRadioButton("Clean up first (recommended)", self)
        self.clean_note = QLabel(
            "Creates an organized copy in a destination you choose. Cleanup keeps photo "
            "metadata and includes albums when you add the copy to Imagory. It needs "
            "about as much free space as this folder.",
            self,
        )
        self.clean_note.setWordWrap(True)
        self.clean_note.setContentsMargins(22, 0, 0, 4)  # under its radio button
        self.as_is_radio = QRadioButton("Add this folder as a source (no albums)", self)
        self.source_note = note
        self.clean_radio.setChecked(True)
        self.choice = QWidget(self)
        choice_box = QVBoxLayout(self.choice)
        choice_box.setContentsMargins(0, 0, 0, 0)
        choice_box.addWidget(self.clean_radio)
        choice_box.addWidget(self.clean_note)
        choice_box.addWidget(self.as_is_radio)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, self)
        self.ok_button = StateButton("Add and scan", "Continue to cleanup", parent=self)
        self.buttons.addButton(self.ok_button, QDialogButtonBox.ButtonRole.AcceptRole)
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
        self.source_note.setText(
            "Cleanup leaves the original Takeout folder in place."
            if self.clean_up_first
            else "Imagory indexes the files in this folder so you can browse them in Photos. "
            "Your files stay where they are."
        )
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


class _ElidedLabel(QLabel):
    """A one-line label cut short in the middle with "…" when space runs out; the full text is
    its tooltip."""

    MIN_WIDTH = 48

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.full_text = ""

    def set_full_text(self, text: str) -> None:
        self.full_text = text
        self.setToolTip(text)
        self.updateGeometry()
        self._elide()

    def sizeHint(self) -> QSize:
        width = self.fontMetrics().horizontalAdvance(self.full_text) + 2
        return QSize(width, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(self.MIN_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()
            self._elide()

    def _elide(self) -> None:
        mode = Qt.TextElideMode.ElideMiddle
        self.setText(self.fontMetrics().elidedText(self.full_text, mode, self.width()))


def _muted(parent: QWidget) -> QLabel:
    label = QLabel(parent)
    label.setObjectName("muted")
    label.setFont(role_font(12))
    return label


class SourceCard(QFrame):
    """One source in two lines: its name and counts, then its type, folder and one of: the
    scan's progress, "Folder not found" with Relocate…, or when it was last scanned."""

    def __init__(self, window: MainWindow, source: db.Source, parent: QWidget) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.source = source

        self.name = _ElidedLabel(self)
        self.name.setFont(role_font(14, QFont.Weight.DemiBold))
        self.counts = _muted(self)
        self.type_name = _muted(self)
        self.path = _ElidedLabel(self)
        self.path.setObjectName("muted")
        self.path.setFont(role_font(12))
        self.scanned = _muted(self)
        self.scan_note = _muted(self)
        self.scan_note.setWordWrap(True)
        self.scan_note.setTextFormat(Qt.TextFormat.PlainText)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("activity-bar")
        self.progress.setTextVisible(False)
        self.progress.setFixedSize(120, 4)
        self.percent = _muted(self)
        self.phase = _ElidedLabel(self)
        self.phase.setObjectName("muted")
        self.phase.setFont(role_font(12))
        self.not_found = QLabel("Folder not found", self)
        self.not_found.setObjectName("error")
        self.not_found.setFont(role_font(12))
        self.relocate_button = QToolButton(self)
        self.relocate_button.setText("Relocate…")
        self.relocate_button.setProperty("variant", "secondary")
        self.relocate_button.setFont(role_font(12))
        self.relocate_button.setFixedHeight(26)  # keeps line 2 compact

        self.rescan_button = QPushButton("Rescan", self)
        self.rescan_button.setProperty("variant", "secondary")
        self.cancel_button = QPushButton("Cancel scan", self)
        self.cancel_button.setProperty("variant", "secondary")
        self.cancel_button.clicked.connect(window.scan.cancel)
        self.more_button = QToolButton(self)
        self.more_button.setObjectName("header-icon")
        self.more_button.setFixedSize(32, 32)
        self.more_button.setToolTip("More actions")
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setMenu(self._build_menu(window))
        self.rescan_button.clicked.connect(lambda: window.scan.rescan_sources([self.source]))
        self.relocate_button.clicked.connect(self.relocate_action.trigger)

        first = QHBoxLayout()
        first.setSpacing(12)
        first.addWidget(self.name)
        first.addWidget(self.counts)
        first.addStretch(1)
        second = QHBoxLayout()
        second.setSpacing(8)
        for widget in (
            self.type_name,
            self.path,
            self.scanned,
            self.not_found,
            self.relocate_button,
        ):
            second.addWidget(widget)
        second.addStretch(1)
        lines = QVBoxLayout()
        lines.setSpacing(4)
        lines.addLayout(first)
        lines.addLayout(second)
        lines.addWidget(self.scan_note)
        scan_line = QHBoxLayout()
        scan_line.setSpacing(8)
        scan_line.addWidget(self.phase, 1)
        scan_line.addWidget(self.progress)
        scan_line.addWidget(self.percent)
        lines.addLayout(scan_line)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 12, 12)
        row.setSpacing(8)
        row.addLayout(lines, 1)
        row.addWidget(self.rescan_button)
        row.addWidget(self.cancel_button)
        row.addWidget(self.more_button)
        self._tint()

    def _build_menu(self, window: MainWindow) -> QMenu:
        menu = QMenu(self)
        menu.setObjectName("destructive-menu")  # its default action shows in the error colour
        menu.setToolTipsVisible(True)

        def action(text: str, run: Callable[[db.Source], None]) -> QAction:
            item = menu.addAction(text)
            item.triggered.connect(lambda: run(self.source))
            return item

        actions = window.source_actions
        self.rename_action = action("Rename…", actions.rename_source_interactive)
        self.type_action = action("Change type…", actions.change_type_interactive)
        self.relocate_action = action("Relocate…", actions.relocate_source_interactive)
        self.remove_missing_action = action("Remove missing…", actions.remove_missing_interactive)
        self.reset_people_action = action("Reset people…", window.people.reset_source_interactive)
        self.reset_people_action.setToolTip("Put back the people Takeout named on these photos")
        menu.addSeparator()
        self.remove_action = action("Remove from library…", actions.remove_source_interactive)
        menu.setDefaultAction(self.remove_action)
        return menu

    def show_source(
        self,
        source: db.Source,
        stats: db.SourceStats,
        idle: bool,
        progress: tuple[int, int, str] | None,
        outcome: tuple[str, str] | None,
    ) -> None:
        """Show ``source`` as it is now. ``idle`` is False while a scan or cleanup runs, which
        locks every action; ``progress`` is as in :meth:`show_progress`."""
        self.source = source
        self.name.set_full_text(source.label)
        photos = "photo" if stats.photos == 1 else "photos"
        self.counts.setText(f"{stats.photos:,} {photos} · {stats.missing:,} missing")
        chosen = " (chosen)" if source.type_overridden else ""
        self.type_name.setText(f"{TYPE_NAMES[source.type]}{chosen} ·")
        self.path.set_full_text(source.root_path)
        self.scanned.setText(scanned_text(source.last_scan_at, datetime.now(UTC)))
        self.scanned.setToolTip(f"Last scan: {format_scan_time(source.last_scan_at)}")
        self.scan_note.clear()
        if outcome is not None:
            status, detail = outcome
            self.scanned.setText(status)
            self.scanned.setToolTip(detail)
            self.scan_note.setText(detail)
        set_tone(self.scanned, "warning" if outcome is not None else "")
        self.rescan_button.setAccessibleName(f"Rescan {source.label}")
        self.cancel_button.setAccessibleName(f"Cancel scan of {source.label}")
        self.more_button.setAccessibleName(f"More actions for {source.label}")

        try:
            found = progress is not None or Path(source.root_path).is_dir()
        except OSError:
            found = False
        self.show_progress(progress)
        self.scanned.setVisible(progress is None and found)
        self.not_found.setVisible(not found)
        self.not_found.setToolTip("Reconnect the drive, or use Relocate if the folder moved.")
        self.relocate_button.setVisible(not found)
        if not found:
            self.scan_note.setText("Reconnect the drive and rescan, or relocate the folder.")
        self.scan_note.setVisible(progress is None and bool(self.scan_note.text()))

        # The scan thread is the only database writer while a scan runs.
        for control in (
            self.rescan_button,
            self.relocate_button,
            self.rename_action,
            self.type_action,
            self.relocate_action,
            self.reset_people_action,
            self.remove_action,
        ):
            control.setEnabled(idle)
        self.remove_missing_action.setEnabled(idle and stats.missing > 0)
        # A cleaned source's type is fixed (PRD §8.10), so "Change type…" isn't offered.
        self.type_action.setVisible(source.type in db.SOURCE_TYPES)
        # Only Takeout and cleaned sources bring people.
        self.reset_people_action.setVisible(source.type != "plain")

    def show_progress(self, progress: tuple[int, int, str] | None) -> None:
        """Update the phase and file progress without rebuilding the card."""
        self.phase.setVisible(progress is not None)
        self.progress.setVisible(progress is not None)
        self.percent.setVisible(progress is not None and progress[1] > 0)
        self.rescan_button.setVisible(progress is None)
        self.cancel_button.setVisible(progress is not None)
        if progress is not None:
            done, total, phase = progress
            self.phase.set_full_text(phase)
            self.progress.setAccessibleName(phase)
            self.cancel_button.setEnabled(phase != "Cancelling scan…")
            self.progress.setRange(0, total)  # 0 to 0 is Qt's busy bar
            self.progress.setValue(min(done, total))
            self.percent.setText(f"{min(done, total) * 100 // total}%" if total else "")

    def _tint(self) -> None:
        t = theme.tokens()
        self.more_button.setIcon(icon("ellipsis", t.text_secondary, 16))
        self.rescan_button.setIcon(button_icon("refresh-cw", t.text, t.text_disabled))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()


class SourcesPage(QWidget):
    """A card per source. ``header_buttons`` (Rescan all, Add source) go in the page header,
    where the window shows them with the page."""

    def __init__(self, window: MainWindow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.window_ = window
        self.cards: dict[int, SourceCard] = {}
        self._scanning: tuple[int, int, int, str] | None = None
        self._outcomes: dict[int, tuple[str, str]] = {}

        self.header_buttons = QWidget(self)
        self.header_buttons.hide()
        self.rescan_all_button = QPushButton("Rescan all", self.header_buttons)
        self.rescan_all_button.setProperty("variant", "secondary")
        native = QKeySequence.SequenceFormat.NativeText
        refresh_key = QKeySequence(QKeySequence.StandardKey.Refresh).toString(native)
        self.rescan_all_button.setToolTip(f"Rescan all ({refresh_key})")
        self.rescan_all_button.clicked.connect(lambda: window.scan.rescan())
        self.add_button = QPushButton("Add source", self.header_buttons)
        self.add_button.setProperty("variant", "primary")
        open_key = QKeySequence(QKeySequence.StandardKey.Open).toString(native)
        self.add_button.setToolTip(
            f"Add a photo folder or an extracted Google Takeout export ({open_key})"
        )
        self.add_button.clicked.connect(lambda: window.source_actions.add_source_interactive())
        buttons = QHBoxLayout(self.header_buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(self.rescan_all_button)
        buttons.addWidget(self.add_button)

        self._content = QWidget()
        self._column = QVBoxLayout(self._content)
        self._column.setContentsMargins(24, 16, 24, 24)
        self._column.setSpacing(8)
        self.empty_label = QLabel(
            "Add a source to browse photos from an existing folder, or clean up a Google "
            "Takeout export to create an organized copy.",
            self._content,
        )
        self.empty_label.setObjectName("muted")
        self.empty_label.setWordWrap(True)
        self._column.addWidget(self.empty_label)
        self._column.addStretch(1)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Tab goes to the cards' buttons
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self._content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        window.sources_changed.connect(self._sources_changed)
        window.scan_state_changed.connect(self._refresh_if_shown)
        self._tint()

    def count_text(self) -> str:
        count = len(self.window_.sources)
        return f"{count:,} source{'' if count == 1 else 's'}"

    def refresh(self) -> None:
        """Bring the cards up to date with the window's sources and what is running."""
        window = self.window_
        stats = window.source_actions.source_stats()
        idle = not window.busy
        ids = {s.id for s in window.sources}
        for source_id in [i for i in self.cards if i not in ids]:
            self._outcomes.pop(source_id, None)
            card = self.cards.pop(source_id)
            card.hide()
            card.deleteLater()
        for position, source in enumerate(window.sources):  # new sources come last
            card = self.cards.get(source.id)
            if card is None:
                card = self.cards[source.id] = SourceCard(window, source, self._content)
                self._column.insertWidget(position, card)
            card.show_source(
                source,
                stats.get(source.id, db.SourceStats()),
                idle,
                self._progress_of(source.id),
                self._outcomes.get(source.id),
            )
        self.empty_label.setVisible(not window.sources)
        self.add_button.setEnabled(idle)
        self.rescan_all_button.setEnabled(idle and bool(window.sources))

    def show_progress(
        self, source_id: int | None, done: int = 0, total: int = 0, *, phase: str = "Finding files…"
    ) -> None:
        """The scan is at ``done`` of ``total`` files (0: not known yet) in ``source_id``;
        ``None``: no source is being scanned."""
        previous = self._scanning
        self._scanning = None if source_id is None else (source_id, done, total, phase)
        if previous is not None and previous[0] == source_id and source_id in self.cards:
            self.cards[source_id].show_progress((done, total, phase))
        else:
            self._refresh_if_shown()

    def set_scan_outcome(self, source_id: int, status: str = "", detail: str = "") -> None:
        if status:
            self._outcomes[source_id] = status, detail
        else:
            self._outcomes.pop(source_id, None)

    def _progress_of(self, source_id: int) -> tuple[int, int, str] | None:
        if self._scanning is None or self._scanning[0] != source_id:
            return None
        return self._scanning[1:]

    def _refresh_if_shown(self) -> None:
        if self.isVisible():  # showEvent catches up otherwise
            self.refresh()

    def _sources_changed(self) -> None:
        self._outcomes = {
            source_id: outcome
            for source_id, outcome in self._outcomes.items()
            if source_id in self.window_.sources_by_id
        }
        self._refresh_if_shown()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()

    def _tint(self) -> None:
        t = theme.tokens()
        self.add_button.setIcon(button_icon("plus", t.on_accent, t.text_disabled))
        self.rescan_all_button.setIcon(button_icon("refresh-cw", t.text, t.text_disabled))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()
