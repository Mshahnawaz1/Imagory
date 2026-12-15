"""The Takeout cleanup wizard (docs/takeout-cleanup.md, UI section).

A non-modal window with six pages under a step indicator: input, output, analyse, preview, copy,
done. It never calls the pipeline, the database or the file system itself: folder pickers only
return paths, checks are injected callables, and everything else leaves as a signal. Text that
can come from sidecars or paths is always shown as plain text.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from imagory.cleanup.types import DoneResult, FolderCheck, PreviewCounts
from imagory.ui.dialogs import ResultPanel, StateButton, set_tone, title_label

STEPS = ("Input", "Output", "Analyse", "Preview", "Copy", "Done")  # one per page, in order
PAGE_INPUT, PAGE_OUTPUT, PAGE_ANALYSE, PAGE_PREVIEW, PAGE_COPY, PAGE_DONE = range(6)

MAX_LISTED = 50  # failures and unaccounted files shown on the done page

ALREADY_CLEANED_MESSAGE = (
    "This Takeout is already cleaned up in the output folder: every file and album in it is "
    "already there, so there is nothing to copy. Nothing was changed and no report was written."
)


def format_bytes(n: int) -> str:
    """Bytes as B, KB, MB or GB (1024-based, one decimal above bytes)."""
    value = float(n)
    for unit in ("B", "KB", "MB"):
        if value < 1024:
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def safe_to_delete_message(copied: int) -> str:
    return (
        f"All {copied} files copied and verified. You can delete the original Takeout folder "
        "if you want; Imagory never does."
    )


def added_message(photos: int, albums: int) -> str:
    """What Add to library shows once it has finished."""
    text = f"Added {photos:,} image{'' if photos == 1 else 's'}"
    if albums:
        text += f" and {albums:,} album{'' if albums == 1 else 's'}"
    return text


def _label(text: str = "", *, wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def confirm_cancel_cleanup(parent: QWidget) -> bool:
    answer = QMessageBox.question(
        parent,
        "Cancel cleanup?",
        "A cleanup is running. Cancel it? Nothing is lost; you can resume later.",
    )
    return answer == QMessageBox.StandardButton.Yes


class StepIndicator(QWidget):
    """The wizard's steps in a row, marking those done and the current one. Display only."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.labels: list[QLabel] = []
        for index in range(len(STEPS)):
            if index:
                separator = QLabel("›")
                separator.setObjectName("muted")
                row.addWidget(separator)
            label = QLabel()
            self.labels.append(label)
            row.addWidget(label)
        row.addStretch(1)

    def set_current(self, current: int) -> None:
        for index, (label, name) in enumerate(zip(self.labels, STEPS, strict=True)):
            state = "done" if index < current else "current" if index == current else "todo"
            label.setText(f"✓ {name}" if state == "done" else f"{index + 1} {name}")
            label.setProperty("step", state)
            label.style().unpolish(label)
            label.style().polish(label)
        self.setAccessibleName(f"Step {current + 1} of {len(STEPS)}: {STEPS[current]}")


