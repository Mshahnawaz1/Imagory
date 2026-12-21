"""The sidebar footer's activity item (docs/ui-revamp.md §3): the running scan, cleanup or face
run, with its name, percentage, a thin bar and ✕, and a short note after a job ends.

The controllers drive it by job key. The newest job is shown by default. The item also gives
access to the other running jobs and completed results.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QFont, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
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
    context: str = ""

    def percentage(self) -> str:
        return f"{min(self.done, self.total) * 100 // self.total}%" if self.total > 0 else ""


@dataclass
class _Result:
    label: str
    detail: str
    action: Callable[[], None]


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
        self._selected_job: str | None = None
        self._message = ""
        self._results: dict[str, _Result] = {}
        self._collapsed = False
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(lambda: self.show_message(""))

        self.spinner = _Spinner(self)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label.setFont(role_font(13, QFont.Weight.Medium))
        self.context = QLabel(self)
        self.context.setObjectName("muted")
        self.context.setTextFormat(Qt.TextFormat.PlainText)
        self.context.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.context.setFont(role_font(12))
        self.percent = QLabel(self)
        self.percent.setObjectName("muted")
        self.percent.setFont(role_font(12))
        self.cancel_button = QToolButton(self)
        self.cancel_button.setObjectName("activity-cancel")
        self.cancel_button.setFixedSize(24, 24)
        self.cancel_button.clicked.connect(self._cancel)
        self.jobs_button = QToolButton(self)
        self.jobs_button.setObjectName("activity-cancel")
        self.jobs_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.jobs_button.setFixedSize(24, 24)
        self.jobs_button.setToolTip("Show jobs and results")
        self.jobs_button.setAccessibleName("Show jobs and results")
        self.jobs_button.clicked.connect(lambda: self._open_jobs(self.jobs_button))
        self.result_button = QToolButton(self)
        self.result_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.result_button.clicked.connect(self._open_latest_result)
        self.bar = QProgressBar(self)
        self.bar.setObjectName("activity-bar")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.spinner)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(self.label)
        titles.addWidget(self.context)
        row.addLayout(titles, 1)
        row.addWidget(self.percent)
        row.addWidget(self.cancel_button)
        row.addWidget(self.result_button, 1, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(self.jobs_button)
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
        context: str = "",
    ) -> None:
        """Show ``job`` as running (started last, so it shows), with a busy bar until its
        first progress. ``cancel`` is what ✕ does; without it there is no ✕."""
        self._jobs.pop(job, None)
        self._jobs[job] = _Job(
            name,
            detail or name,
            cancel=cancel,
            cancel_tip=cancel_tip,
            summary=summary,
            context=context,
        )
        self._selected_job = job
        self._refresh()

    def update(
        self,
        job: str,
        done: int | None = None,
        total: int | None = None,
        *,
        name: str | None = None,
        detail: str | None = None,
        context: str | None = None,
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
        if context is not None:
            state.context = context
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

    def show_result(
        self, label: str, detail: str, action: Callable[[], None], *, job: str = "default"
    ) -> None:
        """Offer a completed job's result until it is opened or cleared."""
        self._results.pop(job, None)
        self._results[job] = _Result(label, detail, action)
        self.show_message(detail)

    def clear_result(self, job: str = "default") -> None:
        result = self._results.pop(job, None)
        if result is not None and self._message == result.detail:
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
        return self._jobs.get(self._selected_job) or next(reversed(self._jobs.values()), None)

    def _has_menu(self) -> bool:
        if len(self._jobs) + len(self._results) > 1:
            return True
        result = next(iter(self._results.values()), None)
        return bool(
            not self._collapsed and self._message and result and self._message != result.detail
        )

    def _refresh(self) -> None:
        job = self._current()
        result = next(reversed(self._results.values()), None)
        opens = self._has_menu() or (
            job is not None and (job.summary is not None or self._collapsed and job.cancel)
        )
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if opens else Qt.FocusPolicy.NoFocus)
        show_context = job is not None and bool(job.context) and not self._collapsed
        self.context.setVisible(show_context)
        self.layout().setSpacing(2 if show_context else 6)
        show_result = (
            job is None
            and result is not None
            and (self._collapsed or not self._message or self._message == result.detail)
        )
        if result is not None:
            self.result_button.setText(result.label)
            self.result_button.setAccessibleName(result.label)
            self.result_button.setToolTip(result.detail)
        if show_result and self._collapsed:
            self.layout().setContentsMargins(0, 6, 0, 8)
        else:
            self.layout().setContentsMargins(12, 6, 8, 8)
        self.jobs_button.setVisible(self._has_menu() and not self._collapsed)
        # In the collapsed sidebar the whole item opens the menu when it contains several entries.
        self.result_button.setVisible(show_result and not (self._collapsed and self._has_menu()))
        shown = job is not None or show_result or (bool(self._message) and not self._collapsed)
        self.setVisible(shown)
        description = job.detail if job is not None else self._message
        if self._has_menu():
            description = f"Show jobs and results. {description}".strip()
        self.setAccessibleName(description)
        if job is None:
            self.spinner.setVisible(False)
            self.bar.setVisible(False)
            self.percent.setVisible(False)
            self.cancel_button.setVisible(False)
            self.label.setVisible(not show_result or self._collapsed and self._has_menu())
            self.label.setText("…" if self._collapsed and self._has_menu() else self._message)
            self.label.setWordWrap(True)
            self.setToolTip(description)
            return
        self.label.setWordWrap(False)
        self.spinner.setVisible(True)
        self.bar.setVisible(True)
        self.label.setVisible(not self._collapsed)
        self.label.setText(job.name)
        self.context.setText(job.context)
        known = job.total > 0
        self.percent.setVisible(known and not self._collapsed)
        self.percent.setText(job.percentage())
        self.bar.setRange(0, job.total if known else 0)
        self.bar.setValue(min(job.done, job.total) if known else 0)
        self.cancel_button.setVisible(job.cancel is not None and not self._collapsed)
        self.cancel_button.setEnabled(job.cancel_enabled)
        self.cancel_button.setToolTip(job.cancel_tip)
        self.cancel_button.setAccessibleName(job.cancel_tip)
        self.setToolTip(description)

    def _cancel(self) -> None:
        job = self._current()
        if job is not None and job.cancel is not None and job.cancel_enabled:
            job.cancel()

    def _tint(self) -> None:
        self.cancel_button.setIcon(icon("x", theme.tokens().text_secondary, 16))
        self.jobs_button.setIcon(icon("ellipsis", theme.tokens().text_secondary, 16))
        self.result_button.setIcon(icon("circle-check", theme.tokens().accent, 16))

    def _open_result(self, key: str) -> None:
        result = self._results.get(key)
        if result is not None:
            self.clear_result(key)
            result.action()

    def _open_latest_result(self) -> None:
        if self._results:
            self._open_result(next(reversed(self._results)))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._tint()

    def _select_job(self, key: str) -> None:
        if key not in self._jobs:
            return
        self._selected_job = key
        self._refresh()
        job = self._current()
        if job is not None and job.summary:
            job.summary()

    def _open_jobs(self, anchor: QWidget) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.setToolTipsVisible(True)
        for key, job in reversed(self._jobs.items()):
            label = " · ".join(part for part in (job.name, job.context, job.percentage()) if part)
            action = menu.addAction(label)
            action.setToolTip(job.detail)
            action.triggered.connect(lambda _checked=False, key=key: self._select_job(key))
            if self._collapsed and job.cancel is not None:
                cancel = menu.addAction(job.cancel_tip)
                cancel.setEnabled(job.cancel_enabled)
                cancel.triggered.connect(job.cancel)
        if self._jobs and self._results:
            menu.addSeparator()
        for key, result in reversed(self._results.items()):
            action = menu.addAction(result.label)
            action.setToolTip(result.detail)
            action.triggered.connect(lambda _checked=False, key=key: self._open_result(key))
        menu.ensurePolished()
        menu.popup(anchor.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def _open_summary(self) -> None:
        job = self._current()
        if self._has_menu() or (self._collapsed and job is not None and job.cancel):
            self._open_jobs(self)
        elif job is not None and job.summary:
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
