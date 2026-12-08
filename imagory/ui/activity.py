"""The sidebar footer's activity item (docs/ui-revamp.md §3): the running scan, cleanup or face
run, with its name, percentage, a thin bar and ✕, and a short note after a job ends.

The controllers drive it by job key (``"scan"``, ``"cleanup"``, ``"faces"``); when several run,
the one started last shows. Clicking the item opens that job's summary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QFont, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from imagory.ui import theme
from imagory.ui.fonts import role_font
from imagory.ui.icons import icon

HEIGHT = 52  # the same in both sidebar widths
MESSAGE_MS = 8000


@dataclass
class _Job:
    name: str  # "Scanning"
    detail: str  # the longer text, in the tooltip
    done: int = 0
    total: int = 0  # 0: not known yet (a busy bar)
    cancel: Callable[[], None] | None = None
    cancel_tip: str = "Cancel"
    cancel_enabled: bool = True
    summary: Callable[[], None] | None = None


class _Spinner(QWidget):
    """The ``loader`` icon, turning while a job runs."""

    SIZE = 16

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._turn)

    def setVisible(self, visible: bool) -> None:
        super().setVisible(visible)
        if visible:
            self._timer.start()
        else:
            self._timer.stop()

    def _turn(self) -> None:
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(self.SIZE / 2, self.SIZE / 2)
        painter.rotate(self._angle)
        pixmap = icon("loader", theme.tokens().accent, self.SIZE).pixmap(self.SIZE, self.SIZE)
        half = self.SIZE / 2
        painter.drawPixmap(QRectF(-half, -half, self.SIZE, self.SIZE), pixmap, pixmap.rect())


class Activity(QFrame):
    """Shows the running job; hidden while nothing runs and no note is showing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("activity")
        self.setFixedHeight(HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._jobs: dict[str, _Job] = {}
        self._message = ""
        self._result_action: Callable[[], None] | None = None
        self._collapsed = False
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(lambda: self.show_message(""))

        self.spinner = _Spinner(self)
        self.label = QLabel(self)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label.setFont(role_font(13, QFont.Weight.Medium))
        self.percent = QLabel(self)
        self.percent.setObjectName("muted")
        self.percent.setFont(role_font(12))
        self.cancel_button = QToolButton(self)
        self.cancel_button.setObjectName("activity-cancel")
        self.cancel_button.setFixedSize(24, 24)
        self.cancel_button.clicked.connect(self._cancel)
        self.result_button = QToolButton(self)
        self.result_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.result_button.clicked.connect(self._open_result)
        self.bar = QProgressBar(self)
        self.bar.setObjectName("activity-bar")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.spinner)
        row.addWidget(self.label, 1)
        row.addWidget(self.percent)
        row.addWidget(self.cancel_button)
        row.addWidget(self.result_button, 1, Qt.AlignmentFlag.AlignLeft)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 6, 8, 8)
        column.setSpacing(6)
        column.addLayout(row)
        column.addWidget(self.bar)
        self._tint()
        self._refresh()

    # --- jobs ---------------------------------------------------------------------------

    def start(
        self,
        job: str,
        name: str,
        detail: str = "",
        *,
        cancel: Callable[[], None] | None = None,
        cancel_tip: str = "Cancel",
        summary: Callable[[], None] | None = None,
    ) -> None:
        """Show ``job`` as running (started last, so it shows), with a busy bar until its
        first progress. ``cancel`` is what ✕ does; without it there is no ✕."""
        self._jobs.pop(job, None)
        self._jobs[job] = _Job(
            name, detail or name, cancel=cancel, cancel_tip=cancel_tip, summary=summary
        )
        self._refresh()

    def update(
        self,
        job: str,
        done: int | None = None,
        total: int | None = None,
        *,
        name: str | None = None,
        detail: str | None = None,
    ) -> None:
        """New progress (``total`` 0: not known), name or detail for a running ``job``."""
        state = self._jobs.get(job)
        if state is None:
            return
        if done is not None:
            state.done = done
        if total is not None:
            state.total = total
        if name is not None:
            state.name = name
        if detail is not None:
            state.detail = detail
        self._refresh()

    def set_cancel_enabled(self, job: str, enabled: bool) -> None:
        if job in self._jobs:
            self._jobs[job].cancel_enabled = enabled
            self._refresh()

    def end(self, job: str) -> None:
        if self._jobs.pop(job, None) is not None:
            self._refresh()

    def running(self, job: str) -> bool:
        return job in self._jobs

    def detail(self, job: str) -> str:
        """The running job's longer text, or "" when it isn't running."""
        state = self._jobs.get(job)
        return state.detail if state is not None else ""

    def show_message(self, text: str) -> None:
        """A short note (the end of a job, an edit's result) shown for a few seconds while
        no job runs. An empty text takes it away."""
        self._message = text
        if text:
            self._message_timer.start(MESSAGE_MS)
        self._refresh()

    def message(self) -> str:
        return self._message

    def show_result(self, label: str, detail: str, action: Callable[[], None]) -> None:
        """Offer a completed job's result until it is opened or cleared."""
        self._result_action = action
        self.result_button.setText(label)
        self.result_button.setAccessibleName(label)
        self.result_button.setToolTip(detail)
        self.show_message(detail)

    def clear_result(self) -> None:
        self._result_action = None
        if self._message == self.result_button.toolTip():
            self.show_message("")
        else:
            self._refresh()

    def set_collapsed(self, collapsed: bool) -> None:
        """In the icon strip only the spinner and bar show."""
        self._collapsed = collapsed
        self.result_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if collapsed
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._refresh()

    # --- internals ----------------------------------------------------------------------

    def _current(self) -> _Job | None:
        return next(reversed(self._jobs.values()), None)

    def _refresh(self) -> None:
        job = self._current()
        opens = job is not None and job.summary is not None
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if opens else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(job.detail if job is not None else self._message)
        result = (
            job is None
            and self._result_action is not None
            and (
                self._collapsed
                or not self._message
                or self._message == self.result_button.toolTip()
            )
        )
        if result and self._collapsed:
            self.layout().setContentsMargins(0, 6, 0, 8)
        else:
            self.layout().setContentsMargins(12, 6, 8, 8)
        self.result_button.setVisible(result)
        shown = job is not None or result or (bool(self._message) and not self._collapsed)
        self.setVisible(shown)
        if job is None:
            self.spinner.setVisible(False)
            self.bar.setVisible(False)
            self.percent.setVisible(False)
            self.cancel_button.setVisible(False)
            self.label.setVisible(not result)
            self.label.setText(self._message)
            self.label.setWordWrap(True)
            self.setToolTip(self._message)
            return
        self.label.setWordWrap(False)
        self.spinner.setVisible(True)
        self.bar.setVisible(True)
        self.label.setVisible(not self._collapsed)
        self.label.setText(job.name)
        known = job.total > 0
        self.percent.setVisible(known and not self._collapsed)
        self.percent.setText(f"{min(job.done, job.total) * 100 // job.total}%" if known else "")
        self.bar.setRange(0, job.total if known else 0)
        self.bar.setValue(min(job.done, job.total) if known else 0)
        self.cancel_button.setVisible(job.cancel is not None and not self._collapsed)
        self.cancel_button.setEnabled(job.cancel_enabled)
        self.cancel_button.setToolTip(job.cancel_tip)
        self.cancel_button.setAccessibleName(job.cancel_tip)
        self.setToolTip(job.detail)

    def _cancel(self) -> None:
        job = self._current()
        if job is not None and job.cancel is not None and job.cancel_enabled:
            job.cancel()

    def _tint(self) -> None:
        self.cancel_button.setIcon(icon("x", theme.tokens().text_secondary, 16))
        self.result_button.setIcon(icon("circle-check", theme.tokens().accent, 16))

    def _open_result(self) -> None:
        if self._result_action is not None:
            action = self._result_action
            self.clear_result()
            action()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()

    def _open_summary(self) -> None:
        job = self._current()
        if job is not None and job.summary:
            job.summary()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._open_summary()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._open_summary()
        else:
            super().keyPressEvent(event)