class CleanupWizard(QWidget):
    analyse_requested = Signal(Path, Path)
    copy_requested = Signal()
    cancel_requested = Signal()
    add_to_library_requested = Signal()
    swap_requested = Signal()
    open_folder_requested = Signal(Path)
    open_report_requested = Signal(Path)
    compact_changed = Signal()

    def __init__(
        self,
        check_input: Callable[[Path], tuple[bool, str]],
        check_output: Callable[[Path, Path], FolderCheck],
        *,
        pick_folder: Callable[[QWidget, str], str] | None = None,
        confirm_cancel: Callable[[QWidget], bool] | None = None,
        suggest_output: Callable[[Path], Path] | None = None,
    ) -> None:
        # An unowned window minimizes to the taskbar on Windows.
        super().__init__()
        self.setWindowTitle("Clean up Takeout")
        self._suggest_output = suggest_output
        self.resize(680, 420)
        self._check_input = check_input
        self._check_output = check_output
        self._pick_folder = pick_folder or self._default_pick
        self._confirm_cancel = confirm_cancel or confirm_cancel_cleanup
        self._input: Path | None = None
        self._output: Path | None = None
        self._output_ok = False
        self._output_suggested = False
        self._failed = False
        self._resuming = False
        self._done: DoneResult | None = None

        self.steps = StepIndicator()
        self._stack = QStackedWidget()
        self._stack.currentChanged.connect(self.steps.set_current)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 20)
        layout.setSpacing(12)
        divider = QFrame()
        divider.setObjectName("hairline")
        divider.setFixedHeight(1)
        layout.addWidget(self.steps)
        layout.addWidget(divider)
        layout.addWidget(self._stack)
        self._build_input()
        self._build_output()
        self._build_analyse()
        self._build_preview()
        self._build_copy()
        self._build_done()
        self.steps.set_current(PAGE_INPUT)
        self._stack.currentChanged.connect(lambda _page: self.compact_changed.emit())

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.compact_changed.emit()

    def compact_status(self) -> tuple[str, QProgressBar | None]:
        """The current stage and progress for the main window's minimized view."""
        if self._failed:
            return "Takeout cleanup needs attention", None
        if self.page == PAGE_ANALYSE:
            return "Analysing Takeout", self.analyse_bar
        if self.page == PAGE_COPY:
            return "Copying Takeout files", self.copy_bar
        if self.page == PAGE_PREVIEW:
            return "Takeout preview ready", None
        if self.page == PAGE_DONE:
            if not self.add_bar.isHidden():
                status = (
                    "Adding to library…" if self.add_bar.maximum() == 0 else self.add_bar.format()
                )
                return status, self.add_bar
            return "Takeout cleanup finished", None
        return "Clean up Takeout", None

    # -- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _default_pick(parent: QWidget, title: str) -> str:
        return QFileDialog.getExistingDirectory(parent, title)

    @property
    def page(self) -> int:
        return self._stack.currentIndex()

    @property
    def working(self) -> bool:
        """True while analysing or copying (closing then asks to cancel)."""
        return self.page in (PAGE_ANALYSE, PAGE_COPY) and not self._failed

    def _add_page(self, title: str) -> QVBoxLayout:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(12)
        box.addWidget(title_label(title))
        self._stack.addWidget(page)
        return box

    @staticmethod
    def _buttons(*buttons: QPushButton) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        for b in buttons:
            row.addWidget(b)
        return row

    @staticmethod
    def _browse_button(on_click: Callable[[], None], *other_labels: str) -> QPushButton:
        b = StateButton("Browse…", *other_labels)
        b.clicked.connect(on_click)
        return b

    @staticmethod
    def _primary(text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("primary")
        return b

    # -- page 1: input ---------------------------------------------------------------------
    def _build_input(self) -> None:
        box = self._add_page("Choose the original Takeout folder")
        box.addWidget(_label("Pick the folder you unzipped from Google Takeout. It is only read."))
        self.input_chosen = _label("✓ Folder selected")
        self.input_chosen.setObjectName("folder-chosen")
        self.input_chosen.hide()
        self.input_path_label = _label("No folder chosen")
        self.input_browse = self._browse_button(self._browse_input, "Change folder…")
        self.input_message = _label()
        self.input_next = self._primary("Next")
        self.input_next.setEnabled(False)
        self.input_next.clicked.connect(lambda: self._stack.setCurrentIndex(PAGE_OUTPUT))
        box.addWidget(self.input_chosen)
        box.addWidget(self.input_path_label)
        box.addWidget(self.input_browse, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.input_message)
        box.addStretch(1)
        box.addLayout(self._buttons(self.input_next))

    def _browse_input(self) -> None:
        chosen = self._pick_folder(self, "Choose the original Takeout folder")
        if chosen:
            self.set_input(Path(chosen))

    def set_input(self, folder: Path) -> None:
        self._input = folder
        self.input_path_label.setText(str(folder))
        self.input_chosen.show()
        self.input_browse.setText("Change folder…")
        ok, message = self._check_input(folder)
        self.input_message.setText(message if ok else f"Warning: {message}")
        set_tone(self.input_message, "" if ok else "warning")
        self.input_next.setEnabled(True)
        if self._suggest_output is not None and (self._output is None or self._output_suggested):
            self._output = self._suggest_output(folder)
            self._output_suggested = True
            self.output_path_label.setText(str(self._output))
        self._refresh_output()

    def start_with_input(self, folder: Path) -> None:
        """Take ``folder`` as the input and open the output page (Add source's "Clean up
        first", which already chose the folder)."""
        self._failed = False
        self.set_input(folder)
        self._stack.setCurrentIndex(PAGE_OUTPUT)

    # -- page 2: output --------------------------------------------------------------------
    def _build_output(self) -> None:
        box = self._add_page("Choose the destination folder")
        box.addWidget(
            _label(
                "Every Takeout is cleaned into the same folder inside your Imagory folder, so "
                "a photo found in several exports is kept once. Browse to use another "
                "location, for example a drive with more space (outside the Takeout folder)."
            )
        )
        self.output_path_label = _label("No folder chosen")
        self.output_browse = self._browse_button(self._browse_output)
        self.output_message = _label()
        self.output_notice = _label()
        self.output_notice.setObjectName("muted")
        self.output_back = QPushButton("Back")
        self.output_back.clicked.connect(lambda: self._stack.setCurrentIndex(PAGE_INPUT))
        self.output_next = self._primary("Analyse")
        self.output_next.setEnabled(False)
        self.output_next.clicked.connect(self._start_analyse)
        box.addWidget(self.output_path_label)
        box.addWidget(self.output_browse, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.output_message)
        box.addWidget(self.output_notice)
        box.addStretch(1)
        box.addLayout(self._buttons(self.output_back, self.output_next))

    def _browse_output(self) -> None:
        chosen = self._pick_folder(self, "Choose the destination folder")
        if chosen:
            self.set_output(Path(chosen))

    def set_output(self, folder: Path) -> None:
        self._output = folder
        self._output_suggested = False
        self.output_path_label.setText(str(folder))
        self._refresh_output()

    def _refresh_output(self) -> None:
        if self._input is None or self._output is None:
            self._output_ok = False
            self._resuming = False
        else:
            check = self._check_output(self._input, self._output)
            self.output_message.setText(check.message)
            self._output_ok = check.mode != "refused"
            self._resuming = check.mode == "resume"
            set_tone(self.output_message, "" if self._output_ok else "error")
        self.output_next.setText("Analyse to resume" if self._resuming else "Analyse")
        self.output_next.setEnabled(self._output_ok)

    def _start_analyse(self) -> None:
        if self._input is None or self._output is None or not self._output_ok:
            return
        self._failed = False
        self.output_notice.clear()
        self.analyse_status.setText("Starting…")
        set_tone(self.analyse_status)
        self.analyse_bar.setRange(0, 0)
        self.analyse_cancel.setText("Cancel")
        self._stack.setCurrentIndex(PAGE_ANALYSE)
        self.analyse_requested.emit(self._input, self._output)

    # -- pages 3 and 5: progress -----------------------------------------------------------
    def _build_progress(self, title: str) -> tuple[QLabel, QProgressBar, QPushButton]:
        box = self._add_page(title)
        status = _label()
        bar = QProgressBar()
        bar.setRange(0, 0)
        cancel = StateButton("Cancel", "Back")
        box.addWidget(status)
        box.addWidget(bar)
        box.addStretch(1)
        box.addLayout(self._buttons(cancel))
        return status, bar, cancel

    def _build_analyse(self) -> None:
        self.analyse_status, self.analyse_bar, self.analyse_cancel = self._build_progress(
            "Analysing"
        )
        self.analyse_cancel.clicked.connect(self._cancel_clicked)

    def _build_copy(self) -> None:
        self.copy_status, self.copy_bar, self.copy_cancel = self._build_progress("Copying")
        self.copy_paths = _label()
        self.copy_status.parentWidget().layout().insertWidget(1, self.copy_paths)
        self.copy_cancel.clicked.connect(self._cancel_clicked)

    def _cancel_clicked(self) -> None:
        if self._failed:  # the button reads "Back" after an error
            self._failed = False
            self._stack.setCurrentIndex(PAGE_OUTPUT)
            return
        status = self.copy_status if self.page == PAGE_COPY else self.analyse_status
        status.setText("Cancelling…")
        self.cancel_requested.emit()

    @Slot(str, int, int)
    def set_progress(self, stage: str, done: int, total: int) -> None:
        if self.page == PAGE_COPY:
            status, bar = self.copy_status, self.copy_bar
        else:
            status, bar = self.analyse_status, self.analyse_bar
        if total > 0:
            bar.setRange(0, total)
            bar.setValue(min(done, total))
            status.setText(f"{stage}: {done} of {total}")
        else:
            bar.setRange(0, 0)
            status.setText(stage)
        self.compact_changed.emit()

    @Slot(str)
    def show_error(self, message: str) -> None:
        """Show a failure on the progress page; its button becomes Back."""
        self._failed = True
        if self.page not in (PAGE_ANALYSE, PAGE_COPY):
            self._stack.setCurrentIndex(PAGE_ANALYSE)
        if self.page == PAGE_COPY:
            status, bar, cancel = self.copy_status, self.copy_bar, self.copy_cancel
        else:
            status, bar, cancel = self.analyse_status, self.analyse_bar, self.analyse_cancel
        bar.setRange(0, 1)
        bar.setValue(0)
        if self.page == PAGE_COPY:
            message += (
                "\n\nKeep the original Takeout. Choose the same destination to resume "
                "and verify the remaining files."
            )
        status.setText(message)
        set_tone(status, "error")
        cancel.setText("Back")
        self.compact_changed.emit()

    @Slot()
    def show_cancelled(self) -> None:
        """The pipeline confirmed the cancel; return to the output page."""
        self._failed = False
        copying = self.page == PAGE_COPY
        self._stack.setCurrentIndex(PAGE_OUTPUT)
        self._refresh_output()
        self.output_notice.setText(
            "Copying cancelled. Keep the original Takeout. Use this destination to resume "
            "copying and verification."
            if copying
            else "Analysis cancelled. Analyse again when you are ready."
        )

    def _folder_summary(self, destination: Path | None = None) -> str:
        output = destination or self._output
        if self._input is None or output is None:
            return ""
        return f"Original Takeout\n{self._input}\n\nDestination\n{output}"

    # -- page 4: preview -------------------------------------------------------------------
    def _build_preview(self) -> None:
        box = self._add_page("Preview")
        self.preview_paths = _label()
        self.preview_text = _label()
        self.preview_skipped = _label()
        self.preview_space = _label()
        self.preview_reason = _label()
        self.preview_start = StateButton("Start copying", "Resume copying")
        self.preview_start.setObjectName("primary")
        self.preview_start.clicked.connect(self._start_copy)
        self.preview_close = self._primary("Close")
        self.preview_close.clicked.connect(self.close)
        self.preview_close.hide()
        back = QPushButton("Back")
        back.clicked.connect(lambda: self._stack.setCurrentIndex(PAGE_OUTPUT))
        box.addWidget(self.preview_paths)
        preview = QScrollArea()
        preview.setWidgetResizable(True)
        preview.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        columns = QHBoxLayout(content)
        columns.setContentsMargins(0, 0, 12, 0)
        columns.setSpacing(16)
        columns.addWidget(self.preview_text, 1, Qt.AlignmentFlag.AlignTop)
        columns.addWidget(self.preview_skipped, 1, Qt.AlignmentFlag.AlignTop)
        preview.setWidget(content)
        box.addWidget(preview, 1)
        box.addWidget(self.preview_space)
        box.addWidget(self.preview_reason)
        box.addLayout(self._buttons(back, self.preview_start, self.preview_close))

    @Slot(object)
    def show_preview(self, counts: PreviewCounts) -> None:
        c = counts
        self.preview_paths.setText(self._folder_summary())
        self.preview_start.setText("Resume copying" if self._resuming else "Start copying")
        self.preview_text.setText(
            f"Photos to copy: {c.photos}\nOther files to copy: {c.other_files}\n"
            f"JSON files to keep: {c.json_files}\nAlbums found: {c.albums}"
        )
        self.preview_skipped.setText(
            f"Duplicates skipped: {c.duplicates} ({format_bytes(c.duplicate_bytes)} saved)\n"
            f"Trash files skipped: {c.trash_skipped}\n"
            f"Sidecars without a photo: {c.unmatched_sidecars}"
        )
        self.preview_space.setText(
            f"{format_bytes(c.bytes_to_copy)} to copy · {format_bytes(c.free_bytes)} free"
        )
        self.preview_space.setVisible(not c.already_cleaned)
        self.preview_start.setVisible(not c.already_cleaned)
        self.preview_close.setVisible(c.already_cleaned)
        if c.already_cleaned:
            self.preview_reason.setText(ALREADY_CLEANED_MESSAGE)
            set_tone(self.preview_reason)
            self._stack.setCurrentIndex(PAGE_PREVIEW)
            return
        enough = c.bytes_to_copy <= c.free_bytes
        self.preview_start.setEnabled(enough)
        self.preview_reason.setText(
            "Imagory verifies the copies and leaves the original Takeout in place."
            if enough
            else f"Not enough free space: {format_bytes(c.bytes_to_copy - c.free_bytes)} more "
            "is needed. Free some space or pick another output folder."
        )
        set_tone(self.preview_reason, "" if enough else "error")
        self._stack.setCurrentIndex(PAGE_PREVIEW)

    def _start_copy(self) -> None:
        self.copy_paths.setText(self._folder_summary())
        self.copy_status.setText("Starting…")
        set_tone(self.copy_status)
        self.copy_bar.setRange(0, 0)
        self.copy_cancel.setText("Cancel")
        self._failed = False
        self._stack.setCurrentIndex(PAGE_COPY)
        self.copy_requested.emit()

    # -- page 6: done ----------------------------------------------------------------------
    def _build_done(self) -> None:
        box = self._add_page("Cleanup results")
        self.done_paths = _label()
        self.done_result = ResultPanel()
        self.done_summary = self.done_result.details
        self.done_summary.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.done_details = _label()
        self.swap_label = _label(
            "The Takeout folder is already a source in your library. Replace it with the "
            "cleaned copy? Only the library entry is removed; no files are touched."
        )
        self.swap_button = QPushButton("Replace Takeout source…")
        self.swap_label.hide()
        self.swap_button.hide()
        self.swap_button.clicked.connect(self.swap_requested.emit)
        self.open_folder_button = QPushButton("Open destination")
        self.open_folder_button.clicked.connect(self._open_folder)
        self.open_report_button = QPushButton("Open cleanup report")
        self.open_report_button.clicked.connect(self._open_report)
        self.add_button = self._primary("Add to library")
        self.add_button.clicked.connect(self.add_to_library)
        # Add to library's progress and result, as text inside a bar beside the buttons.
        self.add_bar = QProgressBar()
        self.add_bar.setObjectName("labelled")  # theme: room and contrast for its text
        self.add_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        longest = added_message(99_999, 999)
        self.add_bar.setMinimumWidth(self.add_bar.fontMetrics().horizontalAdvance(longest) + 24)
        self.add_bar.hide()
        box.addWidget(self.done_result)
        self.done_scroll = QScrollArea()
        self.done_scroll.setAccessibleName("Cleanup result details")
        self.done_scroll.setWidgetResizable(True)
        self.done_scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        details = QVBoxLayout(content)
        details.setContentsMargins(0, 0, 12, 0)
        details.setSpacing(12)
        details.addWidget(self.done_paths)
        details.addWidget(self.done_details)
        details.addWidget(self.swap_label)
        details.addWidget(self.swap_button, 0, Qt.AlignmentFlag.AlignLeft)
        details.addStretch(1)
        self.done_scroll.setWidget(content)
        box.addWidget(self.done_scroll, 1)
        box.addWidget(self.add_bar)
        buttons = self._buttons(self.open_report_button, self.open_folder_button, self.add_button)
        box.addLayout(buttons)

    @Slot(object)
    def show_done(self, result: DoneResult) -> None:
        self._done = result
        self.done_paths.setText(self._folder_summary(result.output_path))
        details: list[str] = []
        if result.safe_to_delete:
            self.done_result.heading.setText("Copies verified")
            self.done_summary.setText(safe_to_delete_message(result.copied))
        else:
            self.done_result.heading.setText("Verification incomplete")
            self.done_summary.setText(
                f"{result.copied} files copied. "
                "Keep the original Takeout folder and open the cleanup report for details."
            )
            for title, items in (
                ("Failed to copy", result.failed),
                ("Not accounted for", result.unaccounted),
            ):
                if items:
                    shown = "\n".join(items[:MAX_LISTED])
                    more = len(items) - MAX_LISTED
                    extra = f"\n…and {more} more (see the report)" if more > 0 else ""
                    details.append(f"{title} ({len(items)}):\n{shown}{extra}")
        set_tone(self.done_result.heading, "success" if result.safe_to_delete else "warning")
        self.done_summary.show()
        self.done_details.setText("\n\n".join(details))
        self.done_details.setVisible(bool(details))
        self.add_button.show()
        self._set_result_primary(
            self.add_button if result.safe_to_delete else self.open_report_button
        )
        self.add_button.setEnabled(True)
        self.add_bar.hide()
        self.swap_label.hide()
        self.swap_button.hide()
        self._stack.setCurrentIndex(PAGE_DONE)
        (self.add_button if result.safe_to_delete else self.open_report_button).setFocus()

    def _open_folder(self) -> None:
        if self._done:
            self.open_folder_requested.emit(self._done.output_path)

    def _open_report(self) -> None:
        if self._done:
            self.open_report_requested.emit(self._done.report_path)

    def add_to_library(self) -> None:
        """Add to library, as its button does (called directly when the cleanup was started
        from Add source)."""
        self.add_button.setEnabled(False)
        self.show_adding(0, 0)
        self.add_to_library_requested.emit()
        if self._done and self._done.input_is_source:
            self.swap_label.show()
            self.swap_button.show()

    @Slot(int, int)
    def show_adding(self, done: int, total: int) -> None:
        """Add to library is scanning the output; ``total`` 0 means not known yet (the bar
        then shows a busy animation)."""
        self._set_add_bar(min(done, total), total, f"Adding {done:,} of {total:,} images")

    def show_added(self, message: str) -> None:
        self._set_add_bar(1, 1, message)
        primary = (
            self.open_report_button
            if self._done and not self._done.safe_to_delete
            else self.open_folder_button
        )
        if self.add_button.hasFocus():
            primary.setFocus()
        self.add_button.hide()
        self._set_result_primary(primary)

    def _set_result_primary(self, primary: QPushButton) -> None:
        for button in (self.open_report_button, self.open_folder_button, self.add_button):
            button.setObjectName("primary" if button is primary else "")
            button.style().unpolish(button)
            button.style().polish(button)

    def show_add_failed(self, message: str) -> None:
        """Add to library stopped; the button can be clicked again. An empty ``message``
        hides the bar."""
        if message:
            self._set_add_bar(0, 1, message)
        else:
            self.add_bar.hide()
            self.compact_changed.emit()
        self.add_button.setEnabled(True)
        self.add_button.show()

    def _set_add_bar(self, value: int, maximum: int, text: str) -> None:
        self.add_bar.setRange(0, maximum)
        self.add_bar.setValue(value)
        self.add_bar.setFormat(text)
        self.add_bar.setToolTip(text)
        self.add_bar.show()
        self.compact_changed.emit()

    # -- closing ---------------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:
        if self.working:
            if self._confirm_cancel(self):
                self.cancel_requested.emit()
                event.accept()
            else:
                event.ignore()
            return
        event.accept()
